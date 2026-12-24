/* The bank's decoder in plain C with 32-bit whole numbers only: the form the ColdFire's loader (stage 2) can take over as it is. 2026-12-20.
   Not chip code yet: this copy is a check that Python and C give the same bits (check_codec.py builds and runs it on the PC).
   The format: FORMAT.md. Our own code (Digivoice, AGPL-3.0-or-later). */
typedef unsigned char u8; typedef signed char s8; typedef unsigned short u16; typedef short s16; typedef unsigned int u32; typedef int s32;
extern const u16 vc_step[256];                                  /* STEP of vc_codec.py */
static const s8 MOVE[8] = {-2, -2, -2, -2, 3, 4, 11, 13};
static u32 be32(const u8 *p) { return (u32)p[0] << 24 | (u32)p[1] << 16 | (u32)p[2] << 8 | p[3]; }
static s32 asr(s32 x, int n) { return x >> n; }                 /* arithmetic, as ColdFire's ASR and both compilers do */
static s16 lim(s32 v) { return (s16)(v > 32767 ? 32767 : v < -32768 ? -32768 : v); }
void vc_dec4(const u8 *c, u32 n, const s16 *a, s32 idx, s16 *out)
{
    s32 h[8] = {0, 0, 0, 0, 0, 0, 0, 0};
    for (u32 i = 0; i < n; i++) {
        s32 q = c[i >> 1] >> (i & 1 ? 4 : 0) & 15, o, s = 2048, v;
        if (q > 7) q -= 16;
        for (int k = 0; k < 8; k++) s += a[k] * h[k];
        o = 2 * q + 1;
        v = lim(asr(s, 12) + asr(o * (s32)vc_step[idx], 4));
        idx += MOVE[(o < 0 ? -o : o) >> 1];
        if (idx < 0) idx = 0;
        if (idx > 255) idx = 255;
        for (int k = 7; k; k--) h[k] = h[k - 1];
        h[0] = v;
        out[i] = (s16)v;
    }
}
void vc_dec8(const u8 *c, u32 n, const s32 *mu, s16 *out)       /* mu[0..255] = the piece's table, entry = code + 128 */
{
    s32 s = 0;
    for (u32 i = 0; i < n; i++) { s = mu[(s8)c[i] + 128] + asr(3482 * s + 2048, 12); out[i] = lim(asr(s + 4, 3)); }
}
#ifdef VC_TEST
#include <stdio.h>
#include <stdlib.h>
#include "vc_tables.h"                                          /* made by check_codec.py: vc_step and, for every 8-bit piece, its table */
int main(int argc, char **argv)
{
    static u8 d[1 << 20]; static s16 out[1 << 16]; FILE *o = fopen(argv[1], "wb"); int m8 = 0;
    for (int f = 2; f < argc; f++) {
        FILE *p = fopen(argv[f], "rb"); fread(d, 1, sizeof d, p); fclose(p);
        int n = d[6] << 8 | d[7];
        for (int j = 0; j < n; j++) {
            const u8 *h = d + 28 + 72 * j; u32 nm = h[11], ns = h[12] << 8 | h[13], at = be32(h + 20); s16 a[8];
            for (int k = 0; k < 8; k++) a[k] = (s16)(h[54 + 2 * k] << 8 | h[55 + 2 * k]);
            const u8 *c = d + at + 3 * nm + (nm & 1);
            if (h[9] == 4) vc_dec4(c, ns, a, h[10], out); else vc_dec8(c, ns, vc_mu[m8++], out);
            for (u32 i = 0; i < ns; i++) { u8 b[2] = {(u8)(out[i] >> 8), (u8)out[i]}; fwrite(b, 1, 2, o); }   /* big-endian on any machine */
        }
    }
    fclose(o); return 0;
}
#endif
