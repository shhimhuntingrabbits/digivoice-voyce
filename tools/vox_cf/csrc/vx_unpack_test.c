/* PC test of vx_load.c's unpacker (Digivoice, stage 5.5, 2026-12-16). Our own code.
 *
 *   vx_unpack_test <packed.bin> <want.bin> <slice>
 *
 * tools/vox_cf/check_load_host.py writes the inputs and compiles this with MSVC. packed.bin is the packed data alone
 * (the platform chunk's bytes after its 16-byte header), want.bin the bytes the ColdFire must hold after unpacking
 * (the swapped tables). Runs vx_unpack exactly as vx_load_poll does, SLICE bytes a call, and compares; then feeds it
 * damaged inputs (truncated, a bad distance, a length past the limit) and requires each to be refused (-1) without a
 * write past the output's limit. Only vx_unpack is exercised: the rest of vx_load.c names ColdFire addresses and is
 * checked in digikit's ColdFire emulator (tools/vox_cf/emu_vox_load.py). Exit 0 = pass. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define VX_HOST_TEST 1
#define VX_PACKED 0u
#define VX_TABLES 0u
#define VX_QUEUE  0u
#define VX_TABLES_OFFSET 0x1000u
#define VX_AREA_BYTES 0x180000u
#define VX_MAGIC 0x31545856u
#define VX_FORMAT 1u
#pragma warning(disable: 4312 4311 4302)
#define __attribute__(x)                  /* GCC only: the .data placement means nothing on the PC */
#include "vx_load.c"

static unsigned char *slurp(const char *path, unsigned *n)
{
    FILE *f = fopen(path, "rb");
    unsigned char *b;
    long len;
    if (!f) { perror(path); exit(2); }
    fseek(f, 0, SEEK_END); len = ftell(f); fseek(f, 0, SEEK_SET);
    b = malloc(len + 1);
    if (fread(b, 1, len, f) != (size_t)len) { perror(path); exit(2); }
    fclose(f);
    *n = (unsigned)len;
    return b;
}

/* -> the call count, or -1 if vx_unpack refused; OUT gets the bytes; GUARD bytes past LIMIT must stay 0xA5 */
static int run(const unsigned char *src, unsigned n, unsigned char *out, unsigned limit, unsigned slice)
{
    int calls = 0, rc = 0;
    src_at = 0;
    vx_load.unpacked = 0;
    while (rc == 0) {
        unsigned stop = vx_load.unpacked + slice;
        rc = vx_unpack(src, n, out, limit, stop > limit ? limit : stop);
        calls++;
        if (rc == 0 && vx_load.unpacked >= limit && src_at < n)
            return -1;                    /* the poll's own test: output full, input left */
        if (calls > 1000000)
            return -1;
    }
    return rc < 0 ? -1 : calls;
}

static int guard_ok(const unsigned char *out, unsigned limit)
{
    for (unsigned i = 0; i < 4096; i++)
        if (out[limit + i] != 0xA5)
            return 0;
    return 1;
}

int main(int argc, char **argv)
{
    unsigned np, nw, slice, fails = 0;
    unsigned char *packed, *want, *out, *bad;
    int calls;
    if (argc != 4) { fprintf(stderr, "usage: vx_unpack_test packed.bin want.bin slice\n"); return 2; }
    packed = slurp(argv[1], &np);
    want = slurp(argv[2], &nw);
    slice = (unsigned)strtoul(argv[3], 0, 0);
    out = malloc(nw + 4096);
    memset(out, 0xA5, nw + 4096);
    calls = run(packed, np, out, nw, slice);
    if (calls < 0 || vx_load.unpacked != nw || memcmp(out, want, nw) || !guard_ok(out, nw)) {
        printf("FAIL: whole tables (calls %d, unpacked %u of %u)\n", calls, vx_load.unpacked, nw);
        fails++;
    } else
        printf("whole tables: %u -> %u B in %d calls of %u B, identical\n", np, nw, calls, slice);

    /* damaged inputs: each must be refused, nothing written past the limit */
    bad = malloc(np);
    {
        unsigned cuts[3] = { np / 3, np / 2 + 1, np - 1 };
        for (int k = 0; k < 3; k++) {
            memset(out, 0xA5, nw + 4096);
            calls = run(packed, cuts[k], out, nw, slice);
            int unp = vx_load.unpacked;
            int whole = calls >= 0 && (unsigned)unp == nw;
            /* refused or short, or (a cut that only drops the empty end token) the exact tables: never wrong bytes */
            int ok = (!whole || !memcmp(out, want, nw)) && guard_ok(out, nw);
            printf("truncated to %u B: %s (unpacked %d)\n", cuts[k],
                   !ok ? "FAIL" : whole ? "exact (only the end token cut)" : "not whole, as it must be", unp);
            fails += !ok;
        }
    }
    {   /* a smaller limit than the data: refused, never past the limit */
        unsigned lim = nw / 2;
        memset(out, 0xA5, nw + 4096);
        memset(out + lim, 0xA5, 4096);
        calls = run(packed, np, out, lim, slice);
        int ok = calls < 0 && guard_ok(out, lim);
        printf("limit %u (half): %s\n", lim, ok ? "refused, nothing past the limit" : "FAIL");
        fails += !ok;
    }
    {   /* a distance of 0 in the first match: refused */
        unsigned i = 0, tok = packed[0], ln = tok >> 4;
        memcpy(bad, packed, np);
        i = 1;
        if (ln == 15) { while (bad[i] == 255) i++; ln += bad[i++]; }
        i += ln;
        bad[i] = 0; bad[i + 1] = 0;
        memset(out, 0xA5, nw + 4096);
        calls = run(bad, np, out, nw, slice);
        int ok = calls < 0 && guard_ok(out, nw);
        printf("distance 0 at byte %u: %s\n", i, ok ? "refused" : "FAIL");
        fails += !ok;
        /* a distance past what is written: refused */
        bad[i] = 0xFF; bad[i + 1] = 0xFF;
        memset(out, 0xA5, nw + 4096);
        calls = run(bad, np, out, nw, slice);
        ok = calls < 0 && guard_ok(out, nw);
        printf("distance 65535 at byte %u: %s\n", i, ok ? "refused" : "FAIL");
        fails += !ok;
    }
    printf(fails ? "FAIL\n" : "PASS\n");
    return fails ? 1 : 0;
}
