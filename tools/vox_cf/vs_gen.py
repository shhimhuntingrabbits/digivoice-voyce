"""Writes engine/asm/vs_frame.asm: the load test's singers ("singtest"), one voice, one frame. Version 2 (2026-12-20); version 1 in singtest_v1_261220/.

    python -B tools\\vox_cf\\vs_gen.py            # writes engine/asm/vs_frame.asm (a copy of an older one is kept beside it)

A voice is 1 to 16 singers. A singer is a pulse at the note's pitch; each pulse starts a "grain": two periods of a real recording, faded in and
out (pitch-synchronous overlap-add, Moulines & Charpentier 1990), read at the speed the head size asks for. vs_ref.py is the same arithmetic in
Python, step for step in float32; vs_check.py compares them bit for bit. Our own code (Digivoice, AGPL-3.0-or-later).

Version 2, for speed (docs/singer_load_review_261220.md): the singers run at 24 kHz, as their recordings do, and one short filter a voice makes 48 kHz; a singer's own numbers
are worked out only in a block where it starts a pulse; the sample loop is 13 instructions, ordered so that none waits for the one before (ADI SHARC+ Core Programming
Reference Rev 1.5, tables 4-36 and 4-38); half a grain is 1.5 periods at most. For clean sound: a grain keeps its own fade, speed and loudness, a note that takes over lets
the old sound fade, singers taken off ring out, the singers knob is smoothed, notes are held within 24..88.

Called as VOX's kernel 17 is (vx_loop, R4 = P): P+0 -> the frame copy, +1 the voice, +5 -> the voices' states (L1), +7 -> the mix buffer (17 + 23 words),
+14 -> the tables (vs_data.py), +18 -> the 32 outputs. P+32.. scratch. Knobs: SRC (slot 37) = singers 1..16, SIZE (slot 49) = head size, SYL (slot 27, high byte, read at
note start) = AH; 2 = OOH; 3 = the measuring tone: every singer reads the same 4 periods of one recording, so the chip's data cache can hold them (the difference to AH is
what waiting for memory costs); 4 and 5 = the Bass voice's singer, OH and OOH (recordings 20, 21; every singer the same one). Note word with its fraction, so bend and slides work."""
from __future__ import annotations
import datetime, pathlib, shutil
import vs_const as C
from vs_const import K, NG, BLK, HIST
HERE = pathlib.Path(__file__).resolve().parent
ASM = HERE.parents[1] / "engine" / "asm" / "vs_frame.asm"
GW = 8                                                    # words a grain: pos left w d at e step eg
V = dict(active=0, rel=1, env=2, res=3, ns=4, m=5, hold=6, pn=7, hist=8)
VH = 8 + HIST
S = dict(t=0, J=1, D=2, det=3, deti=4, sz=5, szi=6, g=7, P=8, Pi=9, x=10, m=11, ml=12, slot=13, G=14)
SW = 14 + NG * GW                                         # words a singer
VW = VH + 16 * SW                                         # words a voice
MIXW = 1 + BLK + HIST + BLK                               # the mix buffer: the word before, 16 samples, then the filter's 7 + 16
P = dict(frame=0, v=1, states=5, mix=7, tab=14, out=18, T=32, Ti=33, VG=34, sz=35, szi=36, n=37, cnt=38, bit=39, step=40, h2=41, e=42, adv=43, hs=44,
         Ts=45, eg=46, x=47, gc=48, vs=49, rec=50, left=51, three=52, o=53, h=54, hi=55)
slot = lambda s: 218 + 2 * (s - 25)                       # noqa: E731  frame byte of slot s, voice 0 (146 bytes a voice)


def rd_slot(s):
    return [f"R10 = DM({P['v']}, I1);", "R9 = 146;", "R10 = R10 * R9 (SSI);", f"R9 = {slot(s)};", "R10 = R10 + R9;", "CALL vs_rd16;"]


def rd_word(base):
    return [f"R10 = DM({P['v']}, I1);", "R10 = LSHIFT R10 BY 1;", f"R9 = {base};", "R10 = R10 + R9;", "CALL vs_rd16;"]


def source() -> str:
    L = []
    a = L.extend
    lab = lambda x: L.append(x + ":")                     # noqa: E731
    s = lambda k, i="I0": f"DM({S[k]}, {i})"              # noqa: E731
    p = lambda k: f"DM({P[k]}, I1)"                       # noqa: E731
    v = lambda k: f"DM({V[k]}, I0)"                       # noqa: E731
    a(["I1 = R4;", f"R8 = {p('v')};", f"R9 = {4 * VW};", "R9 = R8 * R9 (SSI);", f"R10 = {p('states')};", "R9 = R9 + R10;",
       "I0 = R9;                          // I0 -> the voice's state", f"{p('vs')} = R9;", "R9 = 1;", "R9 = LSHIFT R9 BY R8;", f"{p('bit')} = R9;"])
    a(rd_word(148) + ["R9 = 5;", "COMP(R10, R9);", "IF EQ JUMP vs_ours;", "R8 = 0;", f"{v('active')} = R8;", "JUMP vs_quiet;"])
    lab("vs_ours")
    a(["R10 = 36;                         // note off", "CALL vs_rd16;", f"R9 = {p('bit')};", "R10 = R10 AND R9;", "IF EQ JUMP vs_nooff;", "R8 = 1;", f"{v('rel')} = R8;"])
    lab("vs_nooff")
    a(["R10 = 34;                         // note on", "CALL vs_rd16;", f"R9 = {p('bit')};", "R10 = R10 AND R9;", "IF EQ JUMP vs_noon;", "CALL vs_start;"])
    lab("vs_noon")
    a([f"R8 = {v('active')};", "R8 = PASS R8;", "IF EQ JUMP vs_quiet;"])
    # -- the block's own values: period, loudness, head size, how many singers
    a(rd_word(2) + [f"R9 = {C.HI};", "R10 = MIN(R10, R9);", f"R9 = {C.LO};", "R10 = MAX(R10, R9);", "F8 = FLOAT R10;", f"R9 = {K['N12']};", "F8 = F8 * F9;", f"R9 = {K['N69']};",
       "F8 = F8 + F9;                     // octaves from A4", f"R9 = {K['LT']};", "F8 = F9 - F8;                     // log2 of the period in samples", f"{p('x')} = R8;", "CALL vs_pow2;",
       f"{p('T')} = R0;", f"F8 = {p('x')};", f"R9 = {K['MONE']};", "F8 = F8 * F9;", "CALL vs_pow2;", f"{p('Ti')} = R0;",
       f"F8 = {p('x')};", f"R9 = {K['HALF']};", "F8 = F8 * F9;", "CALL vs_pow2;", f"{p('VG')} = R0;"])
    a(rd_slot(49) + ["F8 = FLOAT R10;", f"R9 = {K['SZ']};", "F8 = F8 * F9;", f"R9 = {K['SZ0']};", "F8 = F8 - F9;", f"{p('x')} = R8;", "CALL vs_pow2;", f"{p('sz')} = R0;",
       f"F8 = {p('x')};", f"R9 = {K['MONE']};", "F8 = F8 * F9;", "CALL vs_pow2;", f"{p('szi')} = R0;"])
    a(rd_slot(37) + ["R10 = LSHIFT R10 BY -11;", "R9 = 1;", "R10 = R10 + R9;", "R9 = 16;", "R10 = MIN(R10, R9);", f"{p('n')} = R10;",
       f"R9 = {p('tab')};", "R11 = LSHIFT R10 BY 2;", "R9 = R9 + R11;", "I4 = R9;", f"R8 = {v('m')};", "R11 = R8 - R10;                   // singers running - singers asked for", f"F4 = {v('ns')};",
       "F2 = DM(192, I4);                 // 1 / sqrt(singers)", "R8 = PASS R8;", "IF EQ JUMP vs_fresh;", f"R9 = {K['NSM']};", "F2 = F2 - F4;", "F2 = F2 * F9;", "F2 = F2 + F4;"])
    lab("vs_fresh")
    a([f"{v('ns')} = R2;", f"F1 = {p('VG')};", "F1 = F1 * F2;", f"{p('VG')} = R1;", f"R9 = {v('pn')};", f"{v('pn')} = R10;", "COMP(R9, R10);", "IF EQ JUMP vs_steady;", f"R9 = {C.HOLD};                           // the knob moved: those taken off get the whole time to ring out", f"{v('hold')} = R9;"])
    lab("vs_steady")
    a(["R11 = PASS R11;", "IF GT JUMP vs_fewer;", f"{v('m')} = R10;", "JUMP vs_count;"])
    lab("vs_fewer")                                       # taken off: no new pulses, but what sounds rings out
    a([f"R9 = {v('hold')};", "R9 = R9 - 1;", f"{v('hold')} = R9;", "IF GT JUMP vs_count;", f"{v('m')} = R10;"])
    lab("vs_count")
    a([f"R8 = {v('m')};", f"{p('cnt')} = R8;", f"R9 = {p('mix')};", "I5 = R9;", "R8 = 0;", f"R11 = {1 + BLK};", "LCNTR = R11, DO vs_mz UNTIL LCE;", "vs_mz: DM(I5, M6) = R8;"])
    a([f"R9 = {p('vs')};", f"R8 = {4 * VH};", "R9 = R9 + R8;", "I0 = R9;                          // I0 -> the first singer"])
    # ---- one singer
    lab("vs_singer")
    a([f"R8 = {p('n')};", "R8 = PASS R8;", "IF LE JUMP vs_nopulse;            // taken off the note", "R8 = R8 - 1;", f"{p('n')} = R8;", f"F8 = {s('t')};", f"R9 = {K['BLK']};", "COMP(F8, F9);", "IF GE JUMP vs_later;"])
    # -- a pulse starts in this block: the singer's own numbers
    a([f"F0 = {p('T')};", f"F4 = {s('det')};", f"F1 = {p('szi')};", "F8 = F0 * F4;                     // this singer's period", f"F5 = {s('szi')};", f"F2 = {p('sz')};", "F12 = F1 * F5;                    // reading speed, 1 = as recorded",
       f"{p('Ts')} = R8;", f"F6 = {s('sz')};", f"F3 = {s('P')};", "F9 = F2 * F6;", f"F15 = {s('Pi')};", f"R5 = {K['LIM']};", "F9 = F9 * F3;                     // half a grain, in output samples",
       "F5 = F5 * F8;", "F10 = F15 * F12;                  // and one over it", "F12 = F12 + F12;                  // the recordings are at 48 kHz", "COMP(F9, F5);", "IF LE JUMP vs_fits;",
       "F9 = PASS F5;                     // never more than 1.5 periods: four grains are enough", f"F0 = {p('Ti')};", f"F4 = {s('deti')};", "F10 = F0 * F4;", f"R4 = {K['LIMI']};", "F10 = F10 * F4;"])
    lab("vs_fits")
    a([f"R4 = {K['PI']};", f"{p('step')} = R12;", "F10 = F10 * F4;", f"R4 = {K['TW']};", "F10 = F10 * F10;                  // the fade's step, squared", f"F3 = {s('g')};", "F1 = F10 * F10;",
       f"F2 = {p('VG')};", "F1 = F1 * F4;", "F3 = F3 * F2;", "F10 = F10 - F1;", "F1 = F8 * F15;", f"{p('e')} = R10;", "F3 = F3 * F10;                    // the same, times the singer's loudness",
       f"{p('adv')} = R1;", "F2 = F9 * F12;", f"{p('eg')} = R3;", "F9 = F9 + F9;", f"{p('hs')} = R2;", f"{p('h2')} = R9;"])
    lab("vs_pulses")
    a([f"F8 = {s('t')};", f"R9 = {K['BLK']};", "COMP(F8, F9);", "IF GE JUMP vs_later;",
       "R10 = TRUNC F8;", "R9 = 1;", "R10 = R10 + R9;                   // the first sample after it", "F9 = FLOAT R10;", f"R2 = {s('slot')};", "R5 = I0;", "F9 = F9 - F8;                     // how far after",
       "R4 = LSHIFT R2 BY 5;              // 32 bytes a grain", "R4 = R4 + R5;", "I4 = R4;", "R4 = 1;", "R2 = R2 + R4;", f"R4 = {NG - 1};", "R2 = R2 AND R4;", f"{s('slot')} = R2;",
       f"R4 = {s('G', 'I4').replace(str(S['G']), str(S['G'] + 1), 1)};", "R4 = PASS R4;", "IF GT JUMP vs_taken;              // still sounding (the pitch jumped up): leave it",
       f"F1 = {s('J')};", f"R4 = {K['HALF']};", "F1 = F1 + F4;", f"R2 = {s('m')};", f"F5 = {p('step')};", "R1 = TRUNC F1;                    // the stored pulse nearest to J", "F3 = F5 * F9;",
       "R1 = LSHIFT R1 BY 2;", "R1 = R1 + R2;", "I3 = R1;", f"F2 = {p('h2')};", f"F6 = {p('eg')};", "F2 = F2 - F9;", "F7 = F6 * F4;", "R2 = TRUNC F2;                    // samples left", "F7 = F7 * F9;",
       f"F1 = DM(0, I3);", f"DM({S['G'] + 1}, I4) = R2;", f"F2 = {p('hs')};", "F7 = F7 * F9;                     // the fade so far", "F1 = F1 - F2;", "F9 = F9 - F4;", "F1 = F1 + F3;                     // where the grain starts in the recording",
       f"DM({S['G'] + 2}, I4) = R7;", "F9 = F6 * F9;                     // the fade's slope", f"DM({S['G']}, I4) = R1;", f"DM({S['G'] + 4}, I4) = R10;", f"DM({S['G'] + 3}, I4) = R9;", f"F1 = {p('e')};", f"DM({S['G'] + 5}, I4) = R1;",
       f"DM({S['G'] + 6}, I4) = R5;", f"DM({S['G'] + 7}, I4) = R6;"])
    lab("vs_taken")                                       # walk on through the recording, there and back
    a([f"F1 = {p('adv')};", f"F2 = {s('D')};", f"F3 = {s('J')};", "F1 = F1 * F2;", f"F4 = {s('ml')};", "F3 = F3 + F1;", f"F2 = {p('Ts')};", "COMP(F3, F4);", "IF LE JUMP vs_notend;",
       "F5 = F4 + F4;", f"R1 = {K['MONE']};", "F3 = F5 - F3;", f"{s('D')} = R1;"])
    lab("vs_notend")
    a(["R4 = 0;", "COMP(F3, F4);", "IF GE JUMP vs_notstart;", "F3 = F4 - F3;", f"R1 = {K['ONE']};", f"{s('D')} = R1;"])
    lab("vs_notstart")
    a([f"{s('J')} = R3;", "F8 = F8 + F2;", f"{s('t')} = R8;", "JUMP vs_pulses;"])
    lab("vs_later")                                       # here F8 = t, F9 = the block
    a(["F8 = F8 - F9;", f"{s('t')} = R8;"])
    # ---- the grains that sound
    lab("vs_nopulse")
    a([f"R8 = {NG};", f"{p('gc')} = R8;", "R8 = I0;", "I5 = R8;"])
    lab("vs_grain")
    G = lambda k: f"DM({S['G'] + k}, I5)"                 # noqa: E731
    a([f"R8 = {G(1)};", "R8 = PASS R8;", "IF LE JUMP vs_nograin;", f"R9 = {G(4)};", f"R2 = {BLK};", "R2 = R2 - R9;", "R2 = MIN(R2, R8);", "R8 = R8 - R2;", f"{G(1)} = R8;",
       "R8 = 0;", f"{G(4)} = R8;", "R2 = PASS R2;", "IF LE JUMP vs_nograin;", f"{p('left')} = R2;", f"F8 = {G(0)};", f"R7 = {s('x')};", "R2 = TRUNC F8;", f"R3 = {p('mix')};", "F13 = FLOAT R2;", "R9 = LSHIFT R9 BY 2;",
       "R3 = R3 + R9;", "I2 = R3;                          // the mix, from one sample before: the loop adds each product one turn late", "I3 = R3;", "F4 = F8 - F13;", "R0 = LSHIFT R2 BY 2;", "R0 = R0 + R7;", "I4 = R0;",
       f"F1 = {G(5)};", f"F6 = {G(2)};", f"F9 = {G(3)};", f"F12 = {G(6)};", f"F14 = {G(7)};", "R15 = 0;", f"R2 = {p('left')};"])
    a(["LCNTR = R2, DO vs_loop UNTIL LCE;",
       "  F8 = F8 + F12, F11 = DM(I4, M6);                // reading position on; this sample",
       "  F5 = F1 * F6, F9 = F9 + F14, F13 = DM(I4, M6);  // the fade's bend; its slope; the next sample",
       "  R2 = TRUNC F8, F10 = DM(I2, M6);                // where the next turn reads; the mix so far",
       "  F3 = F11 - F13;",
       "  F13 = FLOAT R2;",
       "  R0 = LSHIFT R2 BY 2;",
       "  F2 = F3 * F4, F4 = F8 - F13;                    // between the two samples; how far between, next turn",
       "  R0 = R0 + R7;",
       "  I4 = R0;",
       "  F3 = F11 - F2;                                  // the sound",
       "  F9 = F9 - F5;",
       "  F15 = F3 * F6, F10 = F10 + F15;                 // times the fade; the last turn's into the mix",
       "vs_loop:",
       "  F6 = F6 + F9, DM(I3, M6) = F10;                 // the fade on"])
    a(["F10 = DM(0, I3);", f"{G(0)} = R8;", "F10 = F10 + F15;", f"{G(2)} = R6;", f"{G(3)} = R9;", "DM(0, I3) = F10;"])
    lab("vs_nograin")
    a(["R8 = I5;", f"R9 = {4 * GW};", "R8 = R8 + R9;", "I5 = R8;", f"R8 = {p('gc')};", "R8 = R8 - 1;", f"{p('gc')} = R8;", "IF GT JUMP vs_grain;",
       "R8 = I0;", f"R9 = {4 * SW};", "R8 = R8 + R9;", "I0 = R8;", f"R8 = {p('cnt')};", "R8 = R8 - 1;", f"{p('cnt')} = R8;", "IF GT JUMP vs_singer;"])
    # ---- the voice's loudness over the block
    a([f"R9 = {p('vs')};", "I0 = R9;", "R10 = 0;", f"F8 = {v('env')};", f"R11 = {v('rel')};", "R11 = PASS R11;", "IF NE JUMP vs_rel;", f"R9 = {K['ATT']};", "F9 = F8 + F9;", f"R10 = {K['ONE']};", "COMP(F9, F10);", "IF LE JUMP vs_envd;", "F9 = PASS F10;", "JUMP vs_envd;"])
    lab("vs_rel")
    a([f"R9 = {K['REL']};", "F9 = F8 * F9;", f"R11 = {K['RELS']};", "F9 = F9 - F11;", "COMP(F9, F10);", "IF GT JUMP vs_envd;", "F9 = PASS F10;", f"{v('active')} = R10;                  // silent from the next block on"])
    lab("vs_envd")
    a([f"{v('env')} = R9;", "F9 = F9 - F8;", f"R10 = {K['SB']};", "F9 = F9 * F10;", f"F13 = {v('res')};", "F2 = F13 * F13;", f"R3 = {K['TINY']};", "COMP(F2, F3);", "IF GT JUMP vs_resd;", "R13 = 0;"])
    lab("vs_resd")
    # I2 -> the 16 mix samples, I3 -> the filter's buffer: 7 from last time, then the new ones
    a([f"R2 = {p('mix')};", "R3 = 4;", "R2 = R2 + R3;", "I2 = R2;", f"R3 = {4 * BLK};", "R2 = R2 + R3;", "I3 = R2;", "I5 = R2;"])
    a([x for k in range(HIST) for x in (f"R2 = DM({V['hist'] + k}, I0);", "DM(I3, M6) = R2;")])
    a([f"R4 = {K['RES']};", f"LCNTR = {BLK}, DO vs_env UNTIL LCE;", "  F2 = DM(I2, M6);", "  F3 = F2 * F8;", "  F8 = F8 + F9;", "  F3 = F3 + F13;                   // what an interrupted sound left, fading", "  F13 = F13 * F4;", "vs_env:", "  DM(I3, M6) = F3;", f"{v('res')} = R13;"])
    # ---- 24 -> 48 kHz: every sample, and the point half way to the next from four on each side
    a(["R2 = I5;", "R3 = 12;", "R3 = R2 + R3;", "I4 = R3;                          // I4 -> the sample itself", f"R0 = {p('out')};", "I3 = R0;",
       f"R4 = {K['F0']};", f"R5 = {K['F1']};", f"R6 = {K['F2']};", f"R7 = {K['F3']};", "R10 = 0;", "R11 = 0;", "M4 = -6;", "F1 = DM(I5, M6);"])
    a([f"LCNTR = {BLK}, DO vs_fir UNTIL LCE;",
       "  F12 = F1 * F7, F1 = DM(I5, M6);",
       "  F13 = F1 * F6, F1 = DM(I5, M6);",
       "  F12 = F1 * F5, F8 = F10 + F12, F1 = DM(I5, M6);",
       "  F13 = F1 * F4, F9 = F11 + F13, F1 = DM(I5, M6);",
       "  F12 = F1 * F4, F8 = F8 + F12, F1 = DM(I5, M6);",
       "  F13 = F1 * F5, F9 = F9 + F13, F1 = DM(I5, M6);",
       "  F12 = F1 * F6, F8 = F8 + F12, F1 = DM(I5, M4);",
       "  F13 = F1 * F7, F9 = F9 + F13, F1 = DM(I5, M6);",
       "  F8 = F8 + F12, F2 = DM(I4, M6);",
       "  F9 = F9 + F13;",
       "  DM(I3, M6) = F2;",
       "  F8 = F8 + F9;",
       "vs_fir:",
       "  DM(I3, M6) = F8;"])
    a(["R2 = I4;                          // the last 7 for next time: I4 stands 4 before the end", "R3 = -12;", "R2 = R2 + R3;", "I4 = R2;"])
    a([x for k in range(HIST) for x in (f"R2 = DM({k}, I4);", f"DM({V['hist'] + k}, I0) = R2;")] + ["RTS;"])
    lab("vs_quiet")
    a([f"R9 = {p('out')};", "I5 = R9;", "R8 = 0;", "LCNTR = 32, DO vs_qz UNTIL LCE;", "vs_qz: DM(I5, M6) = R8;", "RTS;"])
    # ---- note start: all 16 singers are set up, so the singers knob can be turned while a note is held
    lab("vs_start")
    a([f"R8 = {v('active')};", "R9 = 0;", "R8 = PASS R8;", "IF NE JUMP vs_over;"] + [f"DM({V['hist'] + k}, I0) = R9;" for k in range(HIST)])
    lab("vs_over")                                        # over a sounding note: what it last gave fades away
    a([f"R8 = DM({V['hist'] + HIST - 1}, I0);", f"{v('res')} = R8;", "R8 = 1;", f"{v('active')} = R8;", "R8 = 0;", f"{v('rel')} = R8;", f"{v('env')} = R8;", f"{v('m')} = R8;"])
    a(rd_word(2) + ["R12 = LSHIFT R10 BY -8;           // the note", "R11 = 0;", "R9 = 54;", "COMP(R12, R9);", "IF LT JUMP vs_class;", "R11 = 16;", "R9 = 60;", "COMP(R12, R9);", "IF LT JUMP vs_class;", "R11 = 32;", "R9 = 67;", "COMP(R12, R9);", "IF LT JUMP vs_class;", "R11 = 48;"])
    lab("vs_class")
    a([f"R9 = {p('tab')};", "R11 = LSHIFT R11 BY 2;", "R11 = R11 + R9;", "R8 = 512;", "R11 = R11 + R8;", "I3 = R11;                         // I3 -> who sings at this height", "I2 = R9;                          // I2 -> the singers' own numbers"])
    a(rd_slot(27) + ["R10 = LSHIFT R10 BY -8;", "R8 = 0;", f"{p('three')} = R8;", "R9 = 3;", "R11 = 0;", "COMP(R10, R9);", "IF NE JUMP vs_nottone;", f"{p('three')} = R9;", "JUMP vs_vowel;"])
    lab("vs_nottone")
    a(["R9 = 4;", "COMP(R10, R9);", "IF LT JUMP vs_real;", "R9 = 5;", "COMP(R10, R9);", "IF GT JUMP vs_vowel;", f"{p('three')} = R10;", "R9 = 16;", "R11 = R10 + R9;                   // the Bass voice", "JUMP vs_vowel;"])
    lab("vs_real")
    a(["R9 = 2;", "COMP(R10, R9);", "IF NE JUMP vs_vowel;", "R11 = 10;"])
    lab("vs_vowel")
    a([f"{p('rec')} = R11;", f"R8 = {p('vs')};", f"R9 = {4 * VH};", "R8 = R8 + R9;", "I5 = R8;", "R8 = 16;", f"{p('cnt')} = R8;", "M4 = 8;"])
    lab("vs_one")
    q = lambda k: f"DM({S[k]}, I5)"                       # noqa: E731
    a(["R8 = DM(I3, M6);", f"R9 = {p('rec')};", "R8 = R8 + R9;", f"R11 = {p('three')};", "R11 = PASS R11;", "IF EQ JUMP vs_own;", "R8 = PASS R9;                     // the measuring tone and the Bass voice: all the same recording"])
    lab("vs_own")
    a(["R8 = LSHIFT R8 BY 5;", f"R9 = {p('tab')};", "R8 = R8 + R9;", "R9 = 836;", "R8 = R8 + R9;", "I4 = R8;                          // I4 -> the recording's head",
       "R0 = DM(0, I2);", f"{q('det')} = R0;", "R0 = DM(1, I2);", f"{q('deti')} = R0;", "R0 = DM(2, I2);", f"{q('sz')} = R0;", "R0 = DM(3, I2);", f"{q('szi')} = R0;", "R0 = DM(4, I2);", f"{q('t')} = R0;",
       "R0 = DM(0, I4);", f"{q('x')} = R0;", "R0 = DM(1, I4);", f"{q('m')} = R0;", "R0 = DM(2, I4);", f"{q('P')} = R0;", "R0 = DM(3, I4);", f"{q('Pi')} = R0;", "R0 = DM(4, I4);", f"{q('g')} = R0;", "F1 = DM(5, I4);",
       "R9 = 3;", "COMP(R11, R9);", "IF NE JUMP vs_walk;", f"R1 = {K['MLT']};"])
    lab("vs_walk")
    a([f"{q('ml')} = R1;", "F2 = DM(5, I2);", "F2 = F2 * F1;", f"{q('J')} = R2;", f"R0 = {K['ONE']};", f"{q('D')} = R0;", "R0 = 0;", f"{q('slot')} = R0;"])
    a([f"DM({S['G'] + GW * k + 1}, I5) = R0;" for k in range(NG)])
    a(["R0 = DM(I2, M4);                  // the next singer's numbers", "R8 = I5;", f"R9 = {4 * SW};", "R8 = R8 + R9;", "I5 = R8;", f"R8 = {p('cnt')};", "R8 = R8 - 1;", f"{p('cnt')} = R8;", "IF GT JUMP vs_one;", "RTS;"])
    # ---- 2 ** F8 -> R0. Clobbers R2, R4, R9, R10
    lab("vs_pow2")
    a([f"R9 = {K['S64']};", "F9 = F8 + F9;", f"R4 = {K['C4']};", "R10 = TRUNC F9;", "R2 = 64;", "F0 = FLOAT R10;", "R10 = R10 - R2;", "F9 = F9 - F0;", "R10 = LSHIFT R10 BY 23;", f"R2 = {K['C5']};", "F2 = F2 * F9;"])
    for k, c in enumerate(("C4", "C3", "C2", "C1", "C0")):
        a(([] if k == 0 else [f"R4 = {K[c]};"]) + ["F2 = F2 + F4;"] + (["F2 = F2 * F9;"] if c != "C0" else []))
    a(["R0 = R2 + R10;", "RTS;"])
    # ---- R10 = the frame's 16-bit word at byte R10. Clobbers R8, R9, I5
    lab("vs_rd16")
    a(["R9 = DM(0, I1);", "R9 = R9 + R10;", "R8 = 0xFFFFFFFC;", "R8 = R9 AND R8;", "I5 = R8;", "R8 = DM(0, I5);", "R10 = 2;", "R10 = R9 AND R10;", "IF EQ JUMP vs_rd16_lo;", "R8 = LSHIFT R8 BY -16;"])
    lab("vs_rd16_lo")
    a(["R10 = 0xFFFF;", "R10 = R8 AND R10;", "RTS;"])
    head = ["// vs_frame.asm -- Digivoice, the load test's singers (\"singtest\", version 3, 2026-12-20): one voice, one frame. NOT VOX and not a finished engine.",
            "// GENERATED by tools/vox_cf/vs_gen.py (edit there; what it does and its interface are described there).",
            "// Our own code (Digivoice, AGPL-3.0-or-later), assembled with selache's selas 2b26d3b through dnfw's fix-up wrapper.",
            "// Sound: VocalSet recordings (CC BY 4.0), tools/vox_cf/vs_data.py. Needs MODE1.RND32. Clobbers R0-R15, I0-I5, M4, LCNTR.",
            "// It has never run on a DSP. .NOCOMPRESS throughout.", ".SECTION/PM seg_pmco;", ".NOCOMPRESS;", ".GLOBAL vx_frame.;", "vx_frame.:"]
    return "\n".join(head + [x if x.endswith(":") else "      " + x for x in L]) + "\n.COMPRESS;\n"


if __name__ == "__main__":
    t = source()
    if ASM.exists() and ASM.read_text(encoding="utf-8") != t:
        shutil.copy2(ASM, ASM.with_name(f"vs_frame_before_{datetime.datetime.now():%y%m%d-%H%M%S}.txt"))
    ASM.write_text(t, encoding="utf-8")
    print(ASM, len(t.splitlines()), "lines;", VW, "words a voice,", 64 * VW, "bytes for 16 voices")
