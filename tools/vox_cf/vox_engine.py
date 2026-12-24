"""VOX's DSP engine in section 7 (stage 5.5 part 2, 2026-12-16): the kernels placed in L1 and L2, the 16-voice loop,
the entry jump, machine type 5 in the DSP's lookup and dnfw's load-measuring stubs, on top of part 1's table path.

    python -B tools\\vox_cf\\vox_engine.py     # assemble, link, check; write a NEW tools/vox_cf/eng_<stamp>/

`section7_builder(folder, variant="chip")` (build_vox.py --engine) returns the callable vox_mod expects:
stock section 7 -> (new section 7, [(what, load address, length)] of stock bytes it rewrote, True).

**Placement (owner, 2026-12-16).**
- **L2 0x200D0000..0x200E8000** (code only): the note start (kernel 16 `vx_start`) and the control step (kernel 13
  `vx_control` with 11 `vx_guard`, 12 `vx_formants`, 10b `vx_ctlres_fast`, 9 `vx_dmath`), one object. L2 load address
  0x20000000 is PM short-word 0xB80000 (dnfw `waverider/dsp.py` L2_LOAD / L2_SW), so 0x200D0000 is sw 0xBE8000.
- **L1, Waverider's region 0x2DD600..0x2E8000 plus the 16 KB above it to the DM cache, 0x2EC000 (owner, 2026-12-16 late
  evening; vox_dsp.VX_REGION)**: part 1's plumbing (vx_load, the moved command table, 0x2DD600..
  0x2DDC00), then one code object (kernel 17 `vx_frame`, 15 `vx_voice`, 14 `vx_setup`, 8 `vx_audio` with 5b 6 2b 7, the
  16-voice loop, dnfw's block counter and idle timer, the record copy), then VOX's L1 data (one voice slot, the job
  block, kernel buffers, constant tables, HEAD, the loop's state), each buffer followed by a 32-byte guard gap.

**Calls between L1 and L2 are absolute.** dnfw's selas wrapper makes `CALL label` PC-relative (Type 8a, a 24-bit signed
offset in short words: +-8,388,608). L1 code sits near sw 0x16F000 and L2 code near sw 0xBE8000, ~11.0 M short words
apart: out of reach. So every L1 line `CALL <an L2 label>` is rewritten as `CALL 0x<its sw address>` (Type 8a absolute,
24-bit address, the form dnfw's own idle stub uses to jump back into L2 at 0xB88AAB), and each is decoded afterwards
to check its target. No L2 code calls L1 (checked).

**Two variants of the L1 object, the same but for its last part:** "chip" (`vx_rec_mdma.asm`, the MDMA copy, behind a
small wrapper that keeps R5, R12-R15 and I0-I3: vx_rec_mdma clobbers I1, which kernel 17 still reads between its
"go" and "wait" calls; the core copy that kernel 17 was checked with clobbers only R0-R3, I1, I4, I5, LCNTR, and its
wait ignores R4, so this never showed) and "emu" (`vx_rec.asm`, the core copy: digikit has no MDMA; every emulator
gate runs this one). Every other byte of section 7 is the same in both.

**A third variant, "meas" (2026-12-17, the measuring build, tools/vox_cf/vox_meas.py):** "emu" with 22 existing CALL
and JUMP sites pointed at the counters' stubs (`vox_meas.retarget`: same instruction count, every other L1/L2 word at
emu's offset, checked in `meas_diff_check`), plus the counters' own code at L2 0x200E0000 (sw 0xBF0000) and data at
0x200E6000..0x200E8000. Diagnostic only: `build_vox.py --engine --variant meas` names it `Digivoice_voxmeas_...`;
its own gate is `vox_meas_check.py`.

**Contracts from stages 4 and 5 (where each is met).** asm_memo, asm_gmemo, asm_smemo, asm_nmemo+0, S+11 and
S+48..203 = 0xFFFFFFFF: kernel 16 writes the whole record at every note start, every asm memo included, and a voice's
record is used only after a note start (HEAD starts done = 1, in this module's boot data). A's fixed pointers: kernel 17
writes them into the slot after every fetch and note start, from P+19..27 (this module presets those words; the loop
sets P+26, OUT, to each voice's track buffer). Kernel 11's X: 176 words. The 16 voices' stores: DDR `vox_tables.STORE`,
6,320 B each (900 record words + 20 segments of 34 words), outside the load area.

Adapted from dnfw's `src/dnfw/waverider/dsp.py` and its `csrc/waverider/sharc/machine5_live.asm`, `block_count.asm`,
`idle_load.asm` (angellinares/dn2_firmware_explore, commit 3e0a73f931, AGPL-3.0-or-later): the stock-site checks and
bytes (entry at sw 0x1C9448, lookup 0x25D748[5], idle loop's back edge at sw 0xB88ABB), the absolute-jump encoding,
the register save/restore around the loop and the two replaced instructions, the counter and idle timer (rewritten
with VOX's state addresses and label jumps), the free-space checks. See CREDITS.md.
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import json
import pathlib
import re
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
sys.dont_write_bytecode = True
sys.path.insert(0, str(DNFW / "src"))
sys.path.insert(0, str(HERE))

from dnfw.image import bootstream, sharc_object   # noqa: E402
from dnfw.waverider import dsp as WD              # noqa: E402  (constants and stock checks only)
import vox_dsp as VD                              # noqa: E402  (part 1: the table path)
import vox_meas as VM                             # noqa: E402  (2026-12-17: the "meas" variant's counters)
import vox_tables as VT                           # noqa: E402

ASM = PROJECT / "engine" / "asm"
KIND = "vox"                                      # build names: the whole VOX DSP half (not for the instrument yet)

L1_PARTS = ["vx_frame", "vx_voice", "vx_setup", "vx_audio", "vx_phsrc_fast", "vx_mix", "vx_cascade_fast", "vx_out"]
L2_PARTS = ["vx_start", "vx_control", "vx_guard", "vx_formants", "vx_ctlres_fast", "vx_dmath"]
# Re-split (owner's choice B, 2026-12-16): the parts above are no longer placed whole. Every kernel and the loop's three
# stubs are cut into units (tools/vox_cf/vox_split.py) and placed by a plan made from a profile of which code a voice
# block runs (vox_hot_profile.py): the hottest units in L1, the rest in L2. The plan is pinned here by name.
KERNEL_PARTS = L1_PARTS + L2_PARTS
SPLIT_PLAN = HERE / "split_261216-174327" / "plan.json"   # 2026-12-16 late evening: L1 grown by 16 KB (owner), budget
                                                          # 36,834 B, profile hotprof_261216-174306_carried
# (before: split_261216-160937, split_261216-092308 carried across the D19 fix, vox_plan_carry.py)
SPLIT_PINNED = {"vx_loop": "L2", "vx_count": "L2", "vx_idle": "L2"}   # placed whole, with L2's hot units
REC_SLOT = 1024                                   # bytes at the start of L2 for the variant's record copy (padded NOPs)

# -- placement ---------------------------------------------------------------------------------------------------
L2_RANGE = (0x200D0000, 0x200E8000)               # owner, 2026-12-16 (docs/vox_l2_free_check_261216.md)
L2_LOAD, L2_SW = WD.L2_LOAD, WD.L2_SW             # 0x20000000 is sw 0xB80000
L2_CODE_SW = L2_SW + (L2_RANGE[0] - L2_LOAD) // 2  # 0xBE8000
L1_REGION = VD.VX_REGION                          # (0x2DD600, 0x2EC000): Waverider's + 16 KB (owner, 2026-12-16)
L1_CODE_DM = VD.VX_PLUMB_END                      # 0x2DDC00: after part 1's plumbing
L1_CODE_SW = L1_CODE_DM // 2
BASES = {"L1": L1_CODE_SW, "REC": L2_CODE_SW, "L2": L2_CODE_SW + REC_SLOT // 2,   # each object's first short word
         "MS": VM.MS_SW}                          # the "meas" variant's counters (tools/vox_cf/vox_meas.py), 0x200E0000
VARIANTS = ("chip", "emu", "meas")                # meas (2026-12-17): emu + cycle counters, docs/vox_next_step_plan step 2
REL_REACH = 1 << 23                               # Type 8a PC-relative: 24-bit signed, short words
NOP_TAIL = 64                                     # bytes of zeros (NOPs) after each code object, as dnfw
GAP = 32                                          # guard gap after each L1 data buffer (checked untouched by the gates)

FRAME_COPY = 0x25C48C                             # the frame image the unpack copies (dnfw machine5_live.asm)
TRACK_BUFFERS = 0x254A60                          # &track_buffer[0], a pointer a track (dnfw machine5_live.asm)
STORE_STRIDE = 6320                               # 900 + 20 x 34 words
POLL_LIMIT = 20000                                # vx_rec_mdma's wait: polls before it counts a timeout
BUDGET = 4                                        # note starts a frame (VXC_START_PER_FRAME)
P_WORDS = 160
RESUME_SW = 0x1C944C                              # where the loop rejoins the per-track chain (dnfw)
IDLE_RETURN_SW = WD.IDLE_RETURN_SW                # 0xB88AAB
REPLY = (0x2C49D0, 0x2C59D0)                      # reply word 0 of the two reply pages (dnfw: words 1-4 at +4..+0x10)

# L1 data, in order, after the code: (name, bytes, what). Sizes from the harness (scripts/vox_asm_check.py FR, AU, VO)
DATA_ITEMS = [
    ("STATE", 0x100, "loop save area and state, the counter's and idle timer's words, the copy wrapper's save area"),
    ("HEAD", 16 * 12, "16 x (done, a note waiting, its note-off seen); done = 1 at boot"),
    ("P", P_WORDS * 4, "kernel 17's parameter block and scratch"),
    ("JOB", 84 * 4, "vx_rec's job block (word 4: the poll limit)"),
    ("SLOT", 900 * 4, "the L1 voice slot (WORK + NOTE, layout v6)"),
    ("Q", 8 * 4, "kernel 14's Q"),
    ("OUTC", 36 * 4, "control()'s 36 outputs"),
    ("WIN", 3 * 34 * 4, "the segment window, 3 segments"),
    ("X", 176 * 4, "kernel 11's X"),
    ("Y", 256 * 4, "kernel 13's Y"),
    ("SY", 300 * 4, "kernel 16's Y"),
    ("STAGE", 20 * 34 * 4, "kernel 16's staging list (L1: the DMA reads it)"),
    ("AUB", 0x10F0 - 0x180, "vx_audio's shared buffers at the harness's offsets (Z SRC CB XB FY OUT MST HS CREC KT GT DTB)"),
    ("TAB", 1025 * 4, "the cosine table (VX_COS_TAB)"),
    ("GRID", 243 * 4, "the female formant grid"),
    ("OUTZ", 32 * 4, "where a non-VOX row's 32 zeros go"),
]
AU_BASE = 0x180                                   # AUB holds the harness's AU offsets 0x180..0x10F0
STATE = {"save": 0x00, "v": 0x70, "head": 0x74, "store": 0x78, "tbuf": 0x7C, "budget": 0x80, "blocks": 0x84,
         "c_r8": 0x88, "c_r9": 0x8C, "mark": 0x90, "i_r8": 0x94, "i_r9": 0x98, "i_r10": 0x9C, "i_r11": 0xA0,
         "i_last": 0xA4, "i_idle": 0xA8, "i_pass": 0xAC, "i_over": 0xB0, "i_max": 0xB4, "i_win": 0xB8,
         "nomagic": 0xBC, "shim": 0xC0}
SAVE_REGS = [f"R{k}" for k in range(16)] + [f"I{k}" for k in range(6)] + [f"M{k}" for k in range(5)]
SHIM_REGS = ["R5", "R12", "R13", "R14", "R15", "I0", "I1", "I2", "I3"]


class VoxEngineError(ValueError):
    pass


def data_layout(code_end_dm: int) -> dict:
    """-> {name: DM byte address}, packed from the end of the code (64-byte aligned, a guard gap after each)."""
    at = (code_end_dm + NOP_TAIL + 63) & ~63
    out = {}
    for name, size, _ in DATA_ITEMS:
        out[name] = at
        at = (at + size + GAP + 63) & ~63
    out["END"] = at
    return out


def au(lay: dict, key: str) -> int:
    """A vx_audio buffer's address: the harness's AU offset inside AUB."""
    import vox_asm_check as H                     # noqa: PLC0415
    return lay["AUB"] + H.AU[key] - AU_BASE


def p_words(lay: dict) -> dict[int, int]:
    """P's fixed words (the loop writes +1, +2, +4, +6, +18, +26 every voice; +3 the note count, from 0)."""
    return {0: FRAME_COPY, 5: lay["SLOT"], 7: lay["Y"], 8: lay["Q"], 9: lay["OUTC"], 10: lay["X"], 11: lay["WIN"],
            12: lay["TAB"], 13: lay["GRID"], 14: VT.AREA + VT.TABLES_OFFSET, 15: lay["STAGE"], 16: lay["JOB"],
            17: lay["SY"], 19: au(lay, "GT"), 20: au(lay, "DTB"), 21: au(lay, "SRC"), 22: au(lay, "Z"),
            23: au(lay, "CB"), 24: au(lay, "XB"), 25: au(lay, "FY"), 26: lay["OUTZ"], 27: au(lay, "KT")}


# -- the generated L1 sources --------------------------------------------------------------------------------------

def loop_source(lay: dict) -> str:
    S = lambda k: f"{lay['STATE'] + STATE[k]:#x}"            # noqa: E731
    save = [f"      DM({lay['STATE'] + 4 * i:#x}) = {r};" for i, r in enumerate(SAVE_REGS)]
    rest = [f"      {r} = DM({lay['STATE'] + 4 * i:#x});" for i, r in enumerate(SAVE_REGS)]
    P = lay["P"]
    return "\n".join([
        "// vx_loop.asm -- Digivoice VOX, stage 5.5: the 16-voice loop (machine type 5), once a block.",
        "// GENERATED by tools/vox_cf/vox_engine.py (edit there). Our own code (AGPL-3.0-or-later), adapted from dnfw's",
        "// machine5_live.asm (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): entered from vx_count (the build's",
        "// entry JUMP at sw 0x1C9448), saves what it uses, runs kernel 17 for voices 0..15 on the frame copy, restores,",
        "// re-executes the two instructions the entry JUMP replaced and jumps back to sw 0x1C944C.",
        "// Until the tables' header magic 'VXT1' is at DDR 0x80600000: no kernel runs, and every row whose frame machine is",
        "// 5 gets 32 zeros in its track buffer (silence). Per voice v: P+1 = v, P+2 = the frame's note-start budget (the",
        "// state word 'budget', 4, at the first voice), P+4 = HEAD + 12v, P+6 = the store, P+18 = P+26 = the track buffer",
        "// when the row is VOX (kernel 8 writes there, and kernel 17's zeros), else P+18 = OUTZ (a non-VOX row's buffer is",
        "// never written). The stack is the firmware's I7, as Waverider's loop uses it.",
        "// It has never run on a DSP. .NOCOMPRESS throughout.",
        ".SECTION/PM seg_pmco;", ".NOCOMPRESS;", ".GLOBAL vx_loop.;", "vx_loop.:", *save,
        f"      R0 = DM({VT.AREA:#x});", f"      R1 = {VT.MAGIC:#x};", "      COMP(R0, R1);",
        "      IF NE JUMP vx_lp_nomagic;",
        f"      R0 = DM({S('budget')});", f"      DM({P + 8:#x}) = R0;",
        "      R0 = 0;", f"      DM({S('v')}) = R0;",
        f"      R0 = {lay['HEAD']:#x};", f"      DM({S('head')}) = R0;",
        f"      R0 = {VT.STORE:#x};", f"      DM({S('store')}) = R0;",
        "vx_lp_voice:",
        f"      R9 = DM({S('v')});",
        "      CALL vx_lp_machine;",               # R2 = the row's machine, R3 = its track buffer
        f"      R4 = {lay['OUTZ']:#x};",
        "      R8 = 5;", "      COMP(R2, R8);", "      IF NE JUMP vx_lp_out;",
        "      R4 = PASS R3;",
        "vx_lp_out:",
        f"      I1 = {P:#x};",
        f"      R9 = DM({S('v')});", "      DM(1, I1) = R9;",
        f"      R8 = DM({S('head')});", "      DM(4, I1) = R8;",
        f"      R8 = DM({S('store')});", "      DM(6, I1) = R8;",
        "      DM(18, I1) = R4;", "      DM(26, I1) = R3;",
        f"      R4 = {P:#x};",
        "      CALL vx_frame.;",
        f"      R8 = DM({S('head')});", "      R9 = 12;", "      R8 = R8 + R9;", f"      DM({S('head')}) = R8;",
        f"      R8 = DM({S('store')});", f"      R9 = {STORE_STRIDE};", "      R8 = R8 + R9;", f"      DM({S('store')}) = R8;",
        f"      R8 = DM({S('v')});", "      R9 = 1;", "      R8 = R8 + R9;", f"      DM({S('v')}) = R8;",
        "      R9 = 16;", "      COMP(R8, R9);", "      IF LT JUMP vx_lp_voice;",
        "      JUMP vx_lp_done;",
        "vx_lp_nomagic:",
        f"      R8 = DM({S('nomagic')});", "      R9 = 1;", "      R8 = R8 + R9;", f"      DM({S('nomagic')}) = R8;",
        "      R0 = 0;", f"      DM({S('v')}) = R0;",
        "vx_lp_quiet:",
        f"      R9 = DM({S('v')});",
        "      CALL vx_lp_machine;",
        "      R8 = 5;", "      COMP(R2, R8);", "      IF NE JUMP vx_lp_qnext;",
        "      I1 = R3;", "      R8 = 0;", "      R11 = 32;",
        "      LCNTR = R11, DO vx_lp_qz UNTIL LCE;",
        "      vx_lp_qz: DM(I1, M6) = R8;",
        "vx_lp_qnext:",
        f"      R8 = DM({S('v')});", "      R9 = 1;", "      R8 = R8 + R9;", f"      DM({S('v')}) = R8;",
        "      R9 = 16;", "      COMP(R8, R9);", "      IF LT JUMP vx_lp_quiet;",
        "vx_lp_done:", *rest,
        "      I5 = DM(-24, I6);                 // the two instructions the entry JUMP replaced (0x1c9448, 0x1c944a)",
        "      R10 = DM(-34, I6);",
        f"      JUMP {RESUME_SW:#x};",
        "",
        "// vx_lp_machine: R9 = v -> R2 = the frame copy's machine word (16 bits at byte 148 + 2v), R3 = track_buffer[v].",
        "// Clobbers R8, R10-R13, I1.",
        "vx_lp_machine:",
        "      R10 = LSHIFT R9 BY 1;", "      R11 = 148;", "      R10 = R10 + R11;",
        f"      R11 = {FRAME_COPY:#x};", "      R12 = R11 + R10;", "      R13 = -4;", "      R12 = R12 AND R13;",
        "      I1 = R12;", "      R2 = DM(0, I1);",
        "      R13 = 2;", "      R13 = R10 AND R13;", "      IF EQ JUMP vx_lp_low;",
        "      R2 = LSHIFT R2 BY -16;",
        "vx_lp_low:",
        "      R13 = 0xFFFF;", "      R2 = R2 AND R13;",
        "      R10 = LSHIFT R9 BY 2;", f"      R11 = {TRACK_BUFFERS:#x};", "      R12 = R11 + R10;",
        "      I1 = R12;", "      R3 = DM(0, I1);",
        "      RTS;", ""])


def count_source(lay: dict) -> str:
    S = lambda k: f"{lay['STATE'] + STATE[k]:#x}"            # noqa: E731
    return "\n".join([
        "// vx_count.asm -- dnfw's block_count.asm (angellinares/dn2_firmware_explore, AGPL-3.0-or-later) with VOX's state",
        "// addresses and a label jump. GENERATED by tools/vox_cf/vox_engine.py. Every block passes it (the entry JUMP at",
        "// sw 0x1C9448 comes here): the cumulative block count goes, halves swapped, to reply word 2 of both reply pages",
        "// (bytes the ColdFire never reads; dnfw's tools/dn2sharc_load.py reads them through usbprobe), EMUCLK to MARK,",
        "// then on to the loop. Uses R8, R9 (saved). It has never run on a DSP.",
        ".SECTION/PM seg_pmco;", ".NOCOMPRESS;", ".GLOBAL vx_count.;", "vx_count.:",
        f"      DM({S('c_r8')}) = R8;", f"      DM({S('c_r9')}) = R9;",
        f"      R8 = DM({S('blocks')});", "      R9 = 1;", "      R8 = R8 + R9;", f"      DM({S('blocks')}) = R8;",
        "      R9 = LSHIFT R8 BY 16;", "      R8 = LSHIFT R8 BY -16;", "      R8 = R8 OR R9;",
        f"      DM({REPLY[0] + 8:#x}) = R8;", f"      DM({REPLY[1] + 8:#x}) = R8;",
        "      R8 = EMUCLK;", f"      DM({S('mark')}) = R8;",
        f"      R8 = DM({S('c_r8')});", f"      R9 = DM({S('c_r9')});",
        "      JUMP vx_loop.;", ""])


def idle_source(lay: dict) -> str:
    S = lambda k: f"{lay['STATE'] + STATE[k]:#x}"            # noqa: E731
    r1, r3, r4 = (lambda k: (f"{REPLY[0] + k:#x}", f"{REPLY[1] + k:#x}"))(4), \
        (f"{REPLY[0] + 12:#x}", f"{REPLY[1] + 12:#x}"), (f"{REPLY[0] + 16:#x}", f"{REPLY[1] + 16:#x}")
    return "\n".join([
        "// vx_idle.asm -- dnfw's idle_load.asm (angellinares/dn2_firmware_explore, AGPL-3.0-or-later) with VOX's state",
        "// addresses and label jumps (its Waverider-only PRST part left out). GENERATED by tools/vox_cf/vox_engine.py.",
        "// The idle task's back edge at sw 0xB88ABB jumps here; it adds the idle task's own cycles to reply word 1, counts",
        "// stretches of a frame or more in word 3 and the window's longest stretch in word 4 (dnfw's docs/sharc-load.md),",
        "// then jumps back to sw 0xB88AAB. Uses R8-R11 (saved). It has never run on a DSP.",
        ".SECTION/PM seg_pmco;", ".NOCOMPRESS;", ".GLOBAL vx_idle.;", "vx_idle.:",
        f"      DM({S('i_r8')}) = R8;", f"      DM({S('i_r9')}) = R9;", f"      DM({S('i_r10')}) = R10;",
        f"      DM({S('i_r11')}) = R11;",
        f"      R9 = DM({S('i_pass')});", "      R10 = 1;", "      R9 = R9 + R10;", f"      DM({S('i_pass')}) = R9;",
        "      R8 = EMUCLK;", f"      R9 = DM({S('i_last')});", f"      DM({S('i_last')}) = R8;",
        "      R10 = R8 - R9;", "      R11 = 4096;", "      COMPU(R10, R11);", "      IF GE JUMP vx_idle_busy;",
        f"      R9 = DM({S('i_idle')});", "      R9 = R9 + R10;", f"      DM({S('i_idle')}) = R9;",
        "      R10 = LSHIFT R9 BY 16;", "      R9 = LSHIFT R9 BY -16;", "      R9 = R9 OR R10;",
        f"      DM({r1[0]}) = R9;", f"      DM({r1[1]}) = R9;",
        "      JUMP vx_idle_out;",
        "vx_idle_busy:",
        "      R11 = 666667;", "      COMPU(R10, R11);", "      IF LT JUMP vx_idle_max;",
        f"      R9 = DM({S('i_over')});", "      R11 = 1;", "      R9 = R9 + R11;", f"      DM({S('i_over')}) = R9;",
        "      R8 = LSHIFT R9 BY 16;", "      R9 = LSHIFT R9 BY -16;", "      R9 = R9 OR R8;",
        f"      DM({r3[0]}) = R9;", f"      DM({r3[1]}) = R9;",
        "vx_idle_max:",
        f"      R9 = DM({S('i_max')});", "      COMPU(R10, R9);", "      IF LT JUMP vx_idle_count;",
        f"      DM({S('i_max')}) = R10;",
        "vx_idle_count:",
        f"      R9 = DM({S('i_win')});", "      R11 = 1;", "      R9 = R9 + R11;", "      R11 = 1500;",
        "      COMPU(R9, R11);", "      IF LT JUMP vx_idle_keep;",
        f"      R9 = DM({S('i_max')});", "      R8 = LSHIFT R9 BY 16;", "      R9 = LSHIFT R9 BY -16;", "      R9 = R9 OR R8;",
        f"      DM({r4[0]}) = R9;", f"      DM({r4[1]}) = R9;", "      R9 = R9 - R9;", f"      DM({S('i_max')}) = R9;",
        "vx_idle_keep:",
        f"      DM({S('i_win')}) = R9;",
        "vx_idle_out:",
        f"      R8 = DM({S('i_r8')});", f"      R9 = DM({S('i_r9')});", f"      R10 = DM({S('i_r10')});",
        f"      R11 = DM({S('i_r11')});",
        f"      JUMP {IDLE_RETURN_SW:#x};", ""])


def shim_source(save_dm: int) -> str:
    sv = [f"      DM({save_dm + 4 * i:#x}) = {r};" for i, r in enumerate(SHIM_REGS)]
    ld = [f"      {r} = DM({save_dm + 4 * i:#x});" for i, r in enumerate(SHIM_REGS)]
    return "\n".join([
        "// vx_rec_shim.asm -- GENERATED by tools/vox_cf/vox_engine.py. Our own code (AGPL-3.0-or-later). The chip build's",
        "// vx_rec: calls vx_rec_mdma with the same R4, R8 and keeps every register vx_rec_mdma clobbers but R0-R3",
        "// (R5, R12-R15, I0-I3). Needed because kernel 17 reads its job pointer through I1 between the 'go' and the",
        "// 'wait' call, and vx_rec_mdma's go clobbers I1. Its clobbers are then R0-R3, inside the core copy's set, which",
        "// kernel 17 was checked with. It has never run on a DSP.",
        ".SECTION/PM seg_pmco;", ".NOCOMPRESS;", ".GLOBAL vx_rec.;", "vx_rec.:", *sv,
        "      CALL vx_rec_mdma.;", *ld, "      RTS;", ""])


# -- assembling and linking ----------------------------------------------------------------------------------------

def _H():
    sys.path[:0] = [str(PROJECT / "scripts")]
    import vox_asm_check as H                     # noqa: PLC0415  (selas 2b26d3b through dnfw's wrapper)
    return H


JUMP_LABEL = re.compile(r"^((?:IF\s+\w+\s+)?(?:JUMP|CALL)\s+)([A-Za-z_][\w.]*)(\s*(?:\(DB\))?\s*;)$", re.IGNORECASE)


def scan(text: str):
    """As dnfw's m3._selas counts: -> (labels {name: instruction index} for labels on lines of their own,
    defined {every label}, refs [(line number, instruction index, label)] of `JUMP/CALL label`)."""
    labels, defined, refs, k = {}, set(), [], 0
    for n, line in enumerate(text.splitlines()):
        t = line.split("//", 1)[0].strip()
        mlab = re.match(r"^([A-Za-z_][\w.]*):", t)
        if mlab:
            defined.add(mlab.group(1))
        if t.endswith(":") and not t.startswith("."):
            labels[t[:-1]] = k
        if t and not t.startswith(".") and not t.endswith(":"):
            body = t[len(mlab.group(0)):].strip() if mlab and not t.endswith(":") else t
            m = JUMP_LABEL.match(body)
            if m:
                refs.append((n, k, m.group(2)))
            if mlab and not t.endswith(":"):
                labels[mlab.group(1)] = k
            k += 1
    return labels, defined, refs


def assemble_text(H, text: str, name: str, work: pathlib.Path):
    src = work / f"{name}.asm"
    src.write_text(text, encoding="utf-8")
    H.m3.m1._wsl, H.m3.m1._wsl_path, H.m3.m1.SELAS = H.native_selas, H.rel, "selas"
    H.CUR["work"] = work
    be, offs = H.m3._selas(src, work)
    be = H.patch_dp(be, offs, text)
    return sharc_object.load_bytes(be), offs


def split_parts_text(lay: dict | None = None) -> list[tuple[str, str]]:
    """Every part the split places (kernels and the loop's three stubs), as (name, source). The stubs name data addresses
    (LAY); their size does not depend on them."""
    lay = lay or data_layout(L1_CODE_DM + 0x8000)
    return ([(p, (ASM / f"{p}.asm").read_text(encoding="utf-8")) for p in KERNEL_PARTS]
            + [("vx_loop", loop_source(lay)), ("vx_count", count_source(lay)), ("vx_idle", idle_source(lay))])


def rec_text(lay: dict, variant: str) -> str:
    """The variant's record copy, its own object at the start of L2 (REC_SLOT bytes, the rest NOPs)."""
    if variant == "chip":
        return shim_source(lay["STATE"] + STATE["shim"]) + "\n" + (ASM / "vx_rec_mdma.asm").read_text(encoding="utf-8")
    if variant in ("emu", "meas"):                # meas measures the third run's build: the core copy
        return (ASM / "vx_rec.asm").read_text(encoding="utf-8")
    raise VoxEngineError(f"variant {variant!r}")


def ms_text(lay: dict) -> str:
    """The "meas" variant's own object: stubs, mark, press records, publisher (tools/vox_cf/vox_meas.py)."""
    return VM.ms_source(P=lay["P"], head=lay["HEAD"], i_over=lay["STATE"] + STATE["i_over"], frame_copy=FRAME_COPY,
                        reply=REPLY, magic_at=VT.AREA, magic=VT.MAGIC)


def instruction_lines(text: str) -> list[str]:
    """The source lines that are instructions, in order (as scan() counts them)."""
    out = []
    for line in text.splitlines():
        t = line.split("//", 1)[0].strip()
        if not t or t.startswith(".") or t.endswith(":"):
            continue
        out.append(line)
    return out


def load_plan(path: pathlib.Path = SPLIT_PLAN) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def object_texts(plan: dict, variant: str, lay: dict) -> tuple[dict[str, str], dict]:
    """-> ({"L1": text, "REC": text, "L2": text}, facts) for PLAN (vox_split.py's plan.json)."""
    import vox_split as SP                        # noqa: PLC0415
    parts = split_parts_text(lay)
    sites = []
    if variant == "meas":                         # the same units: only CALL/JUMP targets change (vox_meas.retarget)
        parts, sites = VM.retarget(parts)
    units = SP.units_of(parts)
    ids = [u["id"] for u in units]
    placed = plan["L1"] + plan["L2"]
    if sorted(placed) != sorted(ids) or len(set(placed)) != len(placed):
        missing = sorted(set(ids) - set(placed))[:5]
        extra = sorted(set(placed) - set(ids))[:5]
        raise VoxEngineError(f"the split plan does not match the sources' units (missing {missing}, unknown {extra}): "
                             "make a new plan with vox_split.py")
    order = {"L1": plan["L1"], "L2": plan["L2"]}
    synth = SP.synth_labels(units, order)
    head = ("// GENERATED by tools/vox_cf/vox_engine.py from engine/asm/ and the split plan "
            f"{SPLIT_PLAN.parent.name} (tools/vox_cf/vox_split.py): units of the kernels' own lines, unchanged.")
    texts = {"L1": SP.emit(units, order["L1"], "// VOX L1 code. " + head, synth),
             "REC": rec_text(lay, variant),
             "L2": SP.emit(units, order["L2"], "// VOX L2 code. " + head, synth)}
    if variant == "meas":
        texts["MS"] = ms_text(lay)
    facts = {"units": len(units), "jumps": SP.fallthrough_jumps(units, order), "synth": synth,
             "l1_units": len(order["L1"]), "l2_units": len(order["L2"]), "sites": sites}
    return texts, facts


def absolutize(text: str, symtab: dict | None, placeholder: int):
    """Every `JUMP/CALL label` whose label the text does not define -> `JUMP/CALL 0x<address>` (Type 8a absolute).
    SYMTAB None: PLACEHOLDER for every one (same size: Type 8a is always 48 bits). -> (text, [(index, label, sw)])"""
    labels, defined, refs = scan(text)
    lines = text.splitlines()
    far = []
    for n, k, lab in refs:
        if lab in defined:
            continue
        if symtab is not None and lab not in symtab:
            raise VoxEngineError(f"line {n + 1} jumps to {lab!r}, defined in no object")
        sw = placeholder if symtab is None else symtab[lab]
        line = lines[n]
        code_part = line.split("//", 1)[0]
        new = re.sub(rf"\b{re.escape(lab)}(?=\s*(\(DB\))?\s*;)", f"{sw:#x}", code_part, count=1)
        if new == code_part:
            raise VoxEngineError(f"could not rewrite line {n + 1}: {line!r}")
        lines[n] = new + ("  //" + line.split("//", 1)[1] if "//" in line else "") + f"  // -> {lab} (absolute)"
        far.append((k, lab, sw))
    return "\n".join(lines) + "\n", far


def link(H, work: pathlib.Path, plan: dict, variant: str) -> dict:
    """Assemble the three objects twice: first with placeholder far addresses (sizes, the L1 data layout, the symbol
    table), then with the real ones; the second must keep every instruction's offset. -> {"objs", "layout", "symtab",
    "facts"}"""
    probe = data_layout(L1_CODE_DM + 0x8000)
    texts, facts = object_texts(plan, variant, probe)
    p1 = {}
    for name, t in texts.items():
        tt, _ = absolutize(t, None, BASES[name])
        p1[name] = assemble_text(H, tt, f"vox_{name.lower()}_{variant}_pass1", work)
    lay = data_layout(L1_CODE_DM + len(p1["L1"][0]))
    if len(p1["REC"][0]) > REC_SLOT:
        raise VoxEngineError(f"the {variant} record copy is {len(p1['REC'][0])} B, over its {REC_SLOT} B slot")
    if "MS" in p1:
        ms_offs = p1["MS"][1]
        if any(ms_offs[2 * k] != 2 * VM.STUB_SW * k for k in range(VM.N)):
            raise VoxEngineError("the meas stubs are not 12 bytes each from the object's start")
        if VM.MS_L2 + len(p1["MS"][0]) + NOP_TAIL > VM.MS_DATA:
            raise VoxEngineError(f"the meas code ({len(p1['MS'][0])} B) runs into its data at {VM.MS_DATA:#x}")
    texts, facts = object_texts(plan, variant, lay)
    symtab, where = {}, {}
    for name, t in texts.items():
        labels, _, _ = scan(t)
        for lab, k in labels.items():
            if lab in symtab:
                raise VoxEngineError(f"label {lab} defined twice ({where[lab]}, {name})")
            symtab[lab], where[lab] = BASES[name] + p1[name][1][k] // 2, name
    objs = {}
    for name, t in texts.items():
        tt, far = absolutize(t, symtab, BASES[name])
        code, offs = assemble_text(H, tt, f"vox_{name.lower()}_{variant}", work)
        if offs != p1[name][1] or len(code) != len(p1[name][0]):
            raise VoxEngineError(f"{name}'s instruction offsets changed with its far addresses")
        labels, _, _ = scan(tt)
        objs[name] = {"text": tt, "code": code, "offs": offs, "labels": labels, "far": far, "base": BASES[name]}
    return {"objs": objs, "layout": lay, "symtab": symtab, "where": where, "facts": facts}


def decode_far(H, code: bytes, base_sw: int, offs, far, mem_blocks=()):
    """Decode every rewritten call with digikit's decoder: -> list of problems."""
    stream = bootstream.block(WD.LOAD_ALIAS + 2 * base_sw, code)
    for at, payload in mem_blocks:
        stream += bootstream.block(at, payload)
    run = H.sr.Runner(H.sharcldr.LoadedMemory.from_stream(stream), base_sw)
    bad = []
    for k, lab, sw in far:
        pc = base_sw + offs[k] // 2
        ins = run._decode(pc)
        f = ins.fields
        addr = f.get("addr", f.get("address"))
        if addr is None:
            hi, lo = f.get("addr[23:16]"), f.get("addr[15:0]")
            addr = (hi << 16 | lo) if hi is not None and lo is not None else None
        if not ins.type_name.startswith("8a") or addr != sw or any("pc" in key.lower() and v for key, v in f.items()
                                                                     if key.lower() in ("pcrel", "pc")):
            bad.append(f"instruction {k} ({lab}): {ins.type_name} {dict(f)} (want absolute {sw:#x})")
    return bad


def _rel(f: dict) -> int | None:
    """A decoded instruction's PC-relative offset in short words (signed), or None."""
    hi = next((k for k in f if k.startswith("reladdr[") and not k.endswith("[15:0]")), None)
    if hi is None or "reladdr[15:0]" not in f:
        return None
    top = int(hi[len("reladdr["):].split(":")[0])
    v = (f[hi] << 16) | f["reladdr[15:0]"]
    return v - (1 << (top + 1)) if v >> top & 1 else v


def branch_check(H, objs: dict) -> tuple[bool, list[str]]:
    """Static check (re-split, 2026-12-16): every branch of every object decoded with digikit's decoder. A PC-relative
    one (jump, call, DO loop end) must land on an instruction start of its own object; an absolute one on an instruction
    start of some object; any other instruction whose source says JUMP/CALL/DO is reported. -> (ok, rows)"""
    starts = {name: {o["base"] + x // 2 for x in o["offs"]} for name, o in objs.items()}
    every = set().union(*starts.values())
    bad, counts = [], collections.Counter()
    for name, o in objs.items():
        stream = bootstream.block(WD.LOAD_ALIAS + 2 * o["base"], o["code"])
        run = H.sr.Runner(H.sharcldr.LoadedMemory.from_stream(stream), o["base"])
        src = [ln for ln in o["text"].splitlines()
               if (lambda t: t and not t.startswith(".") and not t.endswith(":"))(ln.split("//", 1)[0].strip())]
        for k, x in enumerate(o["offs"]):
            pc = o["base"] + x // 2
            ins = run._decode(pc)
            f = dict(ins.fields)
            body = src[k].split("//", 1)[0].upper()
            says = re.search(r"\b(JUMP|CALL)\b|\bDO\b", body)
            rel = _rel(f)
            if ins.type_name.startswith("8a_abs"):
                t = (f["addr[23:16]"] << 16) | f["addr[15:0]"]
                counts["absolute"] += 1
                if t not in every and t not in (RESUME_SW, IDLE_RETURN_SW):
                    bad.append(f"{name} instruction {k}: absolute target {t:#x} is no instruction start")
            elif rel is not None:
                counts["relative"] += 1
                if pc + rel not in starts[name]:
                    bad.append(f"{name} instruction {k} ({ins.type_name}): relative target {pc + rel:#x} leaves "
                               f"its object")
            elif says:
                bad.append(f"{name} instruction {k}: {src[k].strip()!r} decodes as {ins.type_name}, not a direct branch")
    rows = [f"  branches: {counts['relative']} PC-relative (jumps, calls, loop ends) all inside their own object, "
            f"{counts['absolute']} absolute all on instruction starts (or the two stock return sites)"
            + ("" if not bad else " -- FAIL: " + "; ".join(bad[:4]))]
    return not bad, rows


def fallthrough_check(H, objs: dict, plan: dict, lay: dict) -> tuple[bool, list[str]]:
    """Static check (re-split, 2026-12-16): every unit that can run on into the next one in the source reaches that unit's
    first instruction in the build: either it is placed right after it, or the JUMP added after it (decoded with digikit's
    decoder, relative or absolute) lands there. Units are walked in plan order against each object's offsets. -> (ok, rows)"""
    import vox_split as SP                        # noqa: PLC0415
    units = SP.units_of(split_parts_text(lay))
    by = {u["id"]: u for u in units}
    order = {"L1": plan["L1"], "L2": plan["L2"]}
    jumps = set(SP.fallthrough_jumps(units, order))
    first, jpc, nxt_pc = {}, {}, {}
    for name in ("L1", "L2"):
        o = objs[name]
        pcs = [o["base"] + x // 2 for x in o["offs"]] + [None]
        k = 0
        for i in order[name]:
            first[i] = pcs[k]
            k += by[i]["n"]
            if i in jumps:
                jpc[i] = (name, pcs[k])
                k += 1
            nxt_pc[i] = pcs[k]
        if k != len(o["offs"]):
            return False, [f"  fall-through: {name}'s instructions ({len(o['offs'])}) do not match the plan's units ({k}) -- FAIL"]
    runs = {n: H.sr.Runner(H.sharcldr.LoadedMemory.from_stream(bootstream.block(WD.LOAD_ALIAS + 2 * o["base"], o["code"])),
                           o["base"]) for n, o in objs.items() if n in ("L1", "L2")}
    bad, direct, via = [], 0, 0
    for u in units:
        if not u["falls"] or u["src_next"] is None:
            continue
        want = first[u["src_next"]]
        if u["id"] in jumps:
            name, pc = jpc[u["id"]]
            f = dict(runs[name]._decode(pc).fields)
            rel = _rel(f)
            got = pc + rel if rel is not None else (f.get("addr[23:16]", 0) << 16) | f.get("addr[15:0]", 0)
            via += 1
        else:
            got = nxt_pc[u["id"]]
            direct += 1
        if got != want:
            bad.append(f"{u['id']} -> {u['src_next']}: reaches {got:#x}, not {want:#x}")
    return not bad, [f"  fall-through: {direct} units run on into their source successor directly, {via} through an added "
                     f"JUMP, every one reaches it" + ("" if not bad else " -- FAIL: " + "; ".join(bad[:4]))]


def patched_rows_text(H, code: bytes, offs, text: str) -> tuple[bool, list[str]]:
    """scripts/vox_asm_check.py's patched_rows on an object's own source text (the split reorders the parts)."""
    run = H.sr.Runner(H.image(code, []), H.CODE_SW)
    seen, bad = {}, []
    from tools.sharc_dev.sharc_core import compute_alu   # noqa: PLC0415
    for k, line in H.dp_lines(text):
        ins = run._decode(H.CODE_SW + offs[k] // 2)
        f = ins.fields
        comp = (f.get("compute[22:16]", 0) << 16) | f.get("compute[15:0]", 0)
        cu, op = (comp >> 20) & 3, (comp >> 12) & 0xFF
        kind = "@CVTD" if "@CVTD" in line else "@CVT" if "@CVT" in line else "@DP"
        seen[kind] = seen.get(kind, 0) + 1
        h = compute_alu.ALU_OPS.get(op) if cu == 0 else None
        nm = getattr(h, "__name__", "?")
        if kind != "@DP" and (ins.type_name != "2a" or nm != {"@CVT": "alu_double_to_float32",
                                                              "@CVTD": "alu_float32_to_double"}[kind]):
            bad.append(f"{kind} decodes as type {ins.type_name}, cu {cu} op {op:#x} ({nm})")
    return not bad, ["  patched: " + ", ".join(f"{v} {k}" for k, v in sorted(seen.items()))
                     + ("; every CVT decodes (digikit's decoder) as the 64-bit ALU conversion, single-function"
                        if not bad else " -- FAIL: " + "; ".join(bad[:3]))]


def meas_site_sw(objs: dict) -> dict[str, int]:
    """Segment -> the sw address of its retargeted CALL/JUMP (the site), in the meas objects."""
    out = {}
    for name in ("L1", "L2"):
        o = objs[name]
        for k, line in enumerate(instruction_lines(o["text"])):
            if "// MEAS: was" in line:
                seg = line.split("(mark ", 1)[1].split(", ", 1)[1].split(")", 1)[0]
                out[seg] = o["base"] + o["offs"][k] // 2
    return out


def meas_after(o: dict, text: str) -> int:
    """The sw address of the instruction after the one whose source is TEXT, in object O."""
    lines = instruction_lines(o["text"])
    k = next(i for i, ln in enumerate(lines) if ln.split("//", 1)[0].strip() == text)
    return o["base"] + o["offs"][k + 1] // 2


def meas_diff_check(emu: dict, meas: dict, sites: list[dict]) -> tuple[bool, list[str]]:
    """The meas variant = emu but for its marks: the record copy the same, every L1 and L2 instruction at the same
    offset, and the only instructions whose bytes differ are the retargeted sites (each a CALL or JUMP, 48 bits, in
    both). -> (ok, rows)"""
    bad, changed, n_sites = [], 0, 0
    if emu["REC"]["code"] != meas["REC"]["code"]:
        bad.append("the record copy differs")
    for name in ("L1", "L2"):
        e, m = emu[name], meas[name]
        if e["offs"] != m["offs"] or len(e["code"]) != len(m["code"]):
            bad.append(f"{name}: instruction offsets differ")
            continue
        lines = instruction_lines(m["text"])
        site_k = {k for k, ln in enumerate(lines) if "// MEAS: was" in ln}
        n_sites += len(site_k)
        ends = e["offs"][1:] + [len(e["code"])]
        for k, (a, b) in enumerate(zip(e["offs"], ends)):
            if e["code"][a:b] != m["code"][a:b]:
                changed += 1
                if k not in site_k:
                    bad.append(f"{name} instruction {k} differs but is no site: {lines[k].strip()!r}")
                elif b - a != 6:
                    bad.append(f"{name} site {k} is not 48 bits")
            elif k in site_k:
                bad.append(f"{name} site {k} kept its bytes: {lines[k].strip()!r}")
    if n_sites != len(sites) or n_sites != len(VM.SITES):
        bad.append(f"{n_sites} sites in the objects, {len(sites)} retargeted, {len(VM.SITES)} in the table")
    rows = [f"meas variant: {len(VM.SITES)} sites retargeted to stubs at sw {VM.MS_SW:#x}; record copy = emu's; every "
            f"L1/L2 instruction at emu's offset; {changed} instructions differ, all of them sites"
            + ("" if not bad else " -- FAIL: " + "; ".join(bad[:4]))]
    return not bad, rows


# -- section 7 -----------------------------------------------------------------------------------------------------

def jump_abs(sw: int) -> bytes:
    """Type 8a absolute JUMP (063e00 + address), dnfw's encoding (`dsp.build3_jump`); checked on dnfw's own objects."""
    return sharc_object.load_bytes(bytes.fromhex(f"063e00{sw:06x}"))


def check_jump_encoding() -> None:
    obj = WD.objects()
    if jump_abs(WD.COUNT_SW) != obj["entry_jump"] or jump_abs(WD.IDLE_SW) != obj["idle_jump"]:
        raise VoxEngineError("063e00 + address is not dnfw's committed entry or idle JUMP")


def data_blocks(lay: dict) -> list[tuple[str, int, bytes]]:
    """The L1 data region as boot blocks (DM byte addresses): zeros but where data is given."""
    H = _H()
    image = bytearray(lay["END"] - lay["STATE"])
    put = lambda dm, b: image.__setitem__(slice(dm - lay["STATE"], dm - lay["STATE"] + len(b)), b)  # noqa: E731
    put(lay["STATE"] + STATE["budget"], struct.pack("<I", BUDGET))
    for v in range(16):
        put(lay["HEAD"] + 12 * v, struct.pack("<3I", 1, 0, 0))
    for k, w in p_words(lay).items():
        put(lay["P"] + 4 * k, struct.pack("<I", w))
    put(lay["JOB"] + 16, struct.pack("<I", POLL_LIMIT))
    for at, payload in H.audio_blocks(list(struct.unpack_from("<257I", H.AUDIO_DUMP.read_bytes(), 0)))[1:]:
        put(au(lay, {H.DATA + H.AU["GT"]: "GT", H.DATA + H.AU["DTB"]: "DTB", H.DATA + H.AU["KT"]: "KT"}[at]), payload)
    tab, grid = H.cos_table_words(), H.fem_grid_words()
    put(lay["TAB"], struct.pack(f"<{len(tab)}I", *tab))
    put(lay["GRID"], struct.pack(f"<{len(grid)}I", *grid))
    return [("VOX's L1 data (state, HEAD, P, job, slot, buffers, tables)", WD.dm_to_load(lay["STATE"]), bytes(image))]


def spans(spec: dict, variant: str) -> list[tuple[str, int, bytes]]:
    """Part 1's table path, then the engine: L1 code (padded to the data), L1 data (to the region's end), L2 code (the
    record copy in its slot, then the rest, padded to the range's end)."""
    lay = spec["layout"]
    l1 = bytes.fromhex(spec[f"l1_{variant}"])
    l2 = bytes.fromhex(spec.get(f"l2_{variant}", spec["l2"]))    # engines before the re-split: one L2 object
    out = VD.spans({"vx_load": spec["vx_load"]})
    out.append((f"VOX L1 code ({variant}): the hottest units of the voice block (split plan {spec.get('plan', 'none')})",
                WD.dm_to_load(L1_CODE_DM), l1 + bytes(lay["STATE"] - L1_CODE_DM - len(l1))))
    (what, at, data), = data_blocks(lay)
    out.append((what, at, data + bytes(WD.dm_to_load(L1_REGION[1]) - at - len(data))))
    out.append((f"VOX L2 code ({variant}): record copy, then the other units (split plan {spec.get('plan', 'none')})", L2_RANGE[0],
                l2 + bytes(L2_RANGE[1] - L2_RANGE[0] - len(l2))))
    return out


def _check_free(stock: bytes, span_list) -> None:
    blocks = [b for b in bootstream.walk(stock).blocks if b.count]
    lo_l1, hi_l1 = WD.dm_to_load(L1_REGION[0]), WD.dm_to_load(L1_REGION[1])
    for what, at, payload in span_list:
        lo, hi = at, at + len(payload)
        inside = ((lo_l1 <= lo and hi <= hi_l1) or (WD.DDR_REGION[0] <= lo and hi <= WD.DDR_REGION[1])
                  or (L2_RANGE[0] <= lo and hi <= L2_RANGE[1]))
        if not inside:
            raise VoxEngineError(f"{what} at {lo:#x}+{len(payload):#x} leaves VOX's L1 region, L2 range and DDR region")
        for b in blocks:
            if b.target < hi and lo < b.target + b.count:
                raise VoxEngineError(f"{what} at {lo:#x}+{len(payload):#x} overlaps the stock block at "
                                     f"{b.target:#x}+{b.count:#x}")
    ordered = sorted((at, at + len(p), w) for w, at, p in span_list)
    for (a0, a1, w0), (b0, b1, w1) in zip(ordered, ordered[1:]):
        if b0 < a1:
            raise VoxEngineError(f"{w0} and {w1} overlap")
    if L2_RANGE[0] <= WD.STOCK_L2_END:
        raise VoxEngineError("the L2 range starts inside the stock image")


def site_loads() -> list[tuple[str, int, int]]:
    return VD.site_loads({}) + [("the entry jump", WD.sw_to_load(WD.ENTRY_SW), len(WD.ENTRY_STOCK)),
                                ("the machine lookup's type 5", WD.dm_to_load(WD.LOOKUP_DM + 20), 4),
                                ("the idle task's jump", WD.l2_sw_to_load(WD.IDLE_SITE_SW), len(WD.IDLE_SITE_STOCK))]


def section7(stock: bytes, spec: dict, variant: str = "chip", extra_blocks=(), check_size: bool = True) -> bytes:
    """Stock DN2 1.11 section 7 -> VOX's. EXTRA_BLOCKS: (load address, bytes) added after the rest (test images only)."""
    WD._check_stock(stock)
    if bootstream.read_span(stock, WD.sw_to_load(WD.ENTRY_SW), len(WD.ENTRY_STOCK)) != WD.ENTRY_STOCK:
        raise VoxEngineError("sw 0x1c9448 is not the stock `i5=dm(-0x18,i6); r10=dm(-0x22,i6)`")
    if bootstream.read_span(stock, WD.l2_sw_to_load(WD.IDLE_SITE_SW), len(WD.IDLE_SITE_STOCK)) != WD.IDLE_SITE_STOCK:
        raise VoxEngineError("sw 0xb88abb is not the stock idle loop's `jump (pc,-0x10)`")
    if bootstream.read_span(stock, WD.sw_to_load(WD.TABLE_SITE_SW), 6) != WD.TABLE_SITE_STOCK:
        raise VoxEngineError("sw 0x1c9d9f is not the stock `i4 = 0x268a68`")
    if bootstream.read_span(stock, WD.sw_to_load(WD.BOUND_SITE_SW), 6) != WD.BOUND_SITE_STOCK:
        raise VoxEngineError("sw 0x1c9daa is not the stock `r1 = lshift r2 by -2`")
    if struct.unpack("<4I", bootstream.read_span(stock, WD.dm_to_load(0x268A68), 16)) != WD.CMD_STOCK:
        raise VoxEngineError("the command table at 0x268a68 is not stock")
    lookup = struct.unpack("<8I", bootstream.read_span(stock, WD.dm_to_load(WD.LOOKUP_DM), 32))
    if lookup != WD.LOOKUP_STOCK:
        raise VoxEngineError(f"the machine lookup is {lookup}, not stock {WD.LOOKUP_STOCK}")
    check_jump_encoding()
    added = spans(spec, variant)
    _check_free(stock, added)
    stream = b"".join(WD.stream_blocks(at, payload) for _, at, payload in added)
    stream += b"".join(bootstream.block(at, payload) for at, payload in extra_blocks)
    out = bytearray(bootstream.insert_before_final(stock, stream))
    bootstream.write_span(out, WD.sw_to_load(WD.TABLE_SITE_SW), bytes.fromhex(spec["i4"]))
    bootstream.write_span(out, WD.sw_to_load(WD.BOUND_SITE_SW), WD.BOUND_SITE_NEW)
    bootstream.write_span(out, WD.sw_to_load(WD.ENTRY_SW), jump_abs(spec["count_sw"]) + WD.NOP16)
    bootstream.write_span(out, WD.dm_to_load(WD.LOOKUP_DM + 20), struct.pack("<I", 5))
    bootstream.write_span(out, WD.l2_sw_to_load(WD.IDLE_SITE_SW), jump_abs(spec["idle_sw"]))
    result = bytes(out)
    walked = bootstream.walk(result)
    if not walked.complete or walked.stopped_at != len(result):
        raise VoxEngineError(f"the result does not walk as a boot stream ({walked.reason})")
    if check_size:
        WD.check_upload_size(result)
    return result


# -- files ---------------------------------------------------------------------------------------------------------

SOURCES = KERNEL_PARTS + ["vx_rec", "vx_rec_mdma", "vx_load"]


def source_hashes() -> dict[str, str]:
    return {p: hashlib.sha256((ASM / f"{p}.asm").read_bytes()).hexdigest() for p in SOURCES}


def newest() -> pathlib.Path:
    found = sorted(HERE.glob("eng_*/vox_engine.json"))
    if not found:
        raise SystemExit("no tools/vox_cf/eng_*/vox_engine.json: run vox_engine.py first")
    return found[-1].parent


def load_spec(folder: pathlib.Path | None = None) -> dict:
    folder = folder or newest()
    spec = json.loads((folder / "vox_engine.json").read_text(encoding="utf-8"))
    if spec["sources"] != source_hashes():
        changed = [k for k, v in source_hashes().items() if spec["sources"].get(k) != v]
        raise SystemExit(f"engine/asm changed since {folder.name} ({', '.join(changed)}): run vox_engine.py again")
    if "meas" in spec and spec["meas"]["sha256"] != VM.source_sha256():
        raise SystemExit(f"tools/vox_cf/vox_meas.py changed since {folder.name}: run vox_engine.py again")
    if "plan_sha256" in spec and spec["plan_sha256"] != hashlib.sha256(SPLIT_PLAN.read_bytes()).hexdigest():
        raise SystemExit(f"{folder.name} was built with another split plan than {SPLIT_PLAN}: run vox_engine.py again")
    spec["folder"] = str(folder)
    return spec


def section7_builder(folder: pathlib.Path | None = None, variant: str = "chip"):
    spec = load_spec(folder)

    def build(stock: bytes):
        return section7(stock, spec, variant), site_loads(), True
    return build


def text_rows(H, name: str, text: str) -> tuple[bool, list[str]]:
    """The source-line checks (D11 D12 D13 D16 D17 D18 D19) on a generated or emitted source."""
    lines = text.splitlines()
    bad = {"pre-modify outside .NOCOMPRESS": [], "ABS": [], "DM(Ii, <number>)": [], "(PC, label)": [],
           "MODIFY without (NW)": [], "LW/CVT (D18)": H.lw_lines(name, text), "conditional shift by an immediate (D19)": []}
    comp = True
    for n, line in enumerate(lines, 1):
        c = line.split("//")[0]
        if ".NOCOMPRESS" in c:
            comp = False
        elif ".COMPRESS" in c:
            comp = True
        elif comp and re.search(r"\b[DP]M\(\s*M\d+\s*,\s*I\d+\s*\)", c, re.I):
            bad["pre-modify outside .NOCOMPRESS"].append(n)
        if re.search(r"\bABS\b", c, re.I):
            bad["ABS"].append(n)
        if re.search(r"\b[DP]M\(\s*I\d+\s*,\s*[-+]?\s*(0x[0-9a-f]+|\d+)\s*\)", c, re.I):
            bad["DM(Ii, <number>)"].append(n)
        if re.search(r"\b(JUMP|CALL)\s*\(\s*PC\s*,\s*[A-Za-z_]", c, re.I):
            bad["(PC, label)"].append(n)
        if re.search(r"\bMODIFY\s*\(\s*I\d+\s*,[^)]*\)(?!\s*\(\s*NW\s*\))", c, re.I):
            bad["MODIFY without (NW)"].append(n)
        if re.search(r"^\s*IF\s+\w+\b(?!\s+(JUMP|CALL|RTS|RTI)\b).*\b(LSHIFT|ASHIFT|ROT|FEXT|FDEP|BSET|BCLR|BTGL|BTST)\b"
                     r".*\bBY\s*[-+]?\s*(0x[0-9a-f]+|\d+)", c, re.I):
            bad["conditional shift by an immediate (D19)"].append(n)
    if any(bad.values()):
        return False, [f"  static: {name}: " + ", ".join(f"{k} {v}" for k, v in bad.items() if v) + " -- FAIL"]
    return True, [f"  static: {name}: D11 D12 D13 D16 D17 D18 D19 clean"]


def main() -> int:
    H = _H()
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    out = HERE / f"eng_{stamp}"
    out.mkdir()
    work = out / "work"
    work.mkdir()
    rows = [f"VOX DSP engine in section 7 (stage 5.5 part 2, re-split by plan), {datetime.datetime.now():%Y-%m-%d %H:%M}"]
    ok = True
    a = VD.assemble(work)                          # part 1's vx_load and i4 (with its own checks)
    plan = load_plan()
    links = {v: link(H, work, plan, v) for v in VARIANTS}
    lay = links["chip"]["layout"]
    if any(links[v]["layout"] != lay for v in VARIANTS):
        raise VoxEngineError("the variants' L1 data layouts differ")
    O = {v: links[v]["objs"] for v in links}
    same_l1 = O["chip"]["L1"]["code"] == O["emu"]["L1"]["code"]
    same_l2 = O["chip"]["L2"]["code"] == O["emu"]["L2"]["code"]
    if lay["END"] > L1_REGION[1]:
        raise VoxEngineError(f"L1 does not fit: code to {L1_CODE_DM + len(O['chip']['L1']['code']):#x}, data to "
                             f"{lay['END']:#x}, region ends {L1_REGION[1]:#x}")
    l2_img = {}
    for v in links:
        rec, main_ = O[v]["REC"]["code"], O[v]["L2"]["code"]
        l2_img[v] = rec + bytes(REC_SLOT - len(rec)) + main_
        if "MS" in O[v]:                          # the counters at 0x200E0000, after zeros (NOPs)
            pad = VM.MS_L2 - L2_RANGE[0] - len(l2_img[v])
            if pad < NOP_TAIL:
                raise VoxEngineError(f"L2 code reaches {L2_RANGE[0] + len(l2_img[v]):#x}, into the meas code")
            l2_img[v] += bytes(pad) + O[v]["MS"]["code"]
        if len(l2_img[v]) + NOP_TAIL > L2_RANGE[1] - L2_RANGE[0]:
            raise VoxEngineError(f"L2 code {len(l2_img[v])} B does not fit {L2_RANGE}")
    names = ("vx_loop.", "vx_count.", "vx_idle.", "vx_frame.", "vx_frame_test.", "vx_rec.")
    ent = {v: {lab: links[v]["symtab"][lab] for lab in names} for v in links}
    for lab in names:
        if any(ent["chip"][lab] != ent[v][lab] for v in VARIANTS):
            raise VoxEngineError(f"{lab} moved between the variants")
    m_ok, m_rows = meas_diff_check(O["emu"], O["meas"], links["meas"]["facts"]["sites"])
    ok &= m_ok
    facts = links["chip"]["facts"]
    rows += [f"split plan: {SPLIT_PLAN.parent.name} ({facts['units']} units: L1 {facts['l1_units']}, L2 "
             f"{facts['l2_units']}); fall-through JUMPs added {len(facts['jumps'])}, labels added {len(facts['synth'])}",
             f"L1 code: {len(O['chip']['L1']['code']):,} B at {L1_CODE_DM:#x} (sw {L1_CODE_SW:#x}); the same in both "
             f"variants: {same_l1}",
             f"L1 data: {lay['STATE']:#x}..{lay['END']:#x} ({lay['END'] - lay['STATE']:,} B, guard gaps of {GAP} B); "
             f"L1 region ends {L1_REGION[1]:#x}: {L1_REGION[1] - lay['END']:,} B spare",
             "  " + ", ".join(f"{k} {v:#x}" for k, v in lay.items()),
             f"L2: record copy at {L2_RANGE[0]:#x} (sw {L2_CODE_SW:#x}; chip {len(O['chip']['REC']['code'])} B, emu "
             f"{len(O['emu']['REC']['code'])} B, slot {REC_SLOT} B), then {len(O['chip']['L2']['code']):,} B at "
             f"{L2_RANGE[0] + REC_SLOT:#x} (sw {BASES['L2']:#x}) .. {L2_RANGE[0] + len(l2_img['chip']):#x}; the same in "
             f"both variants: {same_l2}; range {L2_RANGE[0]:#x}..{L2_RANGE[1]:#x} "
             f"({L2_RANGE[1] - L2_RANGE[0] - len(l2_img['chip']):,} B spare)",
             "entry points (sw): " + ", ".join(f"{k} {v:#x} ({links['chip']['where'][k]})"
                                                for k, v in ent["chip"].items())]
    rows += m_rows
    for v in links:
        far_all, bad_all = [], []
        for n, o in O[v].items():
            bad_all += [f"{n}: {b}" for b in decode_far(H, o["code"], o["base"], o["offs"], o["far"])]
            far_all += o["far"]
        reach = max((abs(sw - L1_CODE_SW) for _, _, sw in O[v]["L1"]["far"]), default=0)
        rows.append(f"far branches made absolute ({v}): " + ", ".join(f"{n} {len(o['far'])}" for n, o in O[v].items())
                    + f"; decoded as Type 8a absolute to the right address: {len(far_all) - len(bad_all)}/{len(far_all)}"
                    + f" (L1 -> L2 distance up to {reach:,} short words, PC-relative reach {REL_REACH:,})")
        rows += ["  " + b for b in bad_all[:5]]
        ok &= not bad_all
        b_ok, b_rows = branch_check(H, O[v])
        f_ok, f_rows = fallthrough_check(H, O[v], plan, lay)
        rows += [f"static checks ({v}):"] + b_rows + f_rows
        ok &= b_ok and f_ok
        for n, o in O[v].items():
            s_ok, s_rows = H.static_checks(o["code"], o["offs"], None)
            d_ok, d_rows = patched_rows_text(H, o["code"], o["offs"], o["text"])
            t_ok, t_rows = text_rows(H, f"{n} source", o["text"])
            rows += [f"  {n}:"] + s_rows + d_rows + t_rows
            ok &= s_ok and d_ok and t_ok
    p_ok, p_rows = H.parts_static(KERNEL_PARTS + ["vx_rec", "vx_rec_mdma"])
    rows += ["static checks, engine/asm sources:"] + p_rows
    ok &= p_ok
    ok &= same_l1 and same_l2
    gen = {"vx_loop": loop_source(lay), "vx_count": count_source(lay), "vx_idle": idle_source(lay),
           "vx_rec_shim": shim_source(lay["STATE"] + STATE["shim"])}
    for name, t in gen.items():
        (out / f"{name}.asm").write_text(t, encoding="utf-8")
        g_ok, g_rows = text_rows(H, f"{name} (generated)", t)
        rows += g_rows
        ok &= g_ok
    check_jump_encoding()
    rows.append(f"entry JUMP {jump_abs(ent['chip']['vx_count.']).hex()} + NOP at sw {WD.ENTRY_SW:#x} -> vx_count "
                f"{ent['chip']['vx_count.']:#x}; idle JUMP {jump_abs(ent['chip']['vx_idle.']).hex()} at sw "
                f"{WD.IDLE_SITE_SW:#x} -> vx_idle {ent['chip']['vx_idle.']:#x} (encoding = dnfw's committed jumps)")
    spec = {"what": "VOX's DSP half, the engine (stage 5.5 part 2, re-split)", "sources": source_hashes(),
            "plan": SPLIT_PLAN.parent.name, "plan_sha256": hashlib.sha256(SPLIT_PLAN.read_bytes()).hexdigest(),
            "vx_load": a["code"].hex(), "i4": a["i4"].hex(),
            "l2_chip": l2_img["chip"].hex(), "l2_emu": l2_img["emu"].hex(), "l2": l2_img["emu"].hex(),
            "l1_chip": O["chip"]["L1"]["code"].hex(), "l1_emu": O["emu"]["L1"]["code"].hex(), "layout": lay,
            "l1_code_dm": L1_CODE_DM, "l2_range": list(L2_RANGE), "l2_code_sw": L2_CODE_SW, "bases": BASES,
            "rec_slot": REC_SLOT,
            "count_sw": ent["chip"]["vx_count."], "idle_sw": ent["chip"]["vx_idle."],
            "loop_sw": ent["chip"]["vx_loop."], "frame_sw": ent["chip"]["vx_frame."],
            "frame_test_sw": ent["chip"]["vx_frame_test."], "rec_sw": {v: ent[v]["vx_rec."] for v in links},
            "symbols": {v: links[v]["symtab"] for v in links},
            "regions": {v: links[v]["where"] for v in links},
            "p_words": p_words(lay), "store": VT.STORE, "store_stride": STORE_STRIDE, "state": STATE,
            "budget": BUDGET, "poll_limit": POLL_LIMIT, "au_base": AU_BASE,
            # the "meas" variant (2026-12-17, tools/vox_cf/vox_meas.py): emu + cycle counters
            "l1_meas": O["meas"]["L1"]["code"].hex(), "l2_meas": l2_img["meas"].hex(),
            "meas": {"sha256": VM.source_sha256(), "version": VM.VERSION, "ms_sw": VM.MS_SW, "ms_l2": VM.MS_L2,
                     "ms_data": VM.MS_DATA, "ms_bytes": len(O["meas"]["MS"]["code"]),
                     "segments": [n for n, _ in VM.SEGMENTS], "sites": links["meas"]["facts"]["sites"],
                     "site_sw": meas_site_sw(O["meas"]),
                     "after_emuclk_sw": meas_after(O["meas"]["MS"], "R8 = EMUCLK;"),
                     "press_sw": links["meas"]["symtab"]["vx_ms_press"],
                     "pub_sw": links["meas"]["symtab"]["vx_ms_pub"],
                     "state": VM.ST, "records": VM.RECORDS, "ring": VM.RING_AT, "snap": VM.SNAP_AT,
                     "snap_words": VM.SNAP_WORDS, "halves": VM.HALVES, "magic": VM.MAGIC}}
    (out / "vox_engine.json").write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    for v in links:
        for n, o in O[v].items():
            (out / f"vox_{n.lower()}_{v}.asm").write_text(o["text"], encoding="utf-8")
    from dnfw.cli.files import read_image         # noqa: PLC0415
    from dnfw.firmware.load import load           # noqa: PLC0415
    stock = load(read_image(PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx")).container.find(7).unpack()
    for v in VARIANTS:
        s7 = section7(stock, spec, v)
        rows.append(f"section 7 ({v}) on stock: {len(stock):,} -> {len(s7):,} B (limit {WD.STREAM_LIMIT:,}, "
                    f"{WD.STREAM_LIMIT - len(s7):,} spare); walks complete; sha256 {hashlib.sha256(s7).hexdigest()[:16]}")
    rows.append(f"vox_engine.json sha256 {hashlib.sha256((out / 'vox_engine.json').read_bytes()).hexdigest()}")
    rows.append("PASS" if ok else "FAIL")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
