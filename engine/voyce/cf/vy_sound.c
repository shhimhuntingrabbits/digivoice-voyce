/* Voyce's sound loader, the ColdFire half (Digivoice stage 3, 2026-12-22).
 *
 * The exchange with the DSP (queue, vx_frame_src, queue_chunk, both hooks) and the table unpacker are csrc/vx_load.c's
 * and csrc/vy_load.c's (tools/vox_cf), copied: from dnfw's csrc/waverider/loader.c (commit 3e0a73f931,
 * angellinares/dn2_firmware_explore, AGPL-3.0-or-later). The two decoders are vc_decode.c's (engine/samples/voice_chip_261220),
 * the doubling to 48 kHz is vs_load.c's. The rest is new. Our own code, AGPL-3.0-or-later; see CREDITS.md.
 *
 * From five seconds after start-up, a few chunks a pass of the screen's task:
 *   1. the constant tables: unpacked from the update into VY_TABLES, their word sum checked, sent;
 *   2. when Voyce's +Drive store (csrc/vy_store.c, built without a part: it cannot write) has finished its own look: the
 *      four parts, one after the other: read into VY_BUF, accepted only if the file's hash is the one this build
 *      was made with, then piece by piece decoded and doubled, 700 silent samples at each end. A part that is missing, damaged
 *      or another version is sent as zeros: whatever needs it is silent, nothing else changes;
 *   3. the header, last: from then on the DSP sings (engine/voyce/vy_link.py, loop_source).
 * It reads the +Drive, never writes. No BSS.
 *
 * Defines: VY_PACKED, VY_TABLES, VY_QUEUE, VY_BUF, VY_OFFSET (of the tables in the DSP's load area), VY_MAGIC. vy_gen.h (made by vy_sound.py):
 * VY_TABLE_WORDS, VY_SOUND_WORDS, vy_part_words/bytes/hash, vc_step, vy_mu. */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed char s8;
typedef short s16;

#include "vy_gen.h"

#define FRAME_WORDS   1344                /* 2,688 bytes, the frame the stock ISR sends */
#define HEADER_WORDS  8                   /* 4 DSP words: command|count, dest, seq, sum */
#define CHUNK_WORDS   668u                /* DSP words, the most the DSP's load command takes */
#define QUEUE         16
#define TIMEOUT       24                  /* frames, 16 ms: the reply trails by two or three */
#define GIVE_UP       8                   /* timeouts in a row */
#define SEQ_TAG       0x4C440000u         /* 'LD': no stock reply value looks like it */
#define SLICE         0x10000u            /* bytes unpacked per UI pass */

#define REPLY   0x800053A4u               /* the stock reply copy, filled by the send */
#define ANSWER  0x18                      /* reply word 6: the load command's answer */
#define REFUSED 0x80000000u
#define MASKS   34                        /* frame bytes 34..41: note-on, note-off, copies */
#define TICKS   (*(volatile u32 *)0x466758B0u)   /* the UI's 120 Hz tick (dnfw pool.c) */
#define START   (5 * 120)
#define PACK_MAGIC 0x5658504Bu            /* 'VXPK' (tools/vox_cf/vox_tables.py) */
#define DRIVE_READ ((int (*)(u32, u32, void *))0x4012C59Au)
#define XXH32      ((u32 (*)(const void *, u32, u32))0x4014BE0Eu)
#define PART_SECTOR(n) (0x700000u + 0x800u + (n) * 0x400u)       /* part n = 0..3 (csrc/vy_store.c) */
#define PART_MOST 0x30000u                /* VY_BUF's size */
#define STORE_DONE 9u                     /* vy_store.c's S_DONE; 10 is S_FAILED */
#define GUARD   700u                      /* silent samples at each end of a piece */

enum { WAITING, UNPACKING, TABLES, SOUND, ANNOUNCED, DONE, FAILED, BAD_TABLES };

struct chunk { u16 w[FRAME_WORDS]; };

/* The probe reads this (PEEK, 80 bytes; tools/vox_hw reader: vy_sound_read.py). */
struct vy_sound {
    u32 magic;                            /* 'VYSD' */
    u32 state;                            /* WAITING .. BAD_TABLES */
    u32 queued, sent, resent, acked, refused, timeouts, held;
    u32 unpacked;                         /* bytes of the tables */
    u32 words, want;                      /* DSP words queued, and all of them */
    u32 sum;                              /* of the words queued */
    u32 parts_good, parts_bad;            /* bits 0..3 */
    u32 read_errors;
    u32 header_acked;                     /* 1: the DSP has the header, Voyce may sound */
    u32 store_state;                      /* the store's state when the parts were read */
    u32 begun, ended;                     /* ticks of 1/120 s */
};
volatile struct vy_sound vy_sound __attribute__((section(".data"))) =
    { 0x56595344u, WAITING, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 };

extern volatile u32 vy_store[];           /* csrc/vy_store.c's status: word 1 its state */

static struct chunk *const queue = (struct chunk *)VY_QUEUE;
static volatile u32 head __attribute__((section(".data"))) = 0;   /* UI task: next to fill */
static volatile u32 tail __attribute__((section(".data"))) = 0;   /* ISR: the oldest */
static u32 seq __attribute__((section(".data"))) = 0;
static u32 in_flight __attribute__((section(".data"))) = 0;       /* frames since sent, 0 = none */
static u32 last_clear __attribute__((section(".data"))) = 0;
static u32 timeouts_in_a_row __attribute__((section(".data"))) = 0;
static u32 header_seq __attribute__((section(".data"))) = 0;      /* the header chunk's sequence, once queued */
static u32 src_at __attribute__((section(".data"))) = 0;          /* packed bytes read */

/* where the sound is: the part, words of it still to send, the piece, and the word inside the piece */
static u32 part __attribute__((section(".data"))) = 0;
static u32 part_left __attribute__((section(".data"))) = 0;
static u32 part_good __attribute__((section(".data"))) = 0;
static u32 opened __attribute__((section(".data"))) = 0;
static u32 piece __attribute__((section(".data"))) = 0;
static u32 at __attribute__((section(".data"))) = 0;
static u32 size __attribute__((section(".data"))) = 0;            /* words of the piece, 0 = none decoded */
static u32 mu_at __attribute__((section(".data"))) = 0;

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
            vy_sound.acked++;
            if (mine == header_seq) {
                vy_sound.header_acked = 1;
                vy_sound.ended = TICKS;
                vy_sound.state = DONE;
            }
            in_flight = 0;
            timeouts_in_a_row = 0;
            tail++;
        } else if (answer == (mine ^ REFUSED)) {                   /* refused: send it again */
            vy_sound.refused++;
            in_flight = 0;
            vy_sound.resent++;
        } else if (++in_flight > TIMEOUT) {
            vy_sound.timeouts++;
            in_flight = 0;
            if (++timeouts_in_a_row >= GIVE_UP)
                vy_sound.state = FAILED;
            else
                vy_sound.resent++;
        }
    }
    if (!in_flight && tail != head && vy_sound.state != FAILED) {
        if (clear && last_clear) {
            in_flight = 1;
            vy_sound.sent++;
            last_clear = clear;
            return &queue[tail % QUEUE];              /* the DSP still holds the last frame */
        }
        vy_sound.held++;
    }
    last_clear = clear;
    return frame;
}

/* -- the tables: the LZ4 block layout, every bound checked (csrc/vx_load.c) */
static u32 length(const u8 *src, u32 n, u32 *i, u32 ln)
{
    if (ln == 15) {
        u32 b;
        do {
            if (*i >= n)
                return 0xFFFFFFFFu;
            b = src[(*i)++];
            ln += b;
        } while (b == 255);
    }
    return ln;
}

static int unpack(const u8 *src, u32 n, u8 *dst, u32 limit, u32 stop)
{
    u32 i = src_at, o = vy_sound.unpacked;
    while (i < n && (o < stop || stop >= limit || o >= limit)) {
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
    vy_sound.unpacked = o;
    return i >= n;
}

/* -- a piece of sound: 16-bit samples at 24,000 a second, into PCM (VY_TABLES, free once the tables are queued) */
static s16 *const pcm = (s16 *)VY_TABLES;
static const u8 *const file = (const u8 *)VY_BUF;
static const s8 MOVE[8] = {-2, -2, -2, -2, 3, 4, 11, 13};

static u32 be32(const u8 *p) { return (u32)p[0] << 24 | (u32)p[1] << 16 | (u32)p[2] << 8 | p[3]; }
static u32 be16(const u8 *p) { return (u32)p[0] << 8 | p[1]; }
static s16 lim(int v) { return (s16)(v > 32767 ? 32767 : v < -32768 ? -32768 : v); }

static void dec4(const u8 *c, u32 n, const u8 *a8, int idx, s16 *out)
{
    int a[8], h[8], k;
    u32 i;
    for (k = 0; k < 8; k++) {
        a[k] = (s16)be16(a8 + 2 * k);
        h[k] = 0;
    }
    for (i = 0; i < n; i++) {
        int q = (c[i >> 1] >> (i & 1 ? 4 : 0)) & 15, o, s = 2048, v;
        if (q > 7)
            q -= 16;
        for (k = 0; k < 8; k++)
            s += a[k] * h[k];
        o = 2 * q + 1;
        v = lim((s >> 12) + ((o * (int)vc_step[idx]) >> 4));
        idx += MOVE[(o < 0 ? -o : o) >> 1];
        if (idx < 0)
            idx = 0;
        if (idx > 255)
            idx = 255;
        for (k = 7; k; k--)
            h[k] = h[k - 1];
        h[0] = v;
        out[i] = (s16)v;
    }
}

static void dec8(const u8 *c, u32 n, const int *mu, s16 *out)
{
    int s = 0;
    u32 i;
    for (i = 0; i < n; i++) {
        int b = (s8)c[i], m = mu[(b < 0 ? -b : b) & 127];
        s = (b < 0 ? -m : m) + ((3482 * s + 2048) >> 12);
        out[i] = lim((s + 4) >> 3);
    }
}

static void open_piece(void)
{
    const u8 *h = file + 28 + 72 * piece;
    u32 nm = h[11], ns = be16(h + 12);
    const u8 *c = file + be32(h + 20) + 3 * nm + (nm & 1);
    if (h[9] == 4)
        dec4(c, ns, h + 54, h[10], pcm);
    else
        dec8(c, ns, vy_mu[mu_at++], pcm);
    size = 2 * GUARD + 2 * ns;
    at = 0;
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

/* the next word of the sound; the points between two samples are (-1, 9, 9, -1) / 16 of the four around */
static u32 next_word(void)
{
    u32 o, k, last;
    if (!part_good)
        return 0;
    if (at == size) {
        piece++;
        open_piece();
    }
    o = at++;
    if (o < GUARD || o >= size - GUARD)
        return 0;
    o -= GUARD;
    k = o >> 1;
    if (!(o & 1))
        return fbits(16 * (int)pcm[k]);
    last = (size - 2 * GUARD) / 2 - 1;
    {
        int a = pcm[k ? k - 1 : 0], b = pcm[k], c = pcm[k < last ? k + 1 : last], d = pcm[k + 2 <= last ? k + 2 : last];
        return fbits(9 * (b + c) - a - d);
    }
}

/* the one place this file reads the +Drive: a whole part, from its own place (make_fw.py checks that nothing else here holds the address) */
__attribute__((noipa)) static int read_part(u32 n, u32 len)
{
    if (n > 3u || !len || len > PART_MOST)
        return -100;
    return DRIVE_READ(PART_SECTOR(n), (len + 511u) & ~511u, (void *)VY_BUF);
}

/* read PART into the buffer; it counts only if it is, byte for byte, the file this build was made with */
static void open_part(void)
{
    u32 len = vy_part_bytes[part], tries;
    part_good = 0;
    for (tries = 0; tries < 2 && !part_good; tries++) {
        if (read_part(part, len) < 0)
            vy_sound.read_errors++;
        else if (XXH32((const void *)VY_BUF, len, 0) == vy_part_hash[part])
            part_good = 1;
    }
    if (part_good)
        vy_sound.parts_good |= 1u << part;
    else
        vy_sound.parts_bad |= 1u << part;
    part_left = vy_part_words[part];
    mu_at = vy_part_mu[part];
    piece = 0xFFFFFFFFu;                  /* next_word opens piece 0 */
    at = size = 0;
    opened = 1;
}

static void put32(u16 *w, u32 x)
{
    w[0] = (u16)x;
    w[1] = (u16)(x >> 16);
}

/* close the chunk whose payload of WORDS DSP words is in place; DEST = its place in the load area */
static void queue_chunk(struct chunk *c, u32 words, u32 dest)
{
    u32 sum = 0, i;
    const u16 *p = c->w + HEADER_WORDS;
    for (i = 0; i < words; i++)
        sum += ((u32)p[2 * i + 1] << 16) | p[2 * i];
    seq = (seq + 1) & 0xFFFFu;
    c->w[0] = 4;
    c->w[1] = (u16)words;
    put32(&c->w[2], dest);
    put32(&c->w[4], SEQ_TAG | seq);
    put32(&c->w[6], sum);
    for (i = HEADER_WORDS + 2 * words; i < FRAME_WORDS; i++)
        c->w[i] = 0;                      /* past the payload: zeros */
    vy_sound.sum += sum;
    vy_sound.queued++;
    head++;                               /* published last: the ISR sees a whole chunk */
}

/* The UI task, once a pass. */
void vy_sound_poll(void)
{
    const u32 *pk = (const u32 *)VY_PACKED;
    u32 i, n;

    switch (vy_sound.state) {
    case WAITING:
        if (TICKS < START)
            return;
        if (pk[0] != PACK_MAGIC || pk[2] != 4u * VY_TABLE_WORDS || pk[1] > 0x20000u) {
            vy_sound.state = BAD_TABLES;
            return;
        }
        vy_sound.want = VY_TABLE_WORDS + VY_SOUND_WORDS;
        vy_sound.begun = TICKS;
        vy_sound.state = UNPACKING;
        return;

    case UNPACKING: {
        const u16 *t = (const u16 *)VY_TABLES;
        u32 limit = 4u * VY_TABLE_WORDS, sum = 0;
        int r = unpack((const u8 *)(pk + 4), pk[1], (u8 *)VY_TABLES, limit, vy_sound.unpacked + SLICE);
        if (!r)
            return;
        if (r > 0 && vy_sound.unpacked == limit)
            for (i = 0; i < VY_TABLE_WORDS; i++)
                sum += ((u32)t[2 * i + 1] << 16) | t[2 * i];
        else
            r = -1;
        vy_sound.state = r < 0 || sum != pk[3] ? BAD_TABLES : TABLES;     /* never announced: Voyce stays silent */
        return;
    }

    case TABLES:
        while (head - tail < QUEUE && vy_sound.words < VY_TABLE_WORDS) {
            struct chunk *c = &queue[head % QUEUE];
            const u16 *t = (const u16 *)VY_TABLES + 2 * vy_sound.words;
            n = VY_TABLE_WORDS - vy_sound.words;
            if (n > CHUNK_WORDS)
                n = CHUNK_WORDS;
            for (i = 0; i < 2 * n; i++)
                c->w[HEADER_WORDS + i] = t[i];
            queue_chunk(c, n, VY_OFFSET + 4 * vy_sound.words);
            vy_sound.words += n;
        }
        if (vy_sound.words < VY_TABLE_WORDS || vy_store[1] < STORE_DONE)
            return;                       /* the store is still reading into the same buffer */
        vy_sound.store_state = vy_store[1];
        vy_sound.state = SOUND;
        return;

    case SOUND:
        if (!opened) {
            open_part();                  /* one read a pass */
            return;
        }
        while (head - tail < QUEUE && part_left) {
            struct chunk *c = &queue[head % QUEUE];
            n = part_left < CHUNK_WORDS ? part_left : CHUNK_WORDS;
            for (i = 0; i < n; i++)
                put32(&c->w[HEADER_WORDS + 2 * i], next_word());
            queue_chunk(c, n, VY_OFFSET + 4 * vy_sound.words);
            vy_sound.words += n;
            part_left -= n;
        }
        if (part_left)
            return;
        opened = 0;
        if (++part < 4)
            return;
        vy_sound.state = ANNOUNCED;       /* the header follows, at the next pass with room */
        return;

    case ANNOUNCED:
        if (!header_seq && head - tail < QUEUE) {
            struct chunk *c = &queue[head % QUEUE];
            u16 *h = c->w + HEADER_WORDS;
            put32(&h[0], VY_MAGIC);
            put32(&h[2], vy_sound.words);
            put32(&h[4], vy_sound.sum);
            put32(&h[6], 1);
            put32(&h[8], VY_OFFSET);
            put32(&h[10], vy_sound.parts_good);
            put32(&h[12], 0);
            put32(&h[14], 0);
            header_seq = SEQ_TAG | ((seq + 1) & 0xFFFFu);     /* before the ISR can see the chunk */
            queue_chunk(c, 8, 0);
        }
        return;

    default:
        return;
    }
}

/* The hook at 0x4002e464, in place of `jsr 0x4011d2f4` (isDirty, its argument the screen already pushed): the store's
 * look, the sound's loading, then isDirty as stock, which returns to the UI loop. */
__asm__(
"	.section .text.vx_poll,\"ax\",@progbits\n"
"	.globl	vx_poll\n"
"vx_poll:\n"
"	jsr	vy_store_poll\n"
"	jsr	vy_sound_poll\n"
"	jmp	0x4011d2f4\n"
"	.text\n");

/* The hook at 0x40025e82, in place of `move.l 0x402876f8,%d0` (6 bytes, a jmp here); dnfw's wr_frame_hook, as in
 * csrc/vx_load.c, which explains it. */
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
