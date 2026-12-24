// vx_fdiv.asm -- Digivoice VOX, stage 4: a fast, exact float32 division (test kernel).
//
// Our own code (Digivoice, AGPL-3.0-or-later), assembled with selache's `selas` at commit
// 2b26d3b (GPL-3.0, used as a tool only) through dnfw's fix-up wrapper, as dnfw does. The
// division routine vx_fd is the one vx_phsrc_fast.asm uses (copied there unchanged, as
// vx_psf_div); this file runs it over a list of operand pairs so it can be checked on its own
// against IEEE float32 division by scripts/vox_asm_check.py (fdiv). It has never run on a DSP.
//
// vx_fdiv(R4 -> {n, in, out}): out[i] = in[2i] / in[2i+1], n pairs.
//
// vx_fd: F0 = F0 / F1, both positive normal float32, correctly rounded (round to nearest even),
// as the C's IEEE division. The SHARC has no divide instruction. Method (modelled first in
// tools/vox_asm/fastdiv_model_v2.py: 600,081 divisions, 0 differ):
//   A, B = the 24-bit significands; bf = B * 2^-23, af = A * 2^-23 (exact floats in [1, 2))
//   y = 24/17 - 8/17 * bf, then three Newton steps y = y * (2 - bf * y): y ~ 1/bf to ~2^-22
//   Qe = trunc(af * y * 2^25) - 16: at most Q = floor(A * 2^25 / B), and within 32 of it
//   Rm = (A << 25) - Qe * B in 32-bit integer arithmetic (low words; the true value is
//        0 <= Rm < 2^31, so the low word is exact)
//   k = trunc(Rm * y * 2^-23) ~ Rm / B; Rm -= k * B; one step up or down so 0 <= Rm < B
//   Q = Qe + k; the result is FLOAT((2Q) | (Rm != 0)) BY (ea - eb - 26): one rounding, with
//   the remainder as a sticky bit (kernel 4's restoring division gives the same Q and sticky).
// About 50 instructions, against about 150 for kernel 4's bit-by-bit division.
// Clobbers R0, R1, R4-R11, R14 (not R2, R3, R12, R13, R15).
//
// The whole file is .NOCOMPRESS. Needs MODE1.RND32 set.

.SECTION/PM seg_pmco;

.GLOBAL vx_fdiv.;
.NOCOMPRESS;
vx_fdiv.:
      I0 = R4;
      R0 = DM(1, I0);
      I1 = R0;                          // in
      R0 = DM(2, I0);
      I2 = R0;                          // out
      R3 = DM(0, I0);                   // n
      LCNTR = R3, DO vx_fdiv_end UNTIL LCE;
        F0 = DM(I1, M6);
        F1 = DM(I1, M6);
        CALL vx_fd;
        DM(I2, M6) = F0;
        NOP;
vx_fdiv_end:
        NOP;
      RTS;

vx_fd:
      R4 = LSHIFT R0 BY -23;            // biased exponents (sign bits are 0)
      R5 = LSHIFT R1 BY -23;
      R4 = R4 - R5;
      R5 = -26;
      R4 = R4 + R5;                     // scale of the result
      R5 = 0x007FFFFF;
      R0 = R0 AND R5;
      R1 = R1 AND R5;
      R5 = 0x00800000;
      R0 = R0 OR R5;                    // A
      R5 = R1 OR R5;                    // B
      R6 = -23;
      F7 = FLOAT R5 BY R6;              // bf
      F8 = FLOAT R0 BY R6;              // af
      R9 = 0x3EF0F0F1;                  // 8/17
      F9 = F9 * F7;
      R6 = 0x3FB4B4B5;                  // 24/17
      F6 = F6 - F9;                     // y = 24/17 - 8/17 * bf
      R10 = 0x40000000;                 // 2.0f
      F9 = F7 * F6;
      F9 = F10 - F9;
      F6 = F6 * F9;                     // Newton 1
      F9 = F7 * F6;
      F9 = F10 - F9;
      F6 = F6 * F9;                     // Newton 2
      F9 = F7 * F6;
      F9 = F10 - F9;
      F6 = F6 * F9;                     // Newton 3: y ~ 1/bf
      F8 = F8 * F6;                     // r ~ A/B
      R9 = 25;
      R8 = TRUNC F8 BY R9;
      R9 = 16;
      R8 = R8 - R9;                     // Qe
      R9 = LSHIFT R0 BY 25;             // A << 25, low word
      R11 = R8 * R5 (SSI);              // Qe * B, low word
      R9 = R9 - R11;                    // Rm
      F11 = FLOAT R9;
      F11 = F11 * F6;
      R14 = 0x34000000;                 // 2^-23
      F11 = F11 * F14;
      R11 = TRUNC F11;                  // k ~ Rm / B
      R14 = R11 * R5 (SSI);
      R9 = R9 - R14;                    // Rm - k B
      IF LT JUMP vx_fd_neg;
      R14 = R9 - R5;
      IF LT JUMP vx_fd_ok;              // 0 <= Rm < B
      R9 = PASS R14;                    // one step up
      R14 = 1;
      R11 = R11 + R14;
      JUMP vx_fd_ok;
vx_fd_neg:
      R9 = R9 + R5;                     // one step down
      R14 = 1;
      R11 = R11 - R14;
vx_fd_ok:
      R8 = R8 + R11;                    // Q
      R7 = R8 + R8;
      R14 = 1;
      R9 = PASS R9;
      IF NE R7 = R7 + R14;              // sticky bit: a remainder left
      F0 = FLOAT R7 BY R4;              // the one rounding
      RTS;
