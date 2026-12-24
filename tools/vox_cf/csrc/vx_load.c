/* VOX's table loader, the ColdFire half (Digivoice, stage 5.5, 2026-12-16).
 *
 * Source: dnfw's csrc/waverider/loader.c (angellinares/dn2_firmware_explore, commit 3e0a73f931,
 * AGPL-3.0-or-later): its chunk queue, the frame ISR's choice between the frame and a chunk (only
 * when this frame and the last one sent carry no note events), one chunk in flight, the answer in
 * reply word 6, resend on refusal or timeout, and the bounded give-up; and its frame hook at
 * 0x40025e82, unchanged but for the names. Cut down: no +Drive (VOX's tables are in RAM), no
 * Waverider event, scope or sync calls. Added: the tables arrive packed in a platform CODE chunk
 * and are unpacked here, a slice per UI pass (vx_unpack, our own decoder of the LZ4 block layout,
 * tools/vox_cf/vox_tables.py), and the header that tells the DSP the tables are whole goes last.
 * See CREDITS.md. docs/drive-load-command.md (dnfw) has the protocol and its measurements.
 *
 * - The UI task (vx_poll, at the UI loop's redraw test 0x4002e464): five seconds after boot it
 *   unpacks the tables into RAM a slice at a time and queues them as load chunks to the DSP's load
 *   area, AREA + VX_TABLES_OFFSET on; once every byte is queued and its sum matches, the 32-byte
 *   header (magic 'VXT1', bytes, word sum, format) to AREA + 0. A table that doesn't unpack to its
 *   sum is never announced: VOX stays silent, nothing else changes.
 * - The audio ISR (vx_frame_src, from the hook at 0x40025e82 just before the stock send) sends the
 *   frame the stock code built, or the oldest chunk in its place (dnfw's rule, above).
 *
 * Byte order: the ColdFire sends 16-bit words; DSP word k is ColdFire words 2k (low half) and 2k+1
 * (high half). vox_tables.py swaps each byte pair of the tables before packing, so a plain copy of
 * the unpacked bytes lands in DDR as vox_data.bin.
 *
 * Defines (vox_load_build.py, from vox_tables.py): VX_PACKED (the packed chunk: 'VXPK', packed
 * bytes, unpacked bytes, word sum, then the data), VX_TABLES (the unpacked tables' RAM), VX_QUEUE,
 * VX_TABLES_OFFSET, VX_AREA_BYTES, VX_MAGIC, VX_FORMAT. No BSS (nothing zeroes it): every static is
 * in .data.
 */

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
#define PACK_MAGIC 0x5658504Bu            /* 'VXPK' */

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
static u32 src_at __attribute__((section(".data"))) = 0;          /* the unpacker's place in the packed data */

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

static u32 length(const u8 *src, u32 n, u32 *i, u32 len)
{
    u32 b;
    if (len != 15)
        return len;
    do {
        if (*i >= n)
            return 0xFFFFFFFFu;
        b = src[(*i)++];
        len += b;
    } while (b == 255);
    return len;
}

/* Unpack until OUT reaches STOP (or the input ends): -> 0 going, 1 finished, -1 bad data. */
static int vx_unpack(const u8 *src, u32 n, u8 *dst, u32 limit, u32 stop)
{
    u32 i = src_at, o = vx_load.unpacked;
    while (i < n && (o < stop || stop >= limit || o >= limit)) {   /* a full output still reads to the input's end */
        u32 tok = src[i++];
        u32 ln = length(src, n, &i, tok >> 4), ml, dist;
        if (ln == 0xFFFFFFFFu || ln > n - i || ln > limit - o)
            return -1;
        while (ln--)
            dst[o++] = src[i++];
        if (i == n)
            break;
        if (n - i < 2)
            return -1;
        dist = src[i] | (u32)src[i + 1] << 8;
        i += 2;
        ml = length(src, n, &i, tok & 15);
        if (ml == 0xFFFFFFFFu)
            return -1;
        ml += 4;
        if (!dist || dist > o || ml > limit - o)
            return -1;
        while (ml--) {
            dst[o] = dst[o - dist];
            o++;
        }
    }
    src_at = i;
    vx_load.unpacked = o;
    return i >= n;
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

static void put32(u16 *w, u32 x)
{
    w[0] = (u16)x;
    w[1] = (u16)(x >> 16);
}

/* The UI task, once a pass. */
void vx_load_poll(void)
{
    const u32 *pk = (const u32 *)VX_PACKED;
    const u8 *packed = (const u8 *)(VX_PACKED + 16);
    u8 *tables = (u8 *)VX_TABLES;
    u32 want = pk[2];

    if (vx_load.state == WAITING) {
        if (TICKS < START)
            return;
        if (pk[0] != PACK_MAGIC || want % 4 || want > VX_AREA_BYTES - VX_TABLES_OFFSET) {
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
        int rc = vx_unpack(packed, pk[1], tables, want, stop > want ? want : stop);
        if (rc < 0 || (rc == 1 && vx_load.unpacked != want) || (rc == 0 && vx_load.unpacked >= want)) {
            vx_load.state = BAD_TABLES;
            return;
        }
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
 * pushed): the load's UI work, then isDirty as stock, which returns to the UI loop. */
__asm__(
"	.section .text.vx_poll,\"ax\",@progbits\n"
"	.globl	vx_poll\n"
"vx_poll:\n"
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
