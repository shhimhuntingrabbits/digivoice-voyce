/* The load test's sound loader with Voyce's +Drive store beside it (Digivoice stage 2, session 37, 2026-12-20).
 *
 * A copy of csrc/vs_load.c (the singer load test's loader, 2026-12-19, itself a copy of csrc/vx_load.c, from dnfw's
 * csrc/waverider/loader.c, commit 3e0a73f931, angellinares/dn2_firmware_explore, AGPL-3.0-or-later; see CREDITS.md)
 * with one change: the UI loop's hook (vx_poll, at the end) calls vy_store_poll (csrc/vy_store.c) before the loader's
 * own work. Everything else is vs_load.c's, byte for byte in meaning. Linked with vy_store.c by tools/vox_cf/vy_build.py.
 *
 * vs_load.c's own header follows. */

/* The load test's sound loader, the ColdFire half (Digivoice "singtest", 2026-12-19).
 *
 * A copy of csrc/vx_load.c (which see: protocol, hooks, byte order; from dnfw's csrc/waverider/loader.c, commit 3e0a73f931,
 * angellinares/dn2_firmware_explore, AGPL-3.0-or-later) with one change: instead of unpacking LZ4 blocks it turns the
 * 16-bit, 24 kHz recordings of tools/vox_cf/vs_data.py into 48 kHz floats (vs_expand). Everything else is as there: five
 * seconds after boot a slice per UI pass, one chunk in flight, the word sum checked, the 32-byte header last.
 * Defines as there, plus VS_NS, the samples of a recording. No BSS. */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#define FRAME_WORDS   1344                /* 2,688 bytes, the frame the stock ISR sends */
#define HEADER_WORDS  8                   /* 4 DSP words: command|count, dest, seq, sum */
#define PAYLOAD_BYTES 2672                /* 668 DSP words, the most the DSP's load command takes */
#define QUEUE         16
#define TIMEOUT       24                  /* frames, 16 ms: the reply trails by two or three */
#define GIVE_UP       8                   /* timeouts in a row */
#define SEQ_TAG       0x4C440000u         /* 'LD': no stock reply value looks like it */
#define SLICE         0x10000u            /* bytes unpacked per UI pass */
#define DSP_HEADER    32

#define REPLY   0x800053A4u               /* the stock reply copy, filled by the send */
#define ANSWER  0x18                      /* reply word 6: the load command's answer */
#define REFUSED 0x80000000u
#define MASKS   34                        /* frame bytes 34..41: note-on, note-off, copies */
#define TICKS   (*(volatile u32 *)0x466758B0u)   /* the UI's 120 Hz tick (dnfw pool.c) */
#define START   (5 * 120)
#define PACK_MAGIC 0x5653504Bu            /* 'VSPK' */

enum { WAITING, UNPACKING, ANNOUNCED, DONE, FAILED, BAD_TABLES };

struct chunk { u16 w[FRAME_WORDS]; };

/* The probe reads this (PEEK); the counters only grow. */
struct vx_load {
    u32 magic;                            /* 'VXLD' */
    u32 state;                            /* WAITING .. BAD_TABLES */
    u32 queued, sent, resent, acked, refused, timeouts, held;
    u32 unpacked, queued_bytes, want_bytes, sum;
    u32 header_acked;                     /* 1: the DSP has the header, VOX may sound */
};
volatile struct vx_load vx_load __attribute__((section(".data"))) =
    { 0x56584C44u, WAITING, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 };

static struct chunk *const queue = (struct chunk *)VX_QUEUE;
static volatile u32 head __attribute__((section(".data"))) = 0;   /* UI task: next to fill */
static volatile u32 tail __attribute__((section(".data"))) = 0;   /* ISR: the oldest */
static u32 seq __attribute__((section(".data"))) = 0;
static u32 in_flight __attribute__((section(".data"))) = 0;       /* frames since sent, 0 = none */
static u32 last_clear __attribute__((section(".data"))) = 0;
static u32 timeouts_in_a_row __attribute__((section(".data"))) = 0;
static u32 header_seq __attribute__((section(".data"))) = 0;      /* the header chunk's sequence, once queued */

static u32 quiet(const u8 *frame)
{
    const u32 *m = (const u32 *)(frame + MASKS - 2);              /* longword-aligned: 32..43 */
    return !(m[0] & 0xFFFFu) && !m[1] && !(m[2] & 0xFFFF0000u);
}

/* The ISR: -> the buffer this exchange sends. */
void *vx_frame_src(void *frame)
{
    u32 clear = quiet((const u8 *)frame);

    if (in_flight) {
        struct chunk *c = &queue[tail % QUEUE];
        u32 mine = ((u32)c->w[5] << 16) | c->w[4];
        u32 answer = *(volatile u32 *)(REPLY + ANSWER);
        if (answer == mine) {                                      /* accepted */
            vx_load.acked++;
            if (mine == header_seq) {
                vx_load.header_acked = 1;
                vx_load.state = DONE;
            }
            in_flight = 0;
            timeouts_in_a_row = 0;
            tail++;
        } else if (answer == (mine ^ REFUSED)) {                   /* refused: send it again */
            vx_load.refused++;
            in_flight = 0;
            vx_load.resent++;
        } else if (++in_flight > TIMEOUT) {
            vx_load.timeouts++;
            in_flight = 0;
            if (++timeouts_in_a_row >= GIVE_UP)
                vx_load.state = FAILED;
            else
                vx_load.resent++;
        }
    }
    if (!in_flight && tail != head && vx_load.state != FAILED) {
        if (clear && last_clear) {
            in_flight = 1;
            vx_load.sent++;
            last_clear = clear;
            return &queue[tail % QUEUE];              /* the DSP still holds the last frame */
        }
        vx_load.held++;
    }
    last_clear = clear;
    return frame;
}

/* A whole number over 2^19 as a 32-bit float, by hand (no floating point here). Exact: |v| is under 2^24. */
static u32 fbits(int v)
{
    u32 s = 0, m, e = 127 + 23 - 19;
    if (!v)
        return 0;
    if (v < 0) {
        s = 0x80000000u;
        v = -v;
    }
    m = (u32)v;
    while (m < 0x8000u) {
        m <<= 8;
        e -= 8;
    }
    while (m < 0x800000u) {
        m <<= 1;
        e--;
    }
    return s | e << 23 | (m & 0x7FFFFFu);
}

static void put32(u16 *w, u32 x)
{
    w[0] = (u16)x;
    w[1] = (u16)(x >> 16);
}

/* Write DSP words from where we are up to byte STOP: first the constant words, then every sample twice as often,
 * the points between being (-1, 9, 9, -1) / 16 of the four samples around (tools/vox_cf/vs_data.py, expand). */
static void vs_expand(u32 stop)
{
    const u32 *pk = (const u32 *)VX_PACKED;
    const u32 *words = pk + 4;
    u32 nw = pk[1], o = vx_load.unpacked / 4;
    const short *x = (const short *)(words + nw);
    u16 *dst = (u16 *)VX_TABLES;
    for (; o < stop / 4; o++) {
        u32 v;
        if (o < nw) {
            v = words[o];
        } else {
            u32 k = (o - nw) >> 1, r = k / VS_NS, at = k - r * VS_NS;
            const short *q = x + r * VS_NS;
            if (!((o - nw) & 1)) {
                v = fbits(16 * (int)q[at]);
            } else {
                u32 last = VS_NS - 1;
                int a = q[at ? at - 1 : 0], b = q[at], c = q[at < last ? at + 1 : last], d = q[at + 2 <= last ? at + 2 : last];
                v = fbits(9 * (b + c) - a - d);
            }
        }
        put32(dst + 2 * o, v);
    }
    vx_load.unpacked = 4 * o;
}

/* One chunk: WORDS DSP words of PAYLOAD (u16 pairs, low half first) to DEST in the load area. */
static void queue_chunk(const u16 *payload, u32 words, u32 dest)
{
    struct chunk *c = &queue[head % QUEUE];
    u32 sum = 0, s, i;
    for (i = 0; i < 2 * words; i++)
        c->w[HEADER_WORDS + i] = payload[i];
    for (i = 0; i < words; i++)
        sum += ((u32)payload[2 * i + 1] << 16) | payload[2 * i];
    seq = (seq + 1) & 0xFFFFu;
    s = SEQ_TAG | seq;
    c->w[0] = 4;
    c->w[1] = (u16)words;
    c->w[2] = (u16)dest;
    c->w[3] = (u16)(dest >> 16);
    c->w[4] = (u16)s;
    c->w[5] = (u16)(s >> 16);
    c->w[6] = (u16)sum;
    c->w[7] = (u16)(sum >> 16);
    for (i = HEADER_WORDS + 2 * words; i < FRAME_WORDS; i++)
        c->w[i] = 0;                      /* past the payload: zeros */
    vx_load.queued++;
    head++;                               /* published last: the ISR sees a whole chunk */
}

/* The UI task, once a pass. */
void vx_load_poll(void)
{
    const u32 *pk = (const u32 *)VX_PACKED;
    u8 *tables = (u8 *)VX_TABLES;
    u32 want = 4 * (pk[1] + 2 * pk[2]);

    if (vx_load.state == WAITING) {
        if (TICKS < START)
            return;
        if (pk[0] != PACK_MAGIC || pk[1] > 0x8000u || pk[2] > 0x40000u || want > VX_AREA_BYTES - VX_TABLES_OFFSET) {
            vx_load.state = BAD_TABLES;
            return;
        }
        vx_load.want_bytes = want;
        vx_load.state = UNPACKING;
    }
    if (vx_load.state != UNPACKING)
        return;
    if (vx_load.unpacked < want) {
        u32 stop = vx_load.unpacked + SLICE;
        vs_expand(stop > want ? want : stop);
    }
    while (head - tail < QUEUE && vx_load.queued_bytes < want) {
        u32 bytes = want - vx_load.queued_bytes;
        if (bytes > PAYLOAD_BYTES)
            bytes = PAYLOAD_BYTES;
        if (vx_load.queued_bytes + bytes > vx_load.unpacked)
            return;                       /* not unpacked yet: next pass */
        queue_chunk((const u16 *)(tables + vx_load.queued_bytes), bytes / 4,
                    VX_TABLES_OFFSET + vx_load.queued_bytes);
        vx_load.queued_bytes += bytes;
    }
    if (vx_load.queued_bytes == want && head - tail < QUEUE) {
        u16 h[DSP_HEADER / 2];
        u32 sum = 0, i;
        const u16 *t = (const u16 *)tables;
        for (i = 0; i < want / 4; i++)
            sum += ((u32)t[2 * i + 1] << 16) | t[2 * i];
        vx_load.sum = sum;
        if (sum != pk[3]) {
            vx_load.state = BAD_TABLES;   /* never announced: VOX stays silent */
            return;
        }
        for (i = 0; i < DSP_HEADER / 2; i++)
            h[i] = 0;
        put32(&h[0], VX_MAGIC);
        put32(&h[2], want);
        put32(&h[4], sum);
        put32(&h[6], VX_FORMAT);
        put32(&h[8], VX_TABLES_OFFSET);
        vx_load.state = ANNOUNCED;        /* before the ISR can see the chunk */
        header_seq = SEQ_TAG | ((seq + 1) & 0xFFFFu);
        queue_chunk(h, DSP_HEADER / 4, 0);
    }
}

#ifndef VX_HOST_TEST                      /* csrc/vx_unpack_test.c compiles the C above on the PC */
/* The hook at 0x4002e464, in place of `jsr 0x4011d2f4` (isDirty, its argument the screen already
 * pushed): Voyce's store (vy_store.c), the load's UI work, then isDirty as stock, which returns to the UI loop. */
__asm__(
"	.section .text.vx_poll,\"ax\",@progbits\n"
"	.globl	vx_poll\n"
"vx_poll:\n"
"	jsr	vy_store_poll\n"
"	jsr	vx_load_poll\n"
"	jmp	0x4011d2f4\n"
"	.text\n");

/* The hook at 0x40025e82, in place of `move.l 0x402876f8,%d0` (6 bytes, a jmp here); dnfw's
 * wr_frame_hook with VOX's source. Stock: if the skip counter 0x402876f8 is set it counts down and
 * nothing is sent; otherwise send(0xa80, 0x80005e60, 0xabc, 0x800053a4). Here the frame argument is
 * whatever vx_frame_src picks; the rest is stock, then back to 0x40025eb2. The ISR has saved d0-a5
 * on entry, so the C call's d0/d1/a0/a1 are free, as the send's are. */
__asm__(
"	.section .text.vx_frame_hook,\"ax\",@progbits\n"
"	.globl	vx_frame_hook\n"
"vx_frame_hook:\n"
"	move.l	0x402876f8,%d0\n"
"	bne.s	1f\n"
"	pea	0x80005e60\n"
"	jsr	vx_frame_src\n"
"	addq.l	#4,%sp\n"
"	pea	0x800053a4\n"
"	pea	0xabc\n"
"	move.l	%d0,-(%sp)\n"
"	pea	0xa80\n"
"	jsr	0x400cf7be\n"
"	lea	16(%sp),%sp\n"
"	jmp	0x40025eb2\n"
"1:	subq.l	#1,%d0\n"
"	move.l	%d0,0x402876f8\n"
"	jmp	0x40025eb2\n"
"	.text\n");
#endif
