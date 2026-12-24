/* Voyce's sound store on the +Drive, the ColdFire half (Digivoice, stage 2, session 37, 2026-12-20).
 *
 * Plan: docs/voice_synth_chip_plan_261220.md, section 1 and "For the sessions that build it"; this stage's note:
 * docs/voyce_store_stage2_261220.md. Our own code (AGPL-3.0-or-later). The design follows dnfw's Waverider store
 * (angellinares/dn2_firmware_explore, commit 3e0a73f931, AGPL-3.0-or-later: csrc/wrstore/store.c and route.c,
 * docs/waverider-store.md, docs/drive-storage-research.md): two copies of the header, the valid newer one wins, a tie
 * keeps copy A; writes go data first, then the header copy that is not current; the firmware's own XXH32
 * (0x4014be0e) for every hash; the stock block routines 0x4012c59a (read) and 0x4012c780 (write). See CREDITS.md.
 *
 * THE PLACE: 4 MB from sector 0x700000 (3.5 GB in), past Elektron's slots (they end at 2,224 MiB) and past
 * Waverider's region (0x600000..0x641000). Sectors, from the place's start:
 *   0x0000  header copy A (one sector)          0x0400  header copy B (one sector)
 *   0x0800 + (n - 1) * 0x400  part n (n = 1..4), at most 512 KB each; 0x1800..0x2000 spare
 * Each header copy and each part starts its own 512 KB erase group.
 *
 * A HEADER (512 bytes, big-endian): 0 'VYST', 4 version 1 (u16), 6 header bytes 128 (u16), 8 generation,
 * 12 parts 4, 16 the place's sectors 0x2000, 20 zero, 24 + 24 (n - 1): part n's entry {flags (bit 0: this part is
 * good), part number, start sector (from the place), length in bytes, XXH32 of the part file, sounds version},
 * 120 zero, 124 XXH32 of bytes 0..123, then zeros. Valid when all of that checks and every good entry names its own
 * fixed place. The "this part is good" mark is the entry's bit 0, and it is written last.
 *
 * WHAT A BUILD DOES, once, from the screen's task (the UI loop's hook, vx_poll in csrc/vy_load.c), a step a pass:
 *   1. checks the part it carries (VY_PART_NO 1..4; 0 = a read-only build that carries none and cannot write):
 *      'VSB1', its number, its length, its own CRC-32 (engine/samples/voice_chip_261220/FORMAT.md);
 *   2. reads both header copies; if neither is valid and neither carries our mark, reads the whole place: it must
 *      be blank (every non-header sector all 0x00 or all 0xFF, the header sectors blank or ours), else it is
 *      somebody else's and NOTHING is written;
 *   3. writes its part only when it is missing, older, damaged, or the same version with other contents: first the
 *      other header copy with the part's mark cleared (only if it was set), then the part in 64 KB slices, then
 *      reads it all back and compares byte for byte (one retry), then the other header copy with the mark set;
 *   4. reads every part the current header marks good and checks its XXH32 and 'VSB1' fields: good or damaged.
 * A power cut anywhere leaves a part either marked good with good data, or not marked: never half good.
 *
 * ONE ROUTINE WRITES: vy_drive_write, the only caller of 0x4012c780 (tools/vox_cf/vy_store_gate.py checks the
 * linked image). It refuses any range that is not a header copy or inside a part's own extent, and refuses when
 * called with interrupts masked (the audio interrupt, or any code that masked them): the stock routine takes the
 * driver's lock, which only a task may wait on.
 *
 * Defines: VY_PART_NO (0..4), VY_PART (where the platform loader put the part file, 16-byte aligned, padded with
 * zeros to whole sectors), VY_PART_BYTES (the file's length), VY_BUF (192 KB of free RAM, 16-byte aligned), VY_HDR
 * (1.5 KB of free RAM, 16-byte aligned). No BSS. */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#define DRIVE_READ   ((int (*)(u32, u32, void *))0x4012C59Au)
#define XXH32        ((u32 (*)(const void *, u32, u32))0x4014BE0Eu)
#define TICKS        (*(volatile u32 *)0x466758B0u)   /* the UI's 120 Hz tick (dnfw pool.c) */
#define START        (4 * 120)                         /* four seconds after boot, before the sound loader's five */

#define REGION         0x700000u                       /* the place's first sector */
#define REGION_SECTORS 0x2000u                         /* 4 MB */
#define HDR_A          0x0000u
#define HDR_B          0x0400u
#define PART0          0x0800u                         /* part 1's first sector, from the place */
#define PART_SECTORS   0x0400u                         /* 512 KB: a part's fixed extent */
#define PART_MAX       (PART_SECTORS * 512u)
#define PARTS          4
#define SLICE          128u                            /* sectors a pass: 64 KB */
#define BUF_BYTES      0x30000u                        /* VY_BUF's size: the largest part, rounded up */
#define MAGIC          0x56595354u                     /* 'VYST' */
#define VSB1           0x56534231u
#define E_FLAGS 0
#define E_PART 4
#define E_START 8
#define E_LENGTH 12
#define E_HASH 16
#define E_VERSION 20

enum { S_WAIT, S_HEADERS, S_SCAN, S_CHECK_MINE, S_UNMARK, S_WRITE, S_READBACK, S_MARK, S_VERIFY, S_DONE, S_FAILED };
enum { P_UNKNOWN, P_BLANK, P_OURS, P_FOREIGN };
enum { A_NONE, A_ALREADY, A_WRITTEN, A_NEWER_KEPT, A_REFUSED_PLACE, A_BAD_PART, A_READ_ONLY };
enum { PS_ABSENT, PS_GOOD, PS_DAMAGED };

/* What the probe reads (PEEK, 104 bytes); counters only grow. tools/vox_hw/vy_store_read.py decodes it. */
struct vy_store {
    u32 magic;                /* 'VYST' */
    u32 state;                /* S_* */
    u32 build_part;           /* the part this build carries, 0 = read-only */
    u32 build_version;        /* its sounds version */
    u32 place;                /* P_* */
    u32 copy;                 /* the current header copy: 0 A, 1 B, 0xFF none */
    u32 generation;           /* the current header's */
    u32 part_state[PARTS];    /* PS_* after the last check */
    u32 part_version[PARTS];
    u32 action;               /* A_*: what this boot did with the part it carries */
    u32 writes;               /* guarded writes that went through */
    u32 refused;              /* guarded writes refused */
    u32 last_refused;         /* the sector of the last one */
    u32 read_errors, write_errors, readback_bad, first_foreign, retries, own_hash;
    u32 headers;              /* bit 0 A valid, bit 1 B valid, bit 2 A has our mark, bit 3 B has our mark */
};
volatile struct vy_store vy_store __attribute__((section(".data"))) =
    { MAGIC, S_WAIT, VY_PART_NO, 0, P_UNKNOWN, 0xFF, 0, {0, 0, 0, 0}, {0, 0, 0, 0}, A_NONE,
      0, 0, 0, 0, 0, 0, 0, 0, 0, 0 };

static u32 done __attribute__((section(".data"))) = 0;      /* sectors done of the step in hand */
static u32 vstep __attribute__((section(".data"))) = 0;     /* the part S_VERIFY is on, 0..3 */
static u32 own_ok __attribute__((section(".data"))) = 0;    /* the carried part checked out */
static u32 mine_ok __attribute__((section(".data"))) = 0;   /* our part on the +Drive checked out */

static u8 *const buf = (u8 *)VY_BUF;
static u8 *const hdr = (u8 *)VY_HDR;                        /* [0..511] copy A, [512..1023] copy B */
static u8 *const cur = (u8 *)VY_HDR + 1024;                 /* the current header (or zeros), and the next one built here */
static const u8 *const part = (const u8 *)VY_PART;

static u32 be32(const u8 *p) { return (u32)p[0] << 24 | (u32)p[1] << 16 | (u32)p[2] << 8 | p[3]; }
static u32 be16(const u8 *p) { return (u32)p[0] << 8 | p[1]; }
static u32 sectors_of(u32 bytes) { return (bytes + 511u) >> 9; }
static u32 part_start(u32 n) { return PART0 + (n - 1u) * PART_SECTORS; }    /* n = 1..4 */
static u8 *entry(u8 *h, u32 n) { return h + 24 + 24 * (n - 1u); }

static int vy_read(u32 sector, u32 bytes, void *dst)
{
    int rc = DRIVE_READ(sector, bytes, dst);
    if (rc < 0)
        vy_store.read_errors++;
    return rc;
}

#if VY_PART_NO
/* THE ONLY WRITER. -> the stock routine's result, or -100 refused (nothing written).
 * noipa (2026-12-20, found by the emulator's guard test): without it GCC's interprocedural bit tracking saw that every
 * caller in this file passes whole sectors and dropped the "bytes & 511" test, so a direct call with 513 bytes went
 * through. The guard must hold whatever the callers pass, so neither function may be specialised for its callers. */
static u32 sr_mask(void)
{
    u32 sr;
    __asm__ volatile ("move.w %%sr,%0" : "=d" (sr));
    return sr & 0x0700u;
}

__attribute__((noipa)) static int allowed(u32 sector, u32 bytes)
{
    u32 n = bytes >> 9, p;
    if (!bytes || (bytes & 511u) || bytes > PART_MAX)
        return 0;
    if (bytes == 512u && (sector == REGION + HDR_A || sector == REGION + HDR_B))
        return 1;
    for (p = 1; p <= PARTS; p++) {
        u32 lo = REGION + part_start(p), hi = lo + PART_SECTORS;
        if (sector >= lo && sector < hi && n <= hi - sector)
            return 1;
    }
    return 0;
}

__attribute__((noipa)) static int vy_drive_write(u32 sector, u32 bytes, const void *src)
{
    int rc;
    if (!allowed(sector, bytes) || sr_mask()) {
        vy_store.refused++;
        vy_store.last_refused = sector;
        return -100;
    }
    rc = ((int (*)(u32, u32, const void *))0x4012C780u)(sector, bytes, src);
    if (rc < 0)
        vy_store.write_errors++;
    else
        vy_store.writes++;
    return rc;
}
#endif

/* CRC-32 as zlib makes it (reflected 0xEDB88320), a nibble at a time. */
static const u32 crc_nib[16] = {
    0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu, 0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
    0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu, 0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu };

static u32 crc32(const u8 *p, u32 n)
{
    u32 c = 0xFFFFFFFFu;
    while (n--) {
        c ^= *p++;
        c = (c >> 4) ^ crc_nib[c & 15u];
        c = (c >> 4) ^ crc_nib[c & 15u];
    }
    return ~c;
}

/* A part file's own fields: 'VSB1', part N, its length LEN, its sounds version. -> 1 when they hold. */
static int vsb_ok(const u8 *f, u32 n, u32 len)
{
    return be32(f) == VSB1 && be16(f + 4) == n && be32(f + 8) == len && len >= 28u && len <= PART_MAX;
}

/* -> the generation of header H if it is valid, else 0 */
static u32 header_ok(const u8 *h)
{
    u32 n;
    if (be32(h) != MAGIC || be32(h + 4) != 0x00010080u || be32(h + 12) != PARTS || be32(h + 16) != REGION_SECTORS
            || be32(h + 124) != XXH32(h, 124, 0) || !be32(h + 8))
        return 0;
    for (n = 1; n <= PARTS; n++) {
        const u8 *e = h + 24 + 24 * (n - 1u);
        if ((be32(e + E_FLAGS) & 1u) && (be32(e + E_PART) != n || be32(e + E_START) != part_start(n)
                                         || be32(e + E_LENGTH) < 28u || be32(e + E_LENGTH) > PART_MAX))
            return 0;
    }
    return be32(h + 8);
}

static int blank(const u8 *s)
{
    u32 i, a = 0, o = 0xFFu;
    for (i = 0; i < 512u; i++) {
        a |= s[i];
        o &= s[i];
    }
    return !a || o == 0xFFu;
}

#if VY_PART_NO
static void put32(u8 *p, u32 v) { p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v; }

/* The next header: CUR with part N's entry set (GOOD) or cleared, generation + 1, into the copy that is not current. */
static int write_header(u32 good)
{
    u8 *h = cur;
    u8 *e = entry(h, VY_PART_NO);
    u32 i, target = vy_store.copy == 0 ? 1u : 0u, gen = vy_store.generation + 1u;
    put32(h, MAGIC);
    put32(h + 4, 0x00010080u);
    put32(h + 8, gen);
    put32(h + 12, PARTS);
    put32(h + 16, REGION_SECTORS);
    put32(h + 20, 0);
    for (i = 0; i < 24u; i++)
        e[i] = 0;
    if (good) {
        put32(e + E_FLAGS, 1);
        put32(e + E_PART, VY_PART_NO);
        put32(e + E_START, part_start(VY_PART_NO));
        put32(e + E_LENGTH, VY_PART_BYTES);
        put32(e + E_HASH, vy_store.own_hash);
        put32(e + E_VERSION, vy_store.build_version);
    }
    for (i = 120; i < 512u; i++)
        h[i] = 0;
    put32(h + 124, XXH32(h, 124, 0));
    if (vy_drive_write(REGION + (target ? HDR_B : HDR_A), 512, h) < 0)
        return -1;
    vy_store.copy = target;
    vy_store.generation = gen;
    return 0;
}
#endif

static void fail(void)
{
    vy_store.state = S_FAILED;
}

/* The screen's task, once a pass (csrc/vy_load.c's vx_poll). */
void vy_store_poll(void)
{
    u32 n, i;
    switch (vy_store.state) {
    case S_WAIT:
        if (TICKS < START)
            return;
        if (VY_PART_NO) {
            u32 len = VY_PART_BYTES;
            own_ok = VY_PART_NO <= PARTS && vsb_ok(part, VY_PART_NO, len) && crc32(part + 28, len - 28u) == be32(part + 12);
            if (own_ok) {
                vy_store.build_version = be32(part + 16);
                vy_store.own_hash = XXH32(part, len, 0);
            }
        }
        vy_store.state = S_HEADERS;
        return;

    case S_HEADERS: {
        u32 ga, gb;
        if (vy_read(REGION + HDR_A, 512, hdr) < 0 || vy_read(REGION + HDR_B, 512, hdr + 512) < 0) {
            fail();
            return;
        }
        ga = header_ok(hdr);
        gb = header_ok(hdr + 512);
        vy_store.headers = (ga ? 1u : 0u) | (gb ? 2u : 0u) | (be32(hdr) == MAGIC ? 4u : 0u)
                           | (be32(hdr + 512) == MAGIC ? 8u : 0u);
        for (i = 0; i < 512u; i++)
            cur[i] = 0;
        if (ga || gb) {
            const u8 *h = gb > ga ? hdr + 512 : hdr;            /* the newer; a tie keeps A */
            vy_store.copy = gb > ga ? 1u : 0u;
            vy_store.generation = gb > ga ? gb : ga;
            for (i = 0; i < 512u; i++)
                cur[i] = h[i];
            vy_store.place = P_OURS;
            vy_store.state = S_CHECK_MINE;
        } else if (vy_store.headers & 12u) {
            vy_store.place = P_OURS;                            /* our mark, but neither copy checks: start again from generation 0 */
            vy_store.state = S_CHECK_MINE;
        } else {
            done = 0;
            vy_store.state = S_SCAN;
        }
        return;
    }

    case S_SCAN:                                                /* no header of ours: the whole place must be blank */
        n = REGION_SECTORS - done < SLICE ? REGION_SECTORS - done : SLICE;
        if (vy_read(REGION + done, n << 9, buf) < 0) {
            fail();
            return;
        }
        for (i = 0; i < n; i++) {
            u32 s = done + i;
            const u8 *p = buf + (i << 9);
            if (!blank(p) && !((s == HDR_A || s == HDR_B) && be32(p) == MAGIC)) {
                vy_store.place = P_FOREIGN;
                vy_store.first_foreign = REGION + s;
                vy_store.action = A_REFUSED_PLACE;
                vstep = 0;
                vy_store.state = S_VERIFY;                      /* nothing of ours to check: straight to the end */
                return;
            }
        }
        done += n;
        if (done == REGION_SECTORS) {
            vy_store.place = P_BLANK;
            vy_store.state = S_CHECK_MINE;
        }
        return;

    case S_CHECK_MINE: {                                        /* does the part this build carries need writing? */
        const u8 *e = entry(cur, VY_PART_NO ? VY_PART_NO : 1);
        if (!VY_PART_NO) {
            vy_store.action = A_READ_ONLY;
        } else if (!own_ok) {
            vy_store.action = A_BAD_PART;
        } else {
            mine_ok = 0;
            if (be32(e + E_FLAGS) & 1u) {
                u32 len = be32(e + E_LENGTH);
                if (vy_read(REGION + part_start(VY_PART_NO), sectors_of(len) << 9, buf) < 0) {
                    fail();
                    return;
                }
                mine_ok = XXH32(buf, len, 0) == be32(e + E_HASH) && vsb_ok(buf, VY_PART_NO, len)
                          && be32(buf + 16) == be32(e + E_VERSION);
            }
            if (mine_ok && be32(e + E_VERSION) > vy_store.build_version)
                vy_store.action = A_NEWER_KEPT;
            else if (mine_ok && be32(e + E_VERSION) == vy_store.build_version && be32(e + E_HASH) == vy_store.own_hash)
                vy_store.action = A_ALREADY;
            else {
                done = 0;
                vy_store.state = (be32(e + E_FLAGS) & 1u) ? S_UNMARK : S_WRITE;
                return;
            }
        }
        vstep = 0;
        vy_store.state = S_VERIFY;
        return;
    }

#if VY_PART_NO
    case S_UNMARK:                                              /* the mark goes first, so old data is never taken for new */
        if (write_header(0) < 0) {
            fail();
            return;
        }
        done = 0;
        vy_store.state = S_WRITE;
        return;

    case S_WRITE:
        n = sectors_of(VY_PART_BYTES) - done;
        if (n > SLICE)
            n = SLICE;
        if (vy_drive_write(REGION + part_start(VY_PART_NO) + done, n << 9, part + (done << 9)) < 0) {
            fail();
            return;
        }
        done += n;
        if (done == sectors_of(VY_PART_BYTES)) {
            done = 0;
            vy_store.state = S_READBACK;
        }
        return;

    case S_READBACK:
        n = sectors_of(VY_PART_BYTES) - done;
        if (n > SLICE)
            n = SLICE;
        if (vy_read(REGION + part_start(VY_PART_NO) + done, n << 9, buf + (done << 9)) < 0) {
            fail();
            return;
        }
        done += n;
        if (done < sectors_of(VY_PART_BYTES))
            return;
        for (i = 0; i < done << 9 && buf[i] == part[i]; i++)
            ;
        if (i < done << 9 || XXH32(buf, VY_PART_BYTES, 0) != vy_store.own_hash) {
            vy_store.readback_bad++;
            done = 0;
            if (vy_store.retries++ < 1u) {
                vy_store.state = S_WRITE;                       /* once more */
                return;
            }
            fail();                                             /* the mark stays cleared: the part reads as missing */
            return;
        }
        vy_store.state = S_MARK;
        return;

    case S_MARK:                                                /* last: "this part is good" */
        if (write_header(1) < 0) {
            fail();
            return;
        }
        vy_store.action = A_WRITTEN;
        vstep = 0;
        vy_store.state = S_VERIFY;
        return;
#endif

    case S_VERIFY:                                              /* the reader: every part the current header marks good */
        if (vstep < PARTS) {
            u32 p = vstep + 1u;
            const u8 *e = entry(cur, p);
            vy_store.part_state[vstep] = PS_ABSENT;
            vy_store.part_version[vstep] = 0;
            if (vy_store.place == P_OURS || vy_store.generation) {
                if (be32(e + E_FLAGS) & 1u) {
                    u32 len = be32(e + E_LENGTH);
                    if (vy_read(REGION + part_start(p), sectors_of(len) << 9, buf) < 0) {
                        fail();
                        return;
                    }
                    if (XXH32(buf, len, 0) == be32(e + E_HASH) && vsb_ok(buf, p, len) && be32(buf + 16) == be32(e + E_VERSION)) {
                        vy_store.part_state[vstep] = PS_GOOD;
                        vy_store.part_version[vstep] = be32(e + E_VERSION);
                    } else {
                        vy_store.part_state[vstep] = PS_DAMAGED;
                    }
                }
            }
            vstep++;
            return;
        }
        vy_store.state = S_DONE;
        return;

    default:                                                    /* S_DONE, S_FAILED: nothing more this boot */
        return;
    }
}
