"""Voyce stage 3 (2026-12-22): the hand-written parts of the chip engine, each with its C twin for the PC. Loops over samples, and the division.

The sample loop of vy_mix and the filter vy_fir are vs_gen.py's (the load test singers, proven on the owner's unit 2026-12-20); vy_div is vx_fdiv.asm's vx_fd (exact float32 division, its method and check
are described there). Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "tools/vox_cf")]
import vs_const as VC                                 # noqa: E402
K = VC.K
R = lambda *a: {("r", x) for x in a}                  # noqa: E731
I = lambda *a: {("i", x) for x in a}                  # noqa: E731,E741
ALL = R(*range(16)) | I(0, 1, 2, 3, 4, 5)

C_DIV = "static u32 vy_div(u32 a, u32 b) { return F(a) > 0.f ? U(F(a) / F(b)) : 0; }"
C_MIX = """static u32 vy_mix(u32 p, u32 mix) { u32 h = 0; for (; p; p = M(p + 12)) { s32 rest = (s32)M(p + 8); if (rest > 0) { h |= 16; M(p + 8) = rest - 16; u32 g = p + 16;
  for (int k = 0; k < 4; k++, g += 32) {
    u32 z = M(g + 4); if ((s32)z <= 0) continue;
    int at = z >> 16, left = z & 0xffff, n = 16 - at; if (n > left) n = left;
    M(g + 4) = left - n; if (n <= 0) continue;
    float pos = F(M(g)), w = F(M(g + 8)), d = F(M(g + 12)), e = F(M(g + 20)), st = F(M(g + 24)), eg = F(M(g + 28)); u32 x = M(g + 16), o = mix + 4 + 4 * at;
    s32 j = (s32)pos; float r = pos - (float)j;
    lo = pos < lo ? pos : lo;
    for (int i = 0; i < n; i++, o += 4) {
      float a = F(M(x + 4 * j)), b = F(M(x + 4 * j + 4)), y = a - b; y = y * r; y = a - y; y = y * w; M(o) = U(F(M(o)) + y);
      pos = pos + st; float ew = e * w; d = d + eg; d = d - ew; j = (s32)pos; r = pos - (float)j; w = w + d; }
    grains++; samples += n;
    M(g) = U(pos); M(g + 8) = U(w); M(g + 12) = U(d); } }
    if ((s32)M(p + 8) <= 0 && !M(p + 4)) h |= 1; } return h; }"""
C_ENV = """static void vy_env(u32 mix, u32 o, u32 a, u32 da) { float x = F(a), d = F(da); for (int i = 0; i < 16; i++) { M(o + 4 * i) = U(F(M(mix + 4 + 4 * i)) * x); x = x + d; } }"""
C_ZERO = "static void vy_zero(u32 a, u32 n) { for (u32 i = 0; i < n; i++) M(a + 4 * i) = 0; }"
C_SAME = "static u32 vy_same(u32 a, u32 k, u32 n) { u32 d = M(k + 84) ^ n; M(k + 84) = n; for (int i = 0; i < 21; i++) { d |= M(a + 4 * i) ^ M(k + 4 * i); M(k + 4 * i) = M(a + 4 * i); } return d; }"
C_FIR = """static void vy_fir(u32 b, u32 o, u32 h) { for (int i = 0; i < 7; i++) M(b + 4 * i) = M(h + 4 * i); const float c0 = %sf, c1 = %sf, c2 = %sf, c3 = %sf; for (int i = 0; i < 16; i++) { float x[8]; for (int k = 0; k < 8; k++) x[k] = F(M(b + 4 * (i + k)));
  float p = x[0] * c3; p = p + x[2] * c1; p = p + x[4] * c0; p = p + x[6] * c2; float q = x[1] * c2; q = q + x[3] * c0; q = q + x[5] * c1; q = q + x[7] * c3;
  M(o + 8 * i) = U(x[3]); M(o + 8 * i + 4) = U(p + q); }
  for (int i = 0; i < 7; i++) M(h + 4 * i) = M(b + 64 + 4 * i); }""" % tuple(float.hex(float(__import__("numpy").float32(x))) for x in VC.FIR)
# name -> (argument types, result, (where the arguments go, what is spoiled), C)
ASM = {
    "vy_div": (["f", "f"], "f", ([("r", 0), ("r", 1)], R(0, 1, 4, 5, 6, 7, 8, 9, 10, 11, 14)), C_DIV),
    "vy_mix": (["i", "i"], "i", ([("i", 5), ("r", 14)], ALL), "static u32 grains, samples; static float lo = 1e9f;\n" + C_MIX),
    "vy_env": (["i", "i", "f", "f"], None, ([("i", 2), ("i", 3), ("r", 8), ("r", 9)], R(2, 3, 8, 9) | I(2, 3)), C_ENV),
    "vy_zero": (["i", "i"], None, ([("i", 3), ("r", 8)], R(8, 9) | I(3)), C_ZERO),
    "vy_same": (["i", "i", "i"], "i", ([("i", 2), ("i", 3), ("r", 8)], R(0, 1, 2, 3, 8, 9) | I(2, 3)), C_SAME),
    "vy_fir": (["i", "i", "i"], None, ([("i", 5), ("i", 3), ("i", 0)], ALL), C_FIR),
}


def div() -> list[str]:
    """vx_fdiv.asm's vx_fd, with one test first: nothing or less than nothing over anything counts as nothing"""
    t = (HERE.parents[0] / "asm" / "vx_fdiv.asm").read_text(encoding="utf-8")
    body = t[t.index("\nvx_fd:") + 1:]
    L = [x.split("//")[0].strip() for x in body.splitlines()]
    L = [x.replace("vx_fd_", "vy_div_") for x in L[1:] if x and not x.startswith(".")]
    return [".GLOBAL vy_div.;", "vy_div.:", "R0 = PASS R0;", "IF LE JUMP vy_div_none;"] + L + ["vy_div_none:", "R0 = 0;", "RTS;"]


def mix(keep: int) -> list[str]:
    """I5 -> the first place of a voice's list, R14 -> the mix (one word before its first sample); all the places of the list, four grains each. R0: 16 when any of them sounded, +1 when one has rung out
    and nobody sings there any more. keep: two words of memory for these two. Ten instructions a sample: three samples are under way at once, so a grain's first two are begun before the loop.
    In turn k the loop puts sample k-1 into the mix, fades sample k, reads between two samples for k+1 and looks up where k+2 lies."""
    L = [".GLOBAL vy_mix.;", "vy_mix.:", "R2 = 0;", f"DM({keep:#x}) = R2;", f"DM({keep + 4:#x}) = R2;", "I0 = R14;", "vy_mix_p:", "R8 = DM(2, I5);", "R3 = 16;", "R8 = PASS R8;", "IF LE JUMP vy_mix_e;", "R8 = R8 - R3;", "DM(2, I5) = R8;", f"DM({keep:#x}) = R3;"]
    for k in range(4):
        n = f"vy_mix_n{k}"
        g = lambda i: f"DM({8 * k + i + 4}, I5)"              # noqa: E731,B023
        L += [f"R8 = {g(1)};", "R8 = PASS R8;", f"IF LE JUMP {n};", "R9 = LSHIFT R8 BY -16;          // where it begins in this frame", "R2 = 0xFFFF;", "R8 = R8 AND R2;", "R2 = 16;", "R2 = R2 - R9;",
              "R15 = MIN(R2, R8);", "R8 = R8 - R15;", f"{g(1)} = R8;", "R15 = PASS R15;", f"IF LE JUMP {n};",
              f"F8 = {g(0)};", f"R7 = {g(4)};", f"F12 = {g(6)};", "I4 = R7;                       // the recording", "R2 = TRUNC F8;", "R3 = 4;", "R3 = R7 + R3;", "I1 = R3;                       // and its next sample",
              "M4 = R2;", "F13 = FLOAT R2;", "R9 = LSHIFT R9 BY 2;", "R3 = I0;", "F4 = F8 - F13;                  // how far between, sample 0", "R3 = R3 + R9;", "F8 = F8 + F12;", "I2 = R3;                       // the mix, read ahead", "F11 = DM(M4, I4);",
              "F13 = DM(M4, I1);", "I3 = R3;                       // the mix, written", "F3 = F11 - F13;", "R2 = TRUNC F8;", f"F6 = {g(2)};", "M4 = R2;", "F13 = FLOAT R2;", f"F9 = {g(3)};", "R0 = R8;", "F2 = F3 * F4, F4 = F8 - F13;",
              f"F1 = {g(5)};", f"F14 = {g(7)};", "F3 = F11 - F2;", "F10 = DM(I2, M6);", "F11 = DM(M4, I4);",
              f"LCNTR = R15, DO vy_mix_l{k} UNTIL LCE;",
              "F15 = F3 * F6, F8 = F8 + F12, F13 = DM(M4, I1); // k times the fade; position on; the next sample for k+1",
              "F3 = F11 - F13, DM(I3, M6) = F10;               // k-1 is in the mix",
              "R2 = TRUNC F8, F10 = DM(I2, M6);                // where k+2 lies; the mix so far",
              "F5 = F1 * F6, F9 = F9 + F14;                    // the fade's bend; its slope",
              "F13 = FLOAT R2, M4 = R2;",
              "F9 = F9 - F5, R7 = R0;                          // R7: the position after this turn's sample",
              "F2 = F3 * F4, F4 = F8 - F13;                    // between the two samples of k+1; how far between for k+2",
              "F6 = F6 + F9, R0 = R8;                          // the fade on",
              "F3 = F11 - F2;                                  // the sound of k+1",
              f"vy_mix_l{k}:",
              "F10 = F10 + F15, F11 = DM(M4, I4);              // k into the mix; the sample of k+2",
              "DM(0, I3) = F10;", f"{g(0)} = R7;", f"{g(2)} = R6;", f"{g(3)} = R9;", n + ":"]
    return L + ["vy_mix_e:", "R2 = DM(3, I5);", "R8 = DM(2, I5);", "R3 = DM(1, I5);", "I5 = R2;                       // the next one", "R8 = PASS R8;", "IF GT JUMP vy_mix_x;", "R3 = PASS R3;", "IF NE JUMP vy_mix_x;",
                "R3 = 1;", f"DM({keep + 4:#x}) = R3;", "vy_mix_x:", "R2 = PASS R2;", "IF NE JUMP vy_mix_p;", f"R0 = DM({keep:#x});", f"R1 = DM({keep + 4:#x});", "R0 = R0 OR R1;", "RTS;"]


def env() -> list[str]:
    return [".GLOBAL vy_env.;", "vy_env.:", "R2 = DM(I2, M6);                // one word before the first sample", "LCNTR = 16, DO vy_env_l UNTIL LCE;", "F2 = DM(I2, M6);", "F3 = F2 * F8;", "F8 = F8 + F9;", "NOP;", "vy_env_l:", "DM(I3, M6) = F3;", "RTS;"]


def zero() -> list[str]:
    return [".GLOBAL vy_zero.;", "vy_zero.:", "R9 = 0;", "LCNTR = R8, DO vy_zero_l UNTIL LCE;", "vy_zero_l:", "DM(I3, M6) = R9;", "RTS;"]


def same() -> list[str]:
    """I2 -> 21 words of the frame, I3 -> what they were last time, R8 one word more; R0: not zero when any moved. Keeps the new ones"""
    return [".GLOBAL vy_same.;", "vy_same.:", "R1 = DM(21, I3);", "R0 = R1 XOR R8;", "DM(21, I3) = R8;", "LCNTR = 21, DO vy_same_l UNTIL LCE;",
            "R2 = DM(I2, M6);", "R3 = DM(0, I3);", "R9 = R2 XOR R3;", "R0 = R0 OR R9;", "vy_same_l:", "DM(I3, M6) = R2;", "RTS;"]


def fir() -> list[str]:
    """24 -> 48 kHz (vs_gen.py): I5 -> seven samples from last time and sixteen new ones, I3 -> the 32 outputs"""
    return [".GLOBAL vy_fir.;", "vy_fir.:"] + [x for k in range(7) for x in (f"R2 = DM({k}, I0);", f"DM({k}, I5) = R2;")] + ["R2 = I5;", "R3 = 12;", "R3 = R2 + R3;", "I4 = R3;                       // I4 -> the sample itself",
            f"R4 = {K['F0']};", f"R5 = {K['F1']};", f"R6 = {K['F2']};", f"R7 = {K['F3']};", "R10 = 0;", "R11 = 0;", "M4 = -6;", "F1 = DM(I5, M6);", "LCNTR = 16, DO vy_fir_l UNTIL LCE;",
            "F12 = F1 * F7, F1 = DM(I5, M6);", "F13 = F1 * F6, F1 = DM(I5, M6);", "F12 = F1 * F5, F8 = F10 + F12, F1 = DM(I5, M6);", "F13 = F1 * F4, F9 = F11 + F13, F1 = DM(I5, M6);",
            "F12 = F1 * F4, F8 = F8 + F12, F1 = DM(I5, M6);", "F13 = F1 * F5, F9 = F9 + F13, F1 = DM(I5, M6);", "F12 = F1 * F6, F8 = F8 + F12, F1 = DM(I5, M4);", "F13 = F1 * F7, F9 = F9 + F13, F1 = DM(I5, M6);",
            "F8 = F8 + F12, F2 = DM(I4, M6);", "F9 = F9 + F13;", "DM(I3, M6) = F2;", "F8 = F8 + F9;", "vy_fir_l:", "DM(I3, M6) = F8;", "R2 = I4;                       // the last 7 for next time: I4 stands 4 before the end", "R3 = -12;", "R2 = R2 + R3;", "I4 = R2;"] + [x for k in range(7) for x in (f"R2 = DM({k}, I4);", f"DM({k}, I0) = R2;")] + ["RTS;"]
