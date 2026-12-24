"""VOX's measuring build (step 2 of docs/vox_next_step_plan_261216.md, 2026-12-17): cycle counters on the chip.

Imported by tools/vox_cf/vox_engine.py (variant "meas"), tools/vox_cf/vox_meas_check.py (the emulator gate) and
tools/vox_hw/vox_meas_read.py (the reader on the owner's PC). Pure Python: no dnfw or digikit import here.

**What it adds.** The "meas" variant is the "emu" variant (the core record copy, the third hardware run's build) plus
MARKS. Twenty-two existing calls and jumps of the VOX code (kernel 17's record copies, note start, knob decode and
window fetch; kernel 15's five calls; kernel 13's three; kernel 8's four; the 16-voice loop's entry, per-voice calls and
exit) are pointed at a 12-byte STUB each instead of their target:

    stub k:  CALL vx_ms_mark;  JUMP <the original target>

No instruction of VOX is added, removed or moved: a retargeted CALL or JUMP is the same 48-bit instruction with another
address, so the split plan, every offset and the L1 data layout stay as they are. The stubs and the counters' code
live in VOX's L2 range at 0x200E0000 (free: VOX's L2 code ends at 0x200DC622), their data at 0x200E6000 (zeros at boot,
part of the L2 boot block).

**The mark** (dnfw's loadmap method, angellinares/dn2_firmware_explore `csrc/waverider/sharc/loadmap.asm`,
AGPL-3.0-or-later; see CREDITS.md) reads EMUCLK, adds the cycles since the previous mark to the record of the segment
that was running, and makes stub k's segment the running one (k from its return address, PCSTK = stub k + 3).
Segment k runs from mark k to the next mark. Each record keeps, per window: cycles, passes, the longest single pass, and
the most cycles in any one block. It saves and restores every register it uses, and ASTAT and MODE1 with PUSH STS; it
runs in SISD with no ALU saturation. So VOX's own results do not change (checked bit for bit in the emulator).

**Note starts ("presses").** Stub 6 (before kernel 16) also fills a press record: press number, voice, note, velocity,
the frame's LANG, BANK, SYL and TYPE words, the block number and the idle stub's overrun count. The mark adds the
note start's cycles (segment 6) and the staging copy's (segment 7) to it; the publisher then follows it for WATCH
blocks: the VOX loop's cycles in its block, the most in the following blocks, the longest block-to-block interval and
the overrun count at the end. Eight records, a ring.

**The publisher** (segment 22, at the loop's exit, once a block): block count, the VOX loop's cycles (LOOP mark to
PUB mark), block-to-block interval (late blocks: over 1.25 frames). Every WINDOW blocks (4,096, 2.7 s) the window's
records are zeroed; every SNAP_WINDOWS-th window (8: every 32,768 blocks, 21.8 s) they are first copied to SNAP with
the press ring and the knob words of one voice (the lowest sounding one, else the last pressed). Every block, one
16-bit half of SNAP goes to **reply word 6** of both reply pages (byte +0x18; the ColdFire's copy at 0x800053BC),
the next half each block, tagged:

    the ColdFire reads TAG << 16 | HALF   (halves swapped as reply word 0)
    TAG = 0x8000 | (SEQ & 0x3F) << 9 | i  (i = 0 .. HALVES - 1: word i >> 1, the high half if i is odd)

Reply word 6 is the table load's answer (VOX's loader, tools/vox_cf/csrc/vx_load.c). The publisher writes it only
when the tables' header magic 'VXT1' has been in DDR for MAGIC_GATE blocks in a row (2 s: the loader reads its last
answer two or three frames after it) and a SNAP exists; until then word 6 is left alone. Reply words 1-4 (dnfw's
idle, block, overrun and longest-stretch counters, `dn2sharc_load.py`) are unchanged.

Our own code (AGPL-3.0-or-later). The mark, the stub and the SNAP-half publishing are adapted from dnfw's loadmap.
"""
from __future__ import annotations

import hashlib
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent

VERSION = 1
# -- placement (VOX's L2 range, owner 2026-12-16: 0x200D0000..0x200E8000; docs/vox_l2_free_check_261216.md) --------
L2_LOAD, L2_SW = 0x20000000, 0xB80000              # dnfw waverider/dsp.py: L2 byte 0x20000000 is PM sw 0xB80000
MS_L2 = 0x200E0000                                 # the counters' code
MS_SW = L2_SW + (MS_L2 - L2_LOAD) // 2              # 0xBF0000
MS_DATA = 0x200E6000                               # their data (DM byte addresses, zeros at boot)
MS_DATA_END = 0x200E8000
STUB_SW = 6                                        # short words a stub: two 48-bit instructions

FRAME_CYCLES = 666_667                             # 1 GHz / 1,500 frames a second (dnfw docs/sharc-load.md)
WINDOW = 4096                                      # blocks a window (2.7 s)
SNAP_WINDOWS = 8                                   # a SNAP every 8th window (32,768 blocks, 21.8 s)
MAGIC_GATE = 3000                                  # blocks with the tables' header present before word 6 is used
LATE_LIMIT = FRAME_CYCLES * 5 // 4                 # a block-to-block interval over this counts as late
WATCH = 32                                         # blocks a press record is followed
RING = 8                                           # press records
REC_WORDS, RING_WORDS = 6, 12

# -- the segments: (name, what it holds). k is the index; stub k is the k-th 12 bytes of the code ---------------------
SEGMENTS = [
    ("outside", "loop exit to the next block's loop entry: the stock engines, the rest of the frame, idle"),
    ("loop", "VOX loop entry: register saves, the tables check, set-up (to voice 0's first call)"),
    ("voice", "per voice: the loop's own step (machine word, buffer pointers) up to kernel 17"),
    ("frame", "kernel 17 entry: machine check; for a silent VOX row or non-VOX row everything to its exit"),
    ("copy_in", "the voice record DDR -> L1 slot (core copy: go and wait), A's pointers"),
    ("events", "kernel 17's note-on/off events, the note-start test (and pbend, fade, delay on frames with no start)"),
    ("start", "the note start: kernel 16 (and this build's press bookkeeping, a few dozen cycles)"),
    ("start_copy", "after a note start: the staging list -> the voice's DDR store (core copy), pbend, fade, delay"),
    ("knobs", "the 12 live knob words decoded, TYPE offsets, the window test"),
    ("window", "the segment window DDR -> L1 (core copy), Q and Y set-up, kernel 15 entry"),
    ("pre", "kernel 14 pre (block set-up, first part)"),
    ("control", "kernel 13 from its start to its first formant call"),
    ("formants", "kernel 12 (formant targets) and kernel 13's code up to the next coefficient call"),
    ("coefs", "kernel 10b (coefficients) and kernel 13's code up to the next mark"),
    ("guard", "kernel 11 (high-note guard, harmonic evening) and the rest of kernel 13"),
    ("setup", "kernel 14 set-up"),
    ("a_source", "kernel 5b: phase + glottal source"),
    ("a_mix", "kernel 6: tilt, breath, mix, nasal, fricative"),
    ("a_cascade", "kernel 2b: the formant cascade"),
    ("a_out", "kernel 7: high band, gain, envelope (and kernel 8's return)"),
    ("wback", "kernel 14 write-back, the fade end"),
    ("copy_out", "the voice record L1 slot -> DDR (core copy), kernel 17's exit, the loop's step"),
    ("publish", "this build's publisher (once a block)"),
    ("null", "one mark and one jump: the counters' own cost, subtracted by the reader"),
]
N = len(SEGMENTS)
K = {name: k for k, (name, _) in enumerate(SEGMENTS)}

# -- the retargeted sites: segment -> (part, CALL or JUMP, original target, which occurrence (1-based), how many) ---
SITES = {
    "loop": ("vx_count", "JUMP", "vx_loop.", 1, 1),
    "voice": ("vx_loop", "CALL", "vx_lp_machine", 1, 2),
    "frame": ("vx_loop", "CALL", "vx_frame.", 1, 1),
    "copy_in": ("vx_frame", "CALL", "vx_rec.", 1, 8),
    "events": ("vx_frame", "CALL", "vx_fr_rd16", 2, 14),
    "start": ("vx_frame", "CALL", "vx_start_l", 1, 1),
    "start_copy": ("vx_frame", "CALL", "vx_rec.", 3, 8),
    "knobs": ("vx_frame", "CALL", "vx_fr_rd16", 5, 14),
    "window": ("vx_frame", "CALL", "vx_rec.", 5, 8),
    "pre": ("vx_voice", "CALL", "vx_pre_l", 1, 1),
    "control": ("vx_voice", "CALL", "vx_ctl_l", 1, 1),
    "formants": ("vx_control", "CALL", "vx_form_l", 1, 1),
    "coefs": ("vx_control", "CALL", "vx_cf_allco_l", 1, 1),
    "guard": ("vx_control", "CALL", "vx_guard_l", 1, 1),
    "setup": ("vx_voice", "CALL", "vx_setup_l", 1, 1),
    "a_source": ("vx_audio", "CALL", "vx_phsrc_fast.", 1, 1),
    "a_mix": ("vx_audio", "CALL", "vx_mix.", 1, 1),
    "a_cascade": ("vx_audio", "CALL", "vx_cascade_fast.", 1, 1),
    "a_out": ("vx_audio", "CALL", "vx_out.", 1, 1),
    "wback": ("vx_voice", "CALL", "vx_wback_l", 1, 1),
    "copy_out": ("vx_frame", "CALL", "vx_rec.", 7, 8),
    "publish": ("vx_loop", "JUMP", "0x1c944c", 1, 1),
}
STUB_TARGET = {"outside": "0x1c944c", "start": "vx_ms_press", "publish": "vx_ms_pubgo", "null": "vx_ms_s00"}

# -- data (DM byte addresses) ---------------------------------------------------------------------------------------
SAVE_MARK, SAVE_PUB, SAVE_PRESS = MS_DATA + 0x000, MS_DATA + 0x040, MS_DATA + 0x0C0
STATE_AT = MS_DATA + 0x100
STATE_NAMES = ["last", "cur", "blocks", "pubi", "seq", "t_entry", "t_prev", "loop_sum", "loop_max", "int_max", "late",
               "presses", "press_ptr", "magic_n", "last_voice", "loopc", "intv", "count"]
ST = {n: STATE_AT + 4 * i for i, n in enumerate(STATE_NAMES)}
RECORDS = MS_DATA + 0x200                          # N x 6 words: cycles, passes, longest pass, this block's, most a block
RING_AT = MS_DATA + 0x500                          # RING x 12 words
SNAP_AT = MS_DATA + 0x800
# SNAP: header, then per segment (cycles, passes, longest pass, most a block), the ring, the knob words
HEAD = ["magic", "seq", "blocks", "window", "overruns", "presses", "loop_sum", "loop_max", "int_max", "late"]
SEG_FIELDS = ["cycles", "passes", "max_pass", "max_block"]
PRESS_FIELDS = ["press", "vnvw", "start", "start_copy", "loop", "loop_max", "int_max", "over0", "over1", "block",
                "lang_bank", "syl_type"]
KNOB_WORDS = 22                                    # voice|sounding|machine, note|velocity, 20 words of slots 25..64
SNAP_WORDS = len(HEAD) + 4 * N + RING * RING_WORDS + KNOB_WORDS
HALVES = 2 * SNAP_WORDS
MAGIC = 0x56580000 | VERSION << 8 | N              # 'VX' | version | N
WORD6 = 0x18                                       # reply word 6, byte offset
assert SNAP_AT + 4 * SNAP_WORDS <= MS_DATA_END and RING_AT + 4 * RING * RING_WORDS <= SNAP_AT
assert RECORDS + 4 * REC_WORDS * N <= RING_AT and HALVES < 512 and RING & (RING - 1) == 0

# slot words in the frame (tools/vox_asm/gen_vx_frame.py, gen_vx_start.py; engine/c/vox_voice.c)
NOTE_AT, VEL_AT, MACHINE_AT, SLOT_AT, SLOT_STRIDE = 2, 52, 148, 218, 146    # + 2v (note, velocity, machine); + 146v
SLOT_NAMES = ("LANG BANK SYL TYPE AIR ATK GLID TAIL VIB VRAT SCOP RAND SRC ROBO NASL QUAL PSPR FSPR TSPR VSPR DRFT "
              "SCAN LOOP PTCH SIZE VOWL CONS VELO RATE TENS TILT RES VDLY FRY GRWL OPEN WNDR STRK SLOP AGE").split()


def stub_sw(k: int) -> int:
    return MS_SW + STUB_SW * k


# -- retargeting --------------------------------------------------------------------------------------------------

def _site_re(op: str, target: str) -> re.Pattern:
    return re.compile(rf"^(\s*{op}\s+){re.escape(target)}(\s*;)(\s*//.*)?$", re.IGNORECASE)


def retarget(parts: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], list[dict]]:
    """Point every site's CALL/JUMP at its stub. -> (new parts, [{segment, part, line, old, new}]). Each part keeps its
    number of lines and instructions. Refuses if a site's line is not found the expected number of times."""
    orig = dict(parts)
    lines_of = {name: text.splitlines() for name, text in parts}
    done = []
    for seg, (part, op, target, nth, count) in SITES.items():        # every site found in the original text
        if part not in orig:
            raise ValueError(f"site {seg}: part {part} is not among the split's parts")
        rx = _site_re(op, target)
        hits = [i for i, ln in enumerate(orig[part].splitlines()) if rx.match(ln)]
        if len(hits) != count:
            raise ValueError(f"site {seg}: {op} {target} occurs {len(hits)} times in {part}, the table says {count}: "
                             "the source changed, check SITES")
        i = hits[nth - 1]
        m = rx.match(lines_of[part][i])
        if m is None:
            raise ValueError(f"site {seg}: line {i + 1} of {part} is taken twice")
        new = f"{m.group(1)}vx_ms_s{K[seg]:02d}{m.group(2)}  // MEAS: was {op} {target} (mark {K[seg]}, {seg})"
        done.append({"segment": seg, "k": K[seg], "part": part, "line": i + 1, "old": lines_of[part][i].strip(),
                     "new": new.strip()})
        lines_of[part][i] = new
    out = [(name, "\n".join(lines_of[name]) + ("\n" if text.endswith("\n") else "")) for name, text in parts]
    return out, done


# -- the counters' code ---------------------------------------------------------------------------------------------

def ms_source(P: int, head: int, i_over: int, frame_copy: int, reply: tuple[int, int], magic_at: int,
              magic: int) -> str:
    """The stubs, the mark, the press bookkeeping, the publisher. P: kernel 17's parameter block (word 1 = the voice);
    HEAD: the loop's 16 x 3 words (word 0 = done); I_OVER: the idle stub's overrun count; FRAME_COPY: the frame;
    REPLY: reply word 0 of the two pages; MAGIC_AT/MAGIC: the tables' header word and its value."""
    h = lambda v: f"{v:#x}"                                   # noqa: E731
    st = {k: h(v) for k, v in ST.items()}
    rec_bytes, ring_bytes = 4 * REC_WORDS, 4 * RING_WORDS
    L = ["// vx_meas.asm -- Digivoice VOX, measuring build (step 2, 2026-12-17): stubs, mark, press records, publisher.",
         "// GENERATED by tools/vox_cf/vox_meas.py (edit there). Our own code (AGPL-3.0-or-later); the mark, the stubs and",
         "// the tagged SNAP halves are adapted from dnfw's csrc/waverider/sharc/loadmap.asm (angellinares/",
         "// dn2_firmware_explore, AGPL-3.0-or-later). PLACEMENT IS FIXED: L2 byte 0x200e0000 (sw 0xbf0000); stub k at",
         "// sw 0xbf0000 + 6k. Data at 0x200e6000 (zeros at boot). Every routine keeps every register it uses, and ASTAT",
         "// and MODE1 (PUSH STS / POP STS). It has never run on a DSP. .NOCOMPRESS throughout.",
         ".SECTION/PM seg_pmco;", ".NOCOMPRESS;"]
    for k, (name, _) in enumerate(SEGMENTS):
        tgt = STUB_TARGET.get(name) or SITES[name][2]
        L += [f"vx_ms_s{k:02d}:", "      CALL vx_ms_mark;", f"      JUMP {tgt};  // stub {k}: {name}"]

    # ---- the mark ---------------------------------------------------------------------------------------------------
    sv = [SAVE_MARK + 4 * i for i in range(6)]
    L += ["", "// vx_ms_mark: CALLed from stub k only. Closes the running segment (adds the cycles since the last mark),",
          "// opens segment k. Keeps R8-R12, I1, ASTAT, MODE1.",
          "vx_ms_mark:", "      PUSH STS;",
          f"      DM({h(sv[0])}) = R8;", f"      DM({h(sv[1])}) = R9;", f"      DM({h(sv[2])}) = R10;",
          f"      DM({h(sv[3])}) = R11;", f"      DM({h(sv[4])}) = R12;", f"      DM({h(sv[5])}) = I1;",
          "      BIT CLR MODE1 0x202000;           // SISD (PEYEN off), no ALU saturation (ALUSAT off)",
          "      R8 = EMUCLK;                      // now",
          f"      R9 = DM({st['last']});", f"      DM({st['last']}) = R8;",
          "      R10 = R8 - R9;                    // d: the running segment's cycles (mod 2^32)",
          "      R9 = PCSTK;                       // stub k + 3",
          f"      R11 = {h(MS_SW + 3)};", "      R9 = R9 - R11;                    // 6k",
          "      R9 = LSHIFT R9 BY 2;              // 24k: segment k's record",
          f"      R12 = DM({st['cur']});            // the running segment's record", f"      DM({st['cur']}) = R9;",
          f"      R11 = {rec_bytes * K['loop']};", "      COMP(R9, R11);", "      IF NE JUMP vx_ms_mk_1;",
          f"      DM({st['t_entry']}) = R8;         // the VOX loop starts now",
          "vx_ms_mk_1:",
          f"      R11 = {h(RECORDS)};", "      R11 = R12 + R11;", "      I1 = R11;",
          "      R9 = DM(0, I1);", "      R9 = R9 + R10;", "      DM(0, I1) = R9;          // cycles",
          "      R9 = DM(1, I1);", "      R11 = 1;", "      R9 = R9 + R11;", "      DM(1, I1) = R9;          // passes",
          "      R9 = DM(2, I1);", "      COMPU(R9, R10);", "      IF LT R9 = PASS R10;", "      DM(2, I1) = R9;  // longest pass",
          "      R9 = DM(3, I1);", "      R9 = R9 + R10;", "      DM(3, I1) = R9;          // this block's",
          f"      R11 = {rec_bytes * K['start']};", "      COMP(R12, R11);", "      IF NE JUMP vx_ms_mk_2;",
          f"      I1 = DM({st['press_ptr']});", "      R9 = DM(2, I1);", "      R9 = R9 + R10;",
          "      DM(2, I1) = R9;                   // the press's note start",
          "      JUMP vx_ms_mk_3;",
          "vx_ms_mk_2:",
          f"      R11 = {rec_bytes * K['start_copy']};", "      COMP(R12, R11);", "      IF NE JUMP vx_ms_mk_3;",
          f"      I1 = DM({st['press_ptr']});", "      R9 = DM(3, I1);", "      R9 = R9 + R10;",
          "      DM(3, I1) = R9;                   // the press's staging copy",
          "vx_ms_mk_3:",
          f"      I1 = DM({h(sv[5])});", f"      R12 = DM({h(sv[4])});", f"      R11 = DM({h(sv[3])});",
          f"      R10 = DM({h(sv[2])});", f"      R9 = DM({h(sv[1])});", f"      R8 = DM({h(sv[0])});",
          "      POP STS;", "      RTS;"]

    # ---- rd16 -------------------------------------------------------------------------------------------------------
    L += ["", "// vx_ms_rd16: R10 = the frame's 16-bit word at byte offset R10 (kernel 17's vx_fr_rd16 with the frame's",
          "// address as a constant). Clobbers R8, R9, I4. No conditional shift (trap D19).",
          "vx_ms_rd16:", f"      R9 = {h(frame_copy)};", "      R9 = R9 + R10;", "      R8 = 0xFFFFFFFC;",
          "      R8 = R9 AND R8;", "      I4 = R8;", "      R8 = DM(0, I4);", "      R10 = 2;", "      R10 = R9 AND R10;",
          "      IF EQ JUMP vx_ms_rd16_lo;", "      R8 = LSHIFT R8 BY -16;", "vx_ms_rd16_lo:", "      R10 = 0xFFFF;",
          "      R10 = R8 AND R10;", "      RTS;"]

    # ---- the press ----------------------------------------------------------------------------------------------------
    pv = [SAVE_PRESS + 4 * i for i in range(10)]
    pregs = ["R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15", "I0", "I4"]
    L += ["", "// vx_ms_press: JUMPed to from stub 6 after its mark (segment 6 is running), then on to kernel 16.",
          "// A new press record: number, voice | note | velocity | WATCH, zeros, the overrun count, the block, the",
          "// frame's LANG BANK SYL TYPE words. Keeps every register it uses, ASTAT and MODE1.",
          "vx_ms_press:", "      PUSH STS;"] + [f"      DM({h(a)}) = {r};" for a, r in zip(pv, pregs)] + [
          "      BIT CLR MODE1 0x202000;",
          f"      R12 = DM({st['presses']});", "      R9 = 1;", "      R12 = R12 + R9;", f"      DM({st['presses']}) = R12;",
          f"      R9 = {RING - 1};", "      R9 = R12 AND R9;", f"      R14 = {ring_bytes};", "      R9 = R9 * R14 (SSI);",
          f"      R14 = {h(RING_AT)};", "      R9 = R9 + R14;", "      I0 = R9;", f"      DM({st['press_ptr']}) = R9;",
          "      DM(0, I0) = R12;                  // press number",
          f"      R13 = DM({h(P + 4)});            // P+1: the voice", f"      DM({st['last_voice']}) = R13;",
          "      R10 = LSHIFT R13 BY 1;", f"      R14 = {NOTE_AT};", "      R10 = R10 + R14;", "      CALL vx_ms_rd16;",
          "      R14 = 0xFF00;", "      R11 = R10 AND R14;                // note << 8", "      R11 = R11 OR R13;",
          "      R10 = LSHIFT R13 BY 1;", f"      R14 = {VEL_AT};", "      R10 = R10 + R14;", "      CALL vx_ms_rd16;",
          "      R14 = 0xFF00;", "      R10 = R10 AND R14;", "      R10 = LSHIFT R10 BY 8;            // velocity << 16",
          "      R11 = R11 OR R10;", f"      R14 = {h(WATCH << 24)};", "      R11 = R11 OR R14;",
          "      DM(1, I0) = R11;", "      R12 = 0;"] + [f"      DM({j}, I0) = R12;" for j in (2, 3, 4, 5, 6, 8)] + [
          f"      R12 = DM({h(i_over)});", "      DM(7, I0) = R12;                  // the idle stub's overruns",
          f"      R12 = DM({st['blocks']});", "      DM(9, I0) = R12;",
          f"      R14 = {SLOT_STRIDE};", "      R11 = R13 * R14 (SSI);", f"      R14 = {SLOT_AT};", "      R11 = R11 + R14;"]
    for j, word in ((10, 0), (11, 4)):
        L += ["      R10 = PASS R11;"] + ([f"      R14 = {word};", "      R10 = R10 + R14;"] if word else []) + [
              "      CALL vx_ms_rd16;", "      R12 = PASS R10;", "      R10 = PASS R11;", f"      R14 = {word + 2};",
              "      R10 = R10 + R14;", "      CALL vx_ms_rd16;", "      R10 = LSHIFT R10 BY 16;", "      R12 = R12 OR R10;",
              f"      DM({j}, I0) = R12;"]
    L += [f"      {r} = DM({h(a)});" for a, r in reversed(list(zip(pv, pregs)))] + [
          "      POP STS;", "      JUMP vx_start_l;"]

    # ---- the publisher ----------------------------------------------------------------------------------------------
    qv = [SAVE_PUB + 4 * i for i in range(11)]
    qregs = ["R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15", "I0", "I1", "I4"]
    snap_head = SNAP_AT
    snap_segs = SNAP_AT + 4 * len(HEAD)
    snap_ring = snap_segs + 16 * N
    snap_knobs = snap_ring + 4 * RING * RING_WORDS
    L += ["", "// vx_ms_pubgo: from stub 22's mark: the publisher, then stub 23 (null) and stub 0 (outside).",
          "vx_ms_pubgo:", "      CALL vx_ms_pub;", "      JUMP vx_ms_s23;",
          "", "// vx_ms_pub: once a block. Keeps every register it uses, ASTAT and MODE1.",
          "vx_ms_pub:", "      PUSH STS;"] + [f"      DM({h(a)}) = {r};" for a, r in zip(qv, qregs)] + [
          "      BIT CLR MODE1 0x202000;",
          f"      R8 = DM({st['blocks']});", "      R9 = 1;", "      R8 = R8 + R9;", f"      DM({st['blocks']}) = R8;",
          f"      R10 = DM({st['last']});           // this mark (publish) = the loop's end",
          f"      R11 = DM({st['t_entry']});", "      R10 = R10 - R11;                  // the VOX loop's cycles",
          f"      DM({st['loopc']}) = R10;",
          f"      R12 = DM({st['t_prev']});", f"      DM({st['t_prev']}) = R11;",
          "      R11 = R11 - R12;                  // block-to-block interval", f"      DM({st['intv']}) = R11;",
          f"      R9 = DM({st['loop_sum']});", "      R9 = R9 + R10;", f"      DM({st['loop_sum']}) = R9;",
          f"      R9 = DM({st['loop_max']});", "      COMPU(R9, R10);", "      IF LT R9 = PASS R10;",
          f"      DM({st['loop_max']}) = R9;",
          f"      R9 = DM({st['int_max']});", "      COMPU(R9, R11);", "      IF LT R9 = PASS R11;",
          f"      DM({st['int_max']}) = R9;",
          f"      R9 = {LATE_LIMIT};", "      COMPU(R11, R9);", "      IF LT JUMP vx_ms_p_ontime;",
          f"      R9 = DM({st['late']});", "      R12 = 1;", "      R9 = R9 + R12;", f"      DM({st['late']}) = R9;",
          "vx_ms_p_ontime:",
          "      // the most cycles a block, per segment; this block's back to 0",
          f"      I1 = {h(RECORDS)};", f"      R13 = {N};",
          "vx_ms_p_seg:",
          "      R9 = DM(3, I1);", "      R12 = DM(4, I1);", "      COMPU(R12, R9);", "      IF LT R12 = PASS R9;",
          "      DM(4, I1) = R12;", "      R12 = 0;", "      DM(3, I1) = R12;",
          "      R12 = I1;", f"      R14 = {rec_bytes};", "      R12 = R12 + R14;", "      I1 = R12;",
          "      R12 = 1;", "      R13 = R13 - R12;", "      IF NE JUMP vx_ms_p_seg;",
          "      // the press records still followed",
          f"      I1 = {h(RING_AT)};", f"      R13 = {RING};",
          "vx_ms_p_ring:",
          "      R9 = DM(1, I1);", "      R12 = LSHIFT R9 BY -24;           // blocks still to follow",
          "      R12 = PASS R12;", "      IF EQ JUMP vx_ms_p_rnext;",
          f"      R14 = {WATCH};", "      COMP(R12, R14);", "      IF NE JUMP vx_ms_p_rold;",
          "      DM(4, I1) = R10;                  // the press's own block: the VOX loop's cycles",
          "vx_ms_p_rold:",
          "      R14 = DM(5, I1);", "      COMPU(R14, R10);", "      IF LT R14 = PASS R10;", "      DM(5, I1) = R14;",
          "      R14 = DM(6, I1);", "      COMPU(R14, R11);", "      IF LT R14 = PASS R11;", "      DM(6, I1) = R14;",
          "      R14 = 0x01000000;", "      R9 = R9 - R14;", "      DM(1, I1) = R9;",
          "      R12 = LSHIFT R9 BY -24;", "      R12 = PASS R12;", "      IF NE JUMP vx_ms_p_rnext;",
          f"      R14 = DM({h(i_over)});", "      DM(8, I1) = R14;                  // the overrun count at the end",
          "vx_ms_p_rnext:",
          "      R12 = I1;", f"      R14 = {ring_bytes};", "      R12 = R12 + R14;", "      I1 = R12;",
          "      R12 = 1;", "      R13 = R13 - R12;", "      IF NE JUMP vx_ms_p_ring;",
          "      // the window",
          f"      R9 = {WINDOW - 1};", "      R9 = R8 AND R9;", "      IF NE JUMP vx_ms_p_send;",
          f"      R9 = {WINDOW * SNAP_WINDOWS - 1};", "      R9 = R8 AND R9;", "      IF NE JUMP vx_ms_p_zero;",
          "      // SNAP: the header",
          f"      R9 = DM({st['seq']});", "      R12 = 1;", "      R9 = R9 + R12;", f"      DM({st['seq']}) = R9;",
          f"      I0 = {h(snap_head)};", f"      R12 = {h(MAGIC)};", "      DM(0, I0) = R12;", "      DM(1, I0) = R9;",
          "      DM(2, I0) = R8;", f"      R12 = {WINDOW};", "      DM(3, I0) = R12;",
          f"      R12 = DM({h(i_over)});", "      DM(4, I0) = R12;",
          f"      R12 = DM({st['presses']});", "      DM(5, I0) = R12;"]
    for j, nm in ((6, "loop_sum"), (7, "loop_max"), (8, "int_max"), (9, "late")):
        L += [f"      R12 = DM({st[nm]});", f"      DM({j}, I0) = R12;"]
    L += ["      // the segments", f"      I0 = {h(snap_segs)};", f"      I1 = {h(RECORDS)};", f"      R13 = {N};",
          "vx_ms_p_scopy:",
          "      R12 = DM(0, I1);", "      DM(0, I0) = R12;", "      R12 = DM(1, I1);", "      DM(1, I0) = R12;",
          "      R12 = DM(2, I1);", "      DM(2, I0) = R12;", "      R12 = DM(4, I1);", "      DM(3, I0) = R12;",
          "      R12 = I1;", f"      R14 = {rec_bytes};", "      R12 = R12 + R14;", "      I1 = R12;",
          "      R12 = I0;", "      R14 = 16;", "      R12 = R12 + R14;", "      I0 = R12;",
          "      R12 = 1;", "      R13 = R13 - R12;", "      IF NE JUMP vx_ms_p_scopy;",
          "      // the press ring",
          f"      I0 = {h(snap_ring)};", f"      I1 = {h(RING_AT)};", f"      R13 = {RING * RING_WORDS};",
          "vx_ms_p_rcopy:",
          "      R12 = DM(0, I1);", "      DM(0, I0) = R12;",
          "      R12 = I1;", "      R14 = 4;", "      R12 = R12 + R14;", "      I1 = R12;",
          "      R12 = I0;", "      R14 = 4;", "      R12 = R12 + R14;", "      I0 = R12;",
          "      R12 = 1;", "      R13 = R13 - R12;", "      IF NE JUMP vx_ms_p_rcopy;",
          "      // the knob words: the lowest sounding voice, else the last pressed",
          f"      I1 = {h(head)};", "      R13 = 0;",
          "vx_ms_p_kfind:",
          "      R12 = DM(0, I1);", "      R12 = PASS R12;", "      IF EQ JUMP vx_ms_p_kfound;",
          "      R12 = I1;", "      R14 = 12;", "      R12 = R12 + R14;", "      I1 = R12;",
          "      R14 = 1;", "      R13 = R13 + R14;", "      R14 = 16;", "      COMP(R13, R14);", "      IF LT JUMP vx_ms_p_kfind;",
          f"      R13 = DM({st['last_voice']});", "      R15 = 0;", "      JUMP vx_ms_p_kgo;",
          "vx_ms_p_kfound:", "      R15 = 0x100;                     // sounding",
          "vx_ms_p_kgo:",
          f"      I0 = {h(snap_knobs)};",
          "      R10 = LSHIFT R13 BY 1;", f"      R14 = {MACHINE_AT};", "      R10 = R10 + R14;", "      CALL vx_ms_rd16;",
          "      R12 = LSHIFT R10 BY 16;", "      R12 = R12 OR R13;", "      R12 = R12 OR R15;", "      DM(0, I0) = R12;",
          "      R10 = LSHIFT R13 BY 1;", f"      R14 = {NOTE_AT};", "      R10 = R10 + R14;", "      CALL vx_ms_rd16;",
          "      R12 = PASS R10;",
          "      R10 = LSHIFT R13 BY 1;", f"      R14 = {VEL_AT};", "      R10 = R10 + R14;", "      CALL vx_ms_rd16;",
          "      R10 = LSHIFT R10 BY 16;", "      R12 = R12 OR R10;", "      DM(1, I0) = R12;",
          "      R12 = I0;", "      R14 = 8;", "      R12 = R12 + R14;", "      I0 = R12;",
          f"      R14 = {SLOT_STRIDE};", "      R11 = R13 * R14 (SSI);", f"      R14 = {SLOT_AT};", "      R11 = R11 + R14;",
          "      R13 = 20;",
          "vx_ms_p_kslot:",
          "      R10 = PASS R11;", "      CALL vx_ms_rd16;", "      R12 = PASS R10;",
          "      R10 = PASS R11;", "      R14 = 2;", "      R10 = R10 + R14;", "      CALL vx_ms_rd16;",
          "      R10 = LSHIFT R10 BY 16;", "      R12 = R12 OR R10;", "      DM(0, I0) = R12;",
          "      R12 = I0;", "      R14 = 4;", "      R12 = R12 + R14;", "      I0 = R12;",
          "      R14 = 4;", "      R11 = R11 + R14;",
          "      R12 = 1;", "      R13 = R13 - R12;", "      IF NE JUMP vx_ms_p_kslot;",
          "      R12 = 0;", f"      DM({st['pubi']}) = R12;      // the new SNAP from its first half",
          "vx_ms_p_zero:",
          "      // every window: the records and the loop's figures start again from zero",
          f"      I1 = {h(RECORDS)};", f"      R13 = {N};", "      R12 = 0;",
          "vx_ms_p_z:",
          "      DM(0, I1) = R12;", "      DM(1, I1) = R12;", "      DM(2, I1) = R12;", "      DM(4, I1) = R12;",
          "      R9 = I1;", f"      R14 = {rec_bytes};", "      R9 = R9 + R14;", "      I1 = R9;",
          "      R9 = 1;", "      R13 = R13 - R9;", "      IF NE JUMP vx_ms_p_z;"]
    L += [f"      DM({st[nm]}) = R12;" for nm in ("loop_sum", "loop_max", "int_max", "late")]
    L += ["vx_ms_p_send:",
          "      // reply word 6: only with the tables' header present MAGIC_GATE blocks in a row, and a SNAP",
          f"      R9 = DM({h(magic_at)});", f"      R12 = {h(magic)};", "      COMP(R9, R12);", "      IF EQ JUMP vx_ms_p_magic;",
          "      R9 = 0;", f"      DM({st['magic_n']}) = R9;", "      JUMP vx_ms_p_out;",
          "vx_ms_p_magic:",
          f"      R9 = DM({st['magic_n']});", f"      R12 = {MAGIC_GATE};", "      COMPU(R9, R12);",
          "      IF LT JUMP vx_ms_p_wait;",
          f"      R9 = DM({st['seq']});", "      R9 = PASS R9;", "      IF EQ JUMP vx_ms_p_out;",
          f"      R13 = DM({st['pubi']});",
          "      R12 = LSHIFT R13 BY -1;", "      R12 = LSHIFT R12 BY 2;", f"      R14 = {h(SNAP_AT)};", "      R12 = R12 + R14;",
          "      I0 = R12;", "      R12 = DM(0, I0);              // SNAP word i >> 1",
          "      R14 = 1;", "      R14 = R13 AND R14;", "      IF EQ JUMP vx_ms_p_lo;",
          "      R12 = LSHIFT R12 BY -16;          // i odd: the high half",
          "vx_ms_p_lo:",
          "      R14 = 0xFFFF;", "      R12 = R12 AND R14;                // HALF",
          "      R14 = 0x3F;", "      R9 = R9 AND R14;", "      R9 = LSHIFT R9 BY 9;", "      R9 = R9 OR R13;",
          "      R14 = 0x8000;", "      R9 = R9 OR R14;                   // TAG",
          "      R12 = LSHIFT R12 BY 16;", "      R12 = R12 OR R9;                  // the ColdFire reads TAG << 16 | HALF",
          "      R14 = 1;", "      R13 = R13 + R14;", f"      R14 = {HALVES};", "      COMP(R13, R14);",
          "      IF LT JUMP vx_ms_p_keep;", "      R13 = 0;",
          "vx_ms_p_keep:",
          f"      DM({st['pubi']}) = R13;",
          f"      DM({h(reply[0] + WORD6)}) = R12;", f"      DM({h(reply[1] + WORD6)}) = R12;",
          "      JUMP vx_ms_p_out;",
          "vx_ms_p_wait:",
          "      R12 = 1;", "      R9 = R9 + R12;", f"      DM({st['magic_n']}) = R9;",
          "vx_ms_p_out:"]
    L += [f"      {r} = DM({h(a)});" for a, r in reversed(list(zip(qv, qregs)))] + ["      POP STS;", "      RTS;", ""]
    return "\n".join(L)


def source_sha256() -> str:
    return hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()


# -- reading SNAP (the reader and the gate) -------------------------------------------------------------------------

def decode_half(word: int):
    """The ColdFire's big-endian read of reply word 6 -> (seq & 0x3F, i, half) or None if it is no SNAP half."""
    tag, half = word >> 16, word & 0xFFFF
    if not tag & 0x8000:
        return None
    i = tag & 0x1FF
    if i >= HALVES:
        return None
    return (tag >> 9) & 0x3F, i, half


def words_from_halves(halves: dict[int, int]) -> list[int]:
    return [halves[2 * j] | halves[2 * j + 1] << 16 for j in range(SNAP_WORDS)]


def snapshot(words: list[int]) -> dict:
    """SNAP's words -> a dict: head, segments, presses (newest last), knobs."""
    if len(words) != SNAP_WORDS:
        raise ValueError(f"SNAP has {SNAP_WORDS} words, got {len(words)}")
    head = dict(zip(HEAD, words[:len(HEAD)]))
    if head["magic"] != MAGIC:
        raise ValueError(f"SNAP magic {head['magic']:#010x}, want {MAGIC:#010x} (another build?)")
    at = len(HEAD)
    segs = []
    for k, (name, what) in enumerate(SEGMENTS):
        segs.append({"k": k, "name": name, "what": what, **dict(zip(SEG_FIELDS, words[at + 4 * k: at + 4 * k + 4]))})
    at += 4 * N
    presses = []
    for r in range(RING):
        w = dict(zip(PRESS_FIELDS, words[at + RING_WORDS * r: at + RING_WORDS * (r + 1)]))
        if not w["press"]:
            continue
        v = w.pop("vnvw")
        lb, st = w.pop("lang_bank"), w.pop("syl_type")
        w.update(voice=v & 0xFF, note=(v >> 8) & 0xFF, velocity=(v >> 16) & 0xFF, watch_left=v >> 24,
                 lang=lb & 0xFFFF, bank=lb >> 16, syl=st & 0xFFFF, type=st >> 16)
        presses.append(w)
    presses.sort(key=lambda p: p["press"])
    at += RING * RING_WORDS
    kw = words[at: at + KNOB_WORDS]
    slots = []
    for j in range(20):
        slots += [kw[2 + j] & 0xFFFF, kw[2 + j] >> 16]
    knobs = {"voice": kw[0] & 0xFF, "sounding": bool(kw[0] & 0x100), "machine": kw[0] >> 16,
             "note": kw[1] & 0xFFFF, "velocity": kw[1] >> 16, "slots": dict(zip(SLOT_NAMES, slots))}
    return {"head": head, "segments": segs, "presses": presses, "knobs": knobs}
