"""Digivoice, VOX stage 4: assemble a VOX kernel and run it in digikit's SHARC emulator, bit for bit
against the C (stage 2), with no firmware at all.

    python -B scripts\\vox_asm_check.py [noise] [cascade] [cascade_fast] [source] [source_fast] [phase] [phsrc] [fdiv] [phsrc_fast] [mix] [out] [audio] [dmath] [ctlres] [ctlres_fast] [--native] [--ctlres-cost] [--python-calls=N]

Each kernel's source is engine/asm/<kernel>.asm. It is assembled with selache's selas at commit
2b26d3b (tools/selache_build/target_2b26d3b) through dnfw's fix-up wrapper `_selas`
(scripts/sharc_waverider_m3.py, run unchanged), placed with its inputs in an otherwise empty memory
image, called once as a C function would be (R4, R8, R12; returns by RTS), and its output compared
word for word with the C kernel's output in the frozen port set (the C's own files; the C passes them).

The emulator is digikit's Python SHARC runner (tools/sharc_dev/sharc_run.py), the exact one;
--native also runs digikit's native engine (tools/sharc_native/, ~20x faster) and requires the two
to agree. Work files go to a new tools/vox_asm/<stamp>/ folder; nothing in external/ is written.

Tools: selache (https://github.com/js216/selache, GPL-3.0, tool only); dnfw
(https://github.com/angellinares/dn2_firmware_explore, AGPL-3.0-or-later, Angel Linares): the
selas wrapper and boot-stream helpers; digikit (https://github.com/ElekLabs/digikit,
AGPL-3.0-or-later): the emulator. Credited in CREDITS.md. Digivoice is AGPL-3.0-or-later.
"""
import os
import pathlib
import re
import struct
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
DNFW = ROOT / "external" / "dn2_firmware_explore"
DIGIKIT = ROOT / "external" / "digikit"
SELAS = ROOT / "tools" / "selache_build" / "target_2b26d3b" / "release" / "selas.exe"
NATIVE = ROOT / "tools" / "sharc_native" / "shared-core" / "target" / "release" / "sharc_native.dll"
ASM = ROOT / "engine" / "asm"
VECTORS = ROOT / "engine" / "reference" / "port_vectors" / "261211-192425" / "kernels"
# The recorded calls each check replays, pinned by name (2026-12-12 health check: a newer recording
# must not change what a check checks without anyone noticing). Recordings: tools/vox_asm/dumps/.
# source_261212-123436.bin is a failed, partial run (its output folders were missing): never use it.
DUMPS = ROOT / "tools" / "vox_asm" / "dumps"
CASCADE_DUMP = DUMPS / "cascade_261211-201428.bin"     # voice_test --dump-cascade, every 37th, 4000
SOURCE_DUMP = DUMPS / "source_261212-123443.bin"       # voice_test --dump-source, every 37th, 4000
# plus every block of 4 extra cases (not in the frozen set): source mixes glottal+saw and saw+square,
# which the 28 frozen cases never use (cases: source_extra_cases_261212-123934.txt)
SOURCE_EXTRA_DUMP = DUMPS / "source_extra_261212-123934.bin"
PHASE_DUMP = DUMPS / "phase_261212-125823.bin"         # voice_test --dump-phase, every 37th, 4000
# plus every block of 5 extra cases that make FRY, GRWL and high jitter fire (the frozen set has one
# FRY/GRWL case; cases: phase_extra_cases_261212-125823.txt)
PHASE_EXTRA_DUMP = DUMPS / "phase_extra_261212-125823.bin"
PHSRC_DUMP = DUMPS / "phsrc_261212-131154.bin"         # voice_test --dump-phsrc, every 37th, 4000
# plus every block of 9 extra cases: the 5 phase cases and the 4 source-mix cases
# (cases: phsrc_extra_cases_261212-131154.txt)
PHSRC_EXTRA_DUMP = DUMPS / "phsrc_extra_261212-131154.bin"
# The audio path after the source (kernels 6-8): voice_test --dump-audio, 448-word records (format in
# engine/c/vox_voice.h), C build 261212-142426: the 28 frozen cases every 37th (4000) and every block of 11
# extra cases (the 9 phsrc extras + a1 TALK with CONS, NASL and AIR full, a2 AIR and BEAT banks;
# cases: audio_extra_cases_261212-142459.txt). The four 16-voice load cases: audio_W1..W4_261212-142459.bin.
# Re-recorded 261212-150038 from C build 261212-145028 (option B: block-rate division and sqrt by the chip
# recipe): same cases, some control-derived inputs move by a rounding step; the 261212-142459 files stay
# as they were (they still pass) but these are the ones checked.
AUDIO_DUMP = DUMPS / "audio_261212-150038.bin"
AUDIO_EXTRA_DUMP = DUMPS / "audio_extra_261212-150038.bin"

sys.dont_write_bytecode = True
sys.path[:0] = [str(DNFW / "src"), str(DNFW / "scripts"), str(DIGIKIT)]
sys.path.append(str(ROOT / "tools" / "pyvenv_digikit" / "Lib" / "site-packages"))   # networkx
os.environ.setdefault("MYPY_CACHE_DIR", str(ROOT / "tools" / "sharc_native" / "mypy_cache"))

import sharc_waverider_m3 as m3                                   # noqa: E402
from dnfw.image import bootstream, sharc_object                   # noqa: E402
from tools.sharc_dev import sharc_run as sr, sharcldr              # noqa: E402
from tools.sharc_dev.sharc_core import state as st                 # noqa: E402
from tools.sharc_dev.sharc_core.memory import _dm_read, _dm_write  # noqa: E402

CODE_DM = 0x2DD600                 # L1, where dnfw's Waverider code goes (VOX replaces it)
CODE_SW = CODE_DM // 2
LOAD_ALIAS = 0x28000000            # boot-stream load address = alias + DM byte address
DATA = 0x80600000                  # DDR: inputs and outputs
RETURN_SW = 0x17C000               # a return address with nothing at it: the run stops there (byte 0x2F8000 since stage 5.3's kernel 17 (84 KB with everything); was 0x177000 (byte 0x2EE000), past Waverider's L1 space: test only; was 0x173000 until kernel 13's plain version, 0x170800 until kernel 11)
# (was 0x16F000 until 2026-12-12: only 0x500 short words after CODE_SW, which vx_phsrc_fast outgrew;
# assemble() now refuses code that reaches RETURN_SW)
MODE1_RND32 = 1 << 16              # 32-bit float results (see the report on MODE1)

CUR = {"work": None}


def rel(p):
    return os.path.relpath(pathlib.Path(p).resolve(), CUR["work"])


def native_selas(script, work):
    argv = script.split()
    argv[0] = str(SELAS)
    return subprocess.run(argv, capture_output=True, text=True, cwd=work)


# SHARC+ 64-bit float ops (ADSP-SC58x/2158x PRM Tables 18-6 and 18-8, as digikit's compute_alu.py and
# compute_mult.py decode them): single-precision opcode -> double one, per compute unit.
DP_OPS = {(0, 0x81): 0x11, (0, 0x82): 0x12, (0, 0x8A): 0x13, (0, 0xA2): 0x14, (0, 0xB2): 0x15, (0, 0xA1): 0x16,
          (0, 0xC9): 0x17, (0, 0xCD): 0x19, (0, 0xCA): 0x1B, (1, 0x30): 0x31}


def dp_lines(src_text):
    """Indexes (in m3._selas's instruction count) of the source lines marked `@DP`."""
    out, k = [], 0
    for line in src_text.splitlines():
        text = line.split("//", 1)[0].strip()
        if text and not text.startswith(".") and not text.endswith(":"):
            if "@DP" in line or "@CVT" in line:
                out.append((k, line))
            k += 1
    return out


def patch_dp(be, offs, src_text):
    """D14: selas assembles `F1:0 = F3:2 * F5:4` as `F1 = F3 * F5`. Our sources write the single twin on the
    low registers (`F0 = F2 * F4  // @DP ...`); swap its opcode for the double one. Single-function compute
    only (48-bit, unconditional, nothing in parallel: 013e 00..): anything else stops the build."""
    out = bytearray(be)
    for k, line in dp_lines(src_text):
        o = offs[k]
        # big-endian parcels: 01 3e | 00 <cu, op hi> | <op lo, rn> <rx, ry>
        cu, op = (out[o + 3] >> 4) & 3, ((out[o + 3] & 0x0F) << 4) | (out[o + 4] >> 4)
        if "@CVT" in line:              # D18 (kernel 14): `Fn = PASS Fl // @CVT(D)` -> FN = CVT FX:Y (0x1E) / FM:N = CVT FX (0x1D)
            if (cu, op) != (0, 0xA1) or out[o:o + 3] != b"\x01\x3e\x00" or out[o + 3] & 0xC0:
                raise SystemExit(f"@CVT line is not a plain PASS I can patch ({out[o:o + 6].hex()}): {line}")
            new = 0x1D if "@CVTD" in line else 0x1E
        elif (cu, op) not in DP_OPS or out[o:o + 3] != b"\x01\x3e\x00" or out[o + 3] & 0xC0:
            raise SystemExit(f"@DP line is not a plain compute I can patch ({out[o:o + 6].hex()}): {line}")
        else:
            new = DP_OPS[(cu, op)]
        out[o + 3] = (out[o + 3] & 0xF0) | (new >> 4)
        out[o + 4] = (out[o + 4] & 0x0F) | ((new & 0x0F) << 4)
    return bytes(out)


def assemble(name, work):
    m3.m1._wsl, m3.m1._wsl_path, m3.m1.SELAS = native_selas, rel, "selas"
    CUR["work"] = work
    be, offs = m3._selas(ASM / f"{name}.asm", work)
    be = patch_dp(be, offs, (ASM / f"{name}.asm").read_text(encoding="utf-8"))
    code = sharc_object.load_bytes(be)
    if CODE_SW + (len(code) + 1) // 2 > RETURN_SW:
        raise SystemExit(f"{name}: {len(code)} bytes of code reach the harness's return address")
    return code, offs


def image(code, blocks):
    stream = bootstream.block(LOAD_ALIAS + CODE_DM, code)
    for at, payload in blocks:
        stream += bootstream.block(at, payload)
    return sharcldr.LoadedMemory.from_stream(stream)


def call(mem, regs, mode1, max_steps=2_000_000):
    """One call at CODE_SW in the Python runner -> (state, result)."""
    r = sr.Runner(mem, CODE_SW, regs={"MODE1": mode1, **FIXED})
    r = r.fresh_call(CODE_SW, regs=regs, return_address=RETURN_SW)
    res = r.run(max_steps)
    return r.state, res


def words(state, at, n):
    out = []
    for k in range(n):
        v = _dm_read(state, at + 4 * k, 4)
        out.append(v.value if isinstance(v, st.Const) else None)
    return out


def native_call(mem, state0_regs, mode1, pokes, outs, max_steps=2_000_000):
    """The same call in digikit's native engine -> {address: word}."""
    from tools.sharc_dev import sharc_transpile_run as nr
    state = sr.make_state(mem, CODE_SW, regs={"MODE1": mode1})
    core = nr.NativeCore(nr.pack_image(mem), str(NATIVE))
    nr.to_native(core, state)
    core.set_option(nr.OPT_RUNTIME_DECODE, 1)      # decode our code at run time (dnfw does the same)
    for at, v in pokes.items():
        core.poke(at, v.to_bytes(4, "little"), 4)
    core.fresh_call(CODE_SW, RETURN_SW)
    for name, v in state0_regs.items():
        core.set_reg(st.UREG_CODES[name], st.Const(v & 0xFFFFFFFF))
    steps = core.run(max_steps)
    returned = core.pc() == RETURN_SW
    return {at: core.peek(at, 4) for at in outs}, steps, ("returned" if returned else core._halted_reason)


# -- static checks (docs/vox_standards_check.md, D1 D6 D8 D11 D12 D13 D16 D17 D18 D19) --------------------------------

FIXED = {"M5": 0, "M6": 1, "M7": 0xFFFFFFFF, "M13": 0, "M14": 1, "M15": 0xFFFFFFFF,
         "L0": 0, "L1": 0, "L2": 0, "L3": 0, "L4": 0, "L5": 0}     # the firmware's pins (digikit finding 130)


def premodify_outside_nocompress(name):
    """D11 (2026-12-12): selas 2b26d3b compresses a pre-modify access DM(Mm, Ii) / PM(Mm, Ii) into the
    16-bit type 3c, which only post-modifies. -> source lines that have one where compression is on."""
    import re
    bad, compress = [], True
    for n, line in enumerate((ASM / f"{name}.asm").read_text(encoding="utf-8").splitlines(), 1):
        code_part = line.split("//")[0]
        if ".NOCOMPRESS" in code_part:
            compress = False
        elif ".COMPRESS" in code_part:
            compress = True
        elif compress and re.search(r"\b[DP]M\(\s*M\d+\s*,\s*I\d+\s*\)", code_part, re.I):
            bad.append(n)
    return bad


def abs_lines(name):
    """D12 (2026-12-12): selas 2b26d3b assembles a float ABS wrongly: "F0 = ABS (F8 - F5)" drops the
    second register (its parser keeps only the first, and files it under its TRUNC operation). No
    kernel may use ABS until each form is checked. -> source lines with ABS in code."""
    import re
    return [n for n, line in enumerate((ASM / f"{name}.asm").read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"\bABS\b", line.split("//")[0], re.I)]


def offset_not_postmod_lines(name):
    """D13 (2026-12-12): selas 2b26d3b assembles `DM(Ii, <number>)` / `PM(Ii, <number>)` (meant: access,
    then Ii += number) exactly like `DM(<number>, Ii)`: a plain offset access, Ii NOT updated, no warning.
    Step a pointer with an M register (`DM(I4, M3)`) or MODIFY; write `DM(<number>, Ii)` for an offset.
    -> source lines that have the I-register-first form with a number (decimal, hex, signed) as modifier.
    NAME is a kernel name in engine/asm or a path to a .asm file (for the known positive)."""
    import re
    src = pathlib.Path(name) if str(name).endswith(".asm") else ASM / f"{name}.asm"
    pat = re.compile(r"\b[DP]M\(\s*I\d+\s*,\s*[-+]?\s*(0x[0-9a-f]+|\d+)\s*\)", re.I)
    return [n for n, line in enumerate(src.read_text(encoding="utf-8").splitlines(), 1)
            if pat.search(line.split("//")[0])]


def pc_relative_label_lines(name):
    """D16 (2026-12-12): selas 2b26d3b assembles `JUMP (PC, label)` (and `IF cond JUMP (PC, label)`) as a jump
    to ITSELF: the code hangs, no warning (found in vx_rec.asm's first build; known positive in
    tools/vox_asm/known_positive_d16_*). Write `JUMP label;` as every kernel does. -> source lines with a
    PC-relative JUMP or CALL to a label."""
    import re
    src = pathlib.Path(name) if str(name).endswith(".asm") else ASM / f"{name}.asm"
    pat = re.compile(r"\b(JUMP|CALL)\s*\(\s*PC\s*,\s*[A-Za-z_]", re.I)
    return [n for n, line in enumerate(src.read_text(encoding="utf-8").splitlines(), 1)
            if pat.search(line.split("//")[0])]


def modify_bytes_lines(name):
    """D17 (2026-12-12, kernel 10b): in byte-address mode `MODIFY(Ii, n)` and `MODIFY(Ii, Mm)` step Ii by n (or
    Mm) BYTES, not words; kernel 10b's first build never hit its cache because of it (still bit-exact: only the
    instruction counts showed it). Write `MODIFY(Ii, n)(NW)` to step words. -> source lines with a MODIFY that
    has no (NW). NAME is a kernel name in engine/asm or a path to a .asm file (for the known positive)."""
    import re
    src = pathlib.Path(name) if str(name).endswith(".asm") else ASM / f"{name}.asm"
    pat = re.compile(r"\bMODIFY\s*\(\s*I\d+\s*,[^)]*\)(?!\s*\(\s*NW\s*\))", re.I)
    return [n for n, line in enumerate(src.read_text(encoding="utf-8").splitlines(), 1)
            if pat.search(line.split("//")[0])]


def conditional_shift_imm_lines(name):
    """D19 (2026-12-16, first VOX hardware run): a CONDITIONAL shifter operation by an immediate
    (`IF NE R8 = LSHIFT R8 BY -16;`) is never sign-fixed by dnfw's post-pass `fix_shift_imm`, which matches only the
    unconditional form (first parcel 0x023E); selas leaves the 12-bit field's top bits 0 where the chip needs 0x78,
    and the ADSP-21569 raises ILOPI (the DSP halted on the unit, docs/vox_hw_diagnosis_261216.md). The stock corpus
    has no conditional shift. Write `IF <not cond> JUMP skip; Rn = LSHIFT Rx BY -k; skip:` instead.
    -> source lines with `IF <cond>` and a shifter operation (LSHIFT ASHIFT ROT FEXT FDEP BSET BCLR BTGL BTST) BY
    a number. NAME is a kernel name in engine/asm or a path to a .asm file (for the known positive)."""
    import re
    src = pathlib.Path(name) if str(name).endswith(".asm") else ASM / f"{name}.asm"
    pat = re.compile(r"^\s*IF\s+\w+\b(?!\s+(JUMP|CALL|RTS|RTI)\b).*\b(LSHIFT|ASHIFT|ROT|FEXT|FDEP|BSET|BCLR|BTGL|BTST)\b"
                     r".*\bBY\s*[-+]?\s*(0x[0-9a-f]+|\d+)", re.I)
    return [n for n, line in enumerate(src.read_text(encoding="utf-8").splitlines(), 1)
            if pat.search(line.split("//")[0])]


LW_OK = re.compile(r"^(R(\d+) = DM\((\d+), I\d\)|DM\((\d+), I\d\) = R(\d+)) \(LW\)$")


def lw_lines(name, text=None):
    """D18 (kernel 14, 2026-12-13): a 64-bit access only as `Rn = DM(<k>, Ii) (LW)` or `DM(<k>, Ii) = Rn (LW)`, n and
    k even (the pair Rn+1:Rn, an 8-byte aligned word; the post-modify LW form moved one word in digikit); and CVT only
    as the patched twin (`Fn = PASS Fm  // @CVT...`): selas does not know CVT. -> source line numbers that break it"""
    text = text if text is not None else (ASM / f"{name}.asm").read_text(encoding="utf-8")
    bad = []
    for i, line in enumerate(text.splitlines(), 1):
        code = line.split("//", 1)[0].strip().rstrip(";").strip()
        if "(LW)" in code.upper():
            m = LW_OK.match(code)
            if not m or int(m.group(2) or m.group(5)) % 2 or int(m.group(3) or m.group(4)) % 2:
                bad.append(i)
        if re.search(r"\bCVT\b", code, re.I) or (code and "@CVT" in line and not re.match(r"^F\d+ = PASS F\d+$", code)):
            bad.append(i)
    return bad


def static_checks(code, offs, name=None):
    """D6: every instruction decodes at the width selas chose. D1: the last 11 instructions of every
    hardware loop body (all of a shorter body) are 48-bit (digikit finding 91). D11: no pre-modify
    access where selas may compress it. -> (ok, rows)"""
    run = sr.Runner(image(code, []), CODE_SW)
    bad_width, loops, bad_loop = [], 0, []
    starts = {CODE_SW + o // 2: (o, (offs[i + 1] if i + 1 < len(offs) else len(code)) - o)
              for i, o in enumerate(offs)}
    for pc, (o, width) in sorted(starts.items()):
        ins = run._decode(pc)
        if ins.length_bytes != width:
            bad_width.append(f"byte {o}: selas {width} bytes, decoder {ins.length_bytes} ({ins.type_name})")
        if ins.type_name.startswith(("12a", "13a")):              # DO ... UNTIL: end = pc + reladdr
            f = ins.fields
            rel = (f.get("reladdr[22:16]", 0) << 16) | f.get("reladdr[15:0]", 0)
            end = pc + rel
            body = [q for q in sorted(starts) if pc < q <= end]
            loops += 1
            short = [q for q in body[-11:] if starts[q][1] != 6]
            if end not in starts:
                bad_loop.append(f"loop at byte {o}: its end is not an instruction start")
            elif short:
                bad_loop.append(f"loop at byte {o}: {len(short)} of its last {min(11, len(body))} "
                                f"instructions are not 48-bit")
    rows = [f"  static: {len(offs)} instructions at selas's widths"
            + ("" if not bad_width else f", {len(bad_width)} NOT: " + "; ".join(bad_width[:3])),
            f"  static: {loops} loop(s), last 11 instructions 48-bit"
            + ("" if not bad_loop else " -- FAIL: " + "; ".join(bad_loop))]
    pre = premodify_outside_nocompress(name) if name else []
    absl = abs_lines(name) if name else []
    d13 = offset_not_postmod_lines(name) if name else []
    d16 = pc_relative_label_lines(name) if name else []
    d17 = modify_bytes_lines(name) if name else []
    d19 = conditional_shift_imm_lines(name) if name else []
    if name:
        rows.append("  static: pre-modify DM(Mm, Ii) only in .NOCOMPRESS"
                    + ("" if not pre else f" -- FAIL: source line(s) {pre}"))
        rows.append("  static: no ABS" + ("" if not absl else f" -- FAIL: source line(s) {absl}"))
        rows.append("  static: no DM(Ii, <number>) (D13)" + ("" if not d13 else f" -- FAIL: source line(s) {d13}"))
        rows.append("  static: no JUMP/CALL (PC, label) (D16)" + ("" if not d16 else f" -- FAIL: source line(s) {d16}"))
        rows.append("  static: every MODIFY has (NW) (D17)" + ("" if not d17 else f" -- FAIL: source line(s) {d17}"))
        rows.append("  static: no conditional shift by an immediate (D19)" + ("" if not d19 else f" -- FAIL: source line(s) {d19}"))
    return not bad_width and not bad_loop and not pre and not absl and not d13 and not d16 and not d17 and not d19, rows


def parts_static(parts):
    """The source-line checks (D11 D12 D13 D16 D17) on every file of a kernel assembled from several parts
    (replay() runs them only for a single-file kernel). -> (ok, rows)"""
    rows, ok = [], True
    for part in parts:
        found = {"pre-modify outside .NOCOMPRESS": premodify_outside_nocompress(part), "ABS": abs_lines(part),
                 "DM(Ii, <number>)": offset_not_postmod_lines(part), "JUMP/CALL (PC, label)": pc_relative_label_lines(part),
                 "MODIFY without (NW)": modify_bytes_lines(part), "LW/CVT form (D18)": lw_lines(part),
                 "conditional shift by an immediate (D19)": conditional_shift_imm_lines(part)}
        if any(found.values()):
            ok = False
            rows.append(f"  static: {part}: " + ", ".join(f"{k} {v}" for k, v in found.items() if v) + " -- FAIL")
    if ok:
        rows.append(f"  static: pre-modify DM(Mm, Ii) only in .NOCOMPRESS, no ABS, no DM(Ii, <number>), no (PC, label), "
                    f"every MODIFY (NW), LW only as DM(<even>, Ii) on an even pair and CVT only as the patched twin "
                    f"(D18), no conditional shift by an immediate (D19) (all {len(parts)} files)")
    return ok, rows


def fixed_kept(state):
    """D8: MODE1 and the firmware's pinned M and L registers as they were before the call."""
    bad = []
    for name, want in {**FIXED, "MODE1": MODE1_RND32}.items():
        v = state.uregs.get(st.UREG_CODES[name])
        if not (isinstance(v, st.Const) and v.value == want):
            bad.append(name)
    return bad


# -- kernels ----------------------------------------------------------------------------

def check_noise(work, native):
    n = 4096
    want_u = list(struct.unpack(f"<{n}I", (VECTORS / "noise_u32.bin").read_bytes()))
    want_f = [struct.unpack("<I", struct.pack("<f", x))[0]
              for x in struct.unpack(f"<{n}d", (VECTORS / "noise_f64.bin").read_bytes())]
    code, offs = assemble("vx_noise", work)
    state_at, out_at = DATA, DATA + 0x100
    seed = 0x9E3779B1
    mem = image(code, [(state_at, struct.pack("<I", seed)), (out_at, bytes(4 * n))])
    regs = {"R4": state_at, "R8": n, "R12": out_at}
    rows, ok = [], True
    for label, mode1 in (("RND32 set", MODE1_RND32), ("RND32 clear (reset value)", 0)):
        s, res = call(mem, regs, mode1)
        got_f = words(s, out_at, n)
        got_s = words(s, state_at, 1)[0]
        bad = sum(g != w for g, w in zip(got_f, want_f))
        first = next((k for k, (g, w) in enumerate(zip(got_f, want_f)) if g != w), None)
        returned = res.final_pc_sw == RETURN_SW
        stop = "returned (RTS)" if returned else res.halt.reason
        line = (f"  MODE1 {label}: {res.instructions} instructions, stop: {stop}; "
                f"{n - bad}/{n} floats bit-identical; state {got_s:#010x} want {want_u[-1]:#010x}")
        if first is not None:
            line += f"; first differs at {first}: {got_f[first]:#010x} want {want_f[first]:#010x}"
        rows.append(line)
        if mode1 == MODE1_RND32:
            ok = bad == 0 and got_s == want_u[-1] and returned
    if native:
        got, steps, why = native_call(mem, regs, MODE1_RND32, {}, [out_at + 4 * k for k in range(n)] + [state_at])
        nb = sum(got[out_at + 4 * k] != want_f[k] for k in range(n)) + (got[state_at] != want_u[-1])
        rows.append(f"  native engine: {steps} instructions, stop: {why}; {nb} words differ")
        ok = ok and nb == 0 and why == "returned"
    s_ok, s_rows = static_checks(code, offs, "vx_noise")
    kept = fixed_kept(call(mem, regs, MODE1_RND32)[0])
    rows.insert(0, f"vx_noise: {len(code)} bytes, {len(offs)} instructions")
    rows[1:1] = s_rows + [f"  MODE1, M and L pins kept: " + ("yes" if not kept else "NO: " + ", ".join(kept))]
    return ok and s_ok and not kept, rows


def check_cascade(work, native):
    """Replays cascade calls recorded from the C voice (voice_test --dump-cascade, 32-bit filter
    build): every record in the native engine (with --native), the first --python-calls in the
    Python runner; each must give the C's 32 outputs and states bit for bit."""
    raw = CASCADE_DUMP.read_bytes()
    recs = [struct.unpack_from("<115I", raw, 460 * k) for k in range(len(raw) // 460)]
    code, offs = assemble("vx_cascade", work)
    P, CO, ST, YS, X = DATA, DATA + 0x40, DATA + 0x80, DATA + 0xC0, DATA + 0x100
    mem = image(code, [(DATA, bytes(0x200))])
    npy = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--python-calls=")), 40)

    def pokes(r):
        n = r[0]
        p = {P: n, P + 4: CO, P + 8: ST, P + 12: YS, P + 16: X, P + 20: 32}
        for k in range(3 * n):
            p[CO + 4 * k], p[ST + 4 * k] = r[1 + k], r[16 + k]
        for k in range(2 * n):
            p[YS + 4 * k] = r[31 + k]
        for k in range(32):
            p[X + 4 * k] = r[41 + k]
        return p

    def want(r):
        return list(r[73:105]) + list(r[105:105 + 2 * r[0]])

    def outs(n):
        return [X + 4 * k for k in range(32)] + [YS + 4 * k for k in range(2 * n)]

    rows, ok = [f"vx_cascade: {len(code)} bytes, {len(offs)} instructions; {len(recs)} recorded calls "
                f"from {CASCADE_DUMP.name}"], True
    bad, steps, kept_bad = 0, [], set()
    s_ok, s_rows = static_checks(code, offs, "vx_cascade")
    rows += s_rows
    for r in recs[:npy]:
        run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=pokes(r))
        run = run.fresh_call(CODE_SW, regs={"R4": P}, return_address=RETURN_SW)
        res = run.run(20_000)
        got = [_dm_read(run.state, a, 4) for a in outs(r[0])]
        got = [g.value if isinstance(g, st.Const) else None for g in got]
        steps.append(res.instructions)
        bad += got != want(r) or res.final_pc_sw != RETURN_SW
        kept_bad.update(fixed_kept(run.state))
    rows.append(f"  Python runner: {min(npy, len(recs))} calls, {bad} differ; "
                f"{min(steps)}-{max(steps)} instructions a call")
    rows.append("  MODE1, M and L pins kept: " + ("yes" if not kept_bad else "NO: " + ", ".join(sorted(kept_bad))))
    ok = bad == 0 and s_ok and not kept_bad
    if native:
        from tools.sharc_dev import sharc_transpile_run as nr
        state = sr.make_state(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        nbad, nsteps, first = 0, [], None
        for i, r in enumerate(recs):
            for at, v in pokes(r).items():
                core.poke(at, v.to_bytes(4, "little"), 4)
            core.fresh_call(CODE_SW, RETURN_SW)
            core.set_reg(st.UREG_CODES["R4"], st.Const(P))
            nsteps.append(core.run(20_000))
            got = [core.peek(a, 4) for a in outs(r[0])]
            if got != want(r) or core.pc() != RETURN_SW:
                nbad += 1
                first = i if first is None else first
        rows.append(f"  native engine: {len(recs)} calls, {nbad} differ"
                    + (f" (first: call {first})" if first is not None else "")
                    + f"; {min(nsteps)}-{max(nsteps)} instructions a call")
        ok = ok and nbad == 0
    return ok, rows


def cascade_records():
    raw = CASCADE_DUMP.read_bytes()
    return [struct.unpack_from("<115I", raw, 460 * k) for k in range(len(raw) // 460)]


def replay(name, work, native, layout, label, recs=None, dump=CASCADE_DUMP, blocks=None, key=lambda r: f"N={r[0]}",
           regs=None, built=None, max_steps=20_000, steps_out=None):
    """Replays recorded calls RECS (default: the cascade's) through kernel NAME.
    LAYOUT(r) -> (pokes, [(address, want)]); BLOCKS: fixed data in the image; KEY groups the step counts.
    REGS: registers set at the call (default R4 = DATA); BUILT: (code, offs) already assembled.
    STEPS_OUT: a list that gets the native engine's instruction count of every call, in order."""
    recs = cascade_records() if recs is None else recs
    regs = regs or {"R4": DATA}
    code, offs = built or assemble(name, work)
    mem = image(code, blocks or [(DATA, bytes(0x400))])
    npy = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--python-calls=")), 40)
    rows = [f"{label}: {len(code)} bytes, {len(offs)} instructions; {len(recs)} recorded calls from {dump.name}"]
    s_ok, s_rows = static_checks(code, offs, None if built else name)
    rows += s_rows
    bad, steps, kept_bad = 0, [], set()
    for r in recs[:npy]:
        p, want = layout(r)
        run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=p)
        run = run.fresh_call(CODE_SW, regs=regs, return_address=RETURN_SW)
        res = run.run(max_steps)
        got = [_dm_read(run.state, a, 4) for a, _ in want]
        got = [g.value if isinstance(g, st.Const) else None for g in got]
        steps.append(res.instructions)
        bad += got != [w for _, w in want] or res.final_pc_sw != RETURN_SW
        kept_bad.update(fixed_kept(run.state))
    rows.append(f"  Python runner: {min(npy, len(recs))} calls, {bad} differ; "
                f"{min(steps or [0])}-{max(steps or [0])} instructions a call")
    rows.append("  MODE1, M and L pins kept: " + ("yes" if not kept_bad else "NO: " + ", ".join(sorted(kept_bad))))
    ok = bad == 0 and s_ok and not kept_bad
    if native:
        from tools.sharc_dev import sharc_transpile_run as nr
        state = sr.make_state(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        nbad, nsteps, first, by_n = 0, [], None, {}
        for i, r in enumerate(recs):
            p, want = layout(r)
            for at, v in p.items():
                core.poke(at, v.to_bytes(4, "little"), 4)
            core.fresh_call(CODE_SW, RETURN_SW)
            for rn, rv in regs.items():
                core.set_reg(st.UREG_CODES[rn], st.Const(rv))
            n = core.run(max_steps)
            nsteps.append(n)
            if steps_out is not None:
                steps_out.append(n)
            by_n.setdefault(key(r), set()).add(n)
            if [core.peek(a, 4) for a, _ in want] != [w for _, w in want] or core.pc() != RETURN_SW:
                nbad += 1
                first = i if first is None else first
        rows.append(f"  native engine: {len(recs)} calls, {nbad} differ"
                    + (f" (first: call {first})" if first is not None else "")
                    + "; instructions a call: " + ", ".join(
                        f"{k}: {min(v)}" + ("" if len(v) == 1 else f"-{max(v)}") for k, v in sorted(by_n.items())))
        ok = ok and nbad == 0
    return ok, rows


def check_cascade_fast(work, native):
    REC, BUF, KT = DATA + 0x40, DATA + 0x100 + 8, DATA + 0x200     # buf has 2 scratch words before it
    ktab = [struct.unpack("<I", struct.pack("<f", float(k)))[0] for k in range(33)]

    def layout(r):
        n = r[0]
        p = {DATA: n, DATA + 4: REC, DATA + 8: BUF, DATA + 12: 32, DATA + 16: KT}
        for i in range(n):
            for j in range(3):
                p[REC + 32 * i + 4 * j] = r[1 + 3 * i + j]
                p[REC + 32 * i + 12 + 4 * j] = r[16 + 3 * i + j]
            p[REC + 32 * i + 24], p[REC + 32 * i + 28] = r[31 + 2 * i], r[32 + 2 * i]
        for k in range(32):
            p[BUF + 4 * k] = r[41 + k]
        p[BUF + 128] = 0
        for k in range(33):
            p[KT + 4 * k] = ktab[k]
        want = [(BUF + 4 * k, r[73 + k]) for k in range(32)]
        for i in range(n):
            want += [(REC + 32 * i + 24, r[105 + 2 * i]), (REC + 32 * i + 28, r[106 + 2 * i])]
        return p, want

    return replay("vx_cascade_fast", work, native, layout, "vx_cascade_fast")


def f32(w):
    return struct.unpack("<f", struct.pack("<I", w))[0]


def source_coverage(gt, recs):
    """Which paths of the source the recorded samples take, worked out in float32 (numpy) from the
    inputs alone: a check only proves the paths it runs, so the report lists them."""
    import numpy as np
    f = np.float32
    c = dict.fromkeys(["samples", "glottal", "open phase", "table guard (i=256)", "saw", "square",
                       "BLEP start", "BLEP end", "BLEP |x|<1", "BLEP 1<=|x|<2", "BLAMP start", "BLAMP end",
                       "BLAMP y<1", "BLAMP 1<=y<2", "tt wrapped"], 0)

    def edge(t, dt2, inv, kind):
        if t < dt2:
            c[f"{kind} start"] += 1
            x = f(t * inv)
        elif t > f(f(1) - dt2):
            c[f"{kind} end"] += 1
            x = f(f(t - f(1)) * inv) if kind == "BLEP" else f(f(f(1) - t) * inv)
        else:
            return
        x = abs(x)
        if x < 1:
            c[f"{kind} |x|<1" if kind == "BLEP" else "BLAMP y<1"] += 1
        elif x < 2:
            c[f"{kind} 1<=|x|<2" if kind == "BLEP" else "BLAMP 1<=y<2"] += 1

    for r in recs:
        wg, ws, wq, oq, gscale, gslope, gtp, gkink = (f(f32(w)) for w in r[:8])
        for k in range(32):
            ph, dt, inv = f(f32(r[8 + k])), f(f32(r[40 + k])), f(f32(r[72 + k]))
            dt2 = f(dt + dt)
            c["samples"] += 1
            if wg != 0:
                c["glottal"] += 1
                if ph < oq:
                    c["open phase"] += 1
                    c["table guard (i=256)"] += int(f(ph * gscale)) >= 256
                    p2 = f(f(ph - oq) + f(1))
                else:
                    p2 = f(ph - oq)
                edge(p2, dt2, inv, "BLEP")
                edge(ph, dt2, inv, "BLAMP")
                tt = f(ph - gtp)
                if tt < 0:
                    c["tt wrapped"] += 1
                    tt = f(tt + f(1))
                edge(tt, dt2, inv, "BLAMP")
            if ws != 0:
                c["saw"] += 1
                edge(ph, dt2, inv, "BLEP")
            if wq != 0:
                c["square"] += 1
                edge(ph, dt2, inv, "BLEP")
                edge(f(ph + f(0.5)) if ph < 0.5 else f(ph - f(0.5)), dt2, inv, "BLEP")
    return c


def source_records():
    recs, gt = [], None
    for dump in (SOURCE_DUMP, SOURCE_EXTRA_DUMP):
        raw = dump.read_bytes()
        g = list(struct.unpack_from("<257I", raw, 0))
        if gt is not None and g != gt:
            raise SystemExit(f"{dump.name}: a different glottal table")
        gt, body = g, raw[4 * 257:]
        recs += [struct.unpack_from("<136I", body, 544 * k) for k in range(len(body) // 544)]
    return gt, recs


def source_key(r):
    return "+".join(n for n, w in zip(("glottal", "saw", "square"), r[:3]) if w & 0x7FFFFFFF) or "silent"


def check_source_fast(work, native):
    """The fast source (vx_source_fast.asm) on the same recorded calls as the plain one. Its inputs
    are laid out per sample (ph, dt, inv_dt) and it reads a difference table d[i] = gtab[i+1] - gtab[i],
    made here in float32 (numpy: one IEEE subtraction, round to nearest even, as the C and the SHARC)."""
    import numpy as np
    gt, recs = source_records()
    g = np.array(gt, dtype=np.uint32).view(np.float32)
    dt_ = (g[1:] - g[:-1]).astype(np.float32).view(np.uint32).tolist()
    GT, DT_, TRI, OUT = DATA + 0x100, DATA + 0x600, DATA + 0xA00, DATA + 0xC00
    blocks = [(DATA, bytes(0x1000)), (GT, struct.pack("<257I", *gt)), (DT_, struct.pack("<256I", *dt_))]

    def layout(r):
        p = {DATA + 4 * k: r[k] for k in range(8)}
        p.update({DATA + 32: GT, DATA + 36: DT_, DATA + 40: TRI, DATA + 44: OUT, DATA + 48: 32})
        for k in range(32):
            p[TRI + 12 * k], p[TRI + 12 * k + 4], p[TRI + 12 * k + 8] = r[8 + k], r[40 + k], r[72 + k]
            p[OUT + 4 * k] = 0xDEADBEEF
        return p, [(OUT + 4 * k, r[104 + k]) for k in range(32)]

    both = pathlib.Path(f"{SOURCE_DUMP.name} + {SOURCE_EXTRA_DUMP.name}")
    return replay("vx_source_fast", work, native, layout, "vx_source_fast", recs, both, blocks, source_key)


def check_source(work, native):
    """Replays source calls recorded from the C voice (voice_test --dump-source, 32-bit filter build):
    the glottal table first (257 floats), then records of 136 words (see engine/c/vox_voice.h).
    Each call must give the C's 32 source samples bit for bit."""
    recs, gt = [], None
    for dump in (SOURCE_DUMP, SOURCE_EXTRA_DUMP):
        raw = dump.read_bytes()
        g = list(struct.unpack_from("<257I", raw, 0))
        if gt is not None and g != gt:
            raise SystemExit(f"{dump.name}: a different glottal table")
        gt, body = g, raw[4 * 257:]
        recs += [struct.unpack_from("<136I", body, 544 * k) for k in range(len(body) // 544)]
    GT, PH, DT, IDT, OUT = DATA + 0x100, DATA + 0x600, DATA + 0x700, DATA + 0x800, DATA + 0x900
    blocks = [(DATA, bytes(0x1000)), (GT, struct.pack("<257I", *gt))]

    def layout(r):
        p = {DATA + 4 * k: r[k] for k in range(8)}
        p.update({DATA + 32: GT, DATA + 36: PH, DATA + 40: DT, DATA + 44: IDT, DATA + 48: OUT, DATA + 52: 32})
        for k in range(32):
            p[PH + 4 * k], p[DT + 4 * k], p[IDT + 4 * k] = r[8 + k], r[40 + k], r[72 + k]
            p[OUT + 4 * k] = 0xDEADBEEF                      # so a sample it fails to write shows
        return p, [(OUT + 4 * k, r[104 + k]) for k in range(32)]

    def key(r):
        return "+".join(n for n, w in zip(("glottal", "saw", "square"), r[:3]) if w & 0x7FFFFFFF) or "silent"

    both = pathlib.Path(f"{SOURCE_DUMP.name} + {SOURCE_EXTRA_DUMP.name}")
    ok, rows = replay("vx_source", work, native, layout, "vx_source", recs, both, blocks, key)
    cov = source_coverage(gt, recs)
    rows.append("  paths taken by the recorded samples: "
                + ", ".join(f"{k} {v}" for k, v in cov.items()))
    return ok, rows


# -- kernel 4: the phase loop ----------------------------------------------------------------

def phase_records():
    recs = []
    for dump in (PHASE_DUMP, PHASE_EXTRA_DUMP):
        raw = dump.read_bytes()
        recs += [struct.unpack_from("<178I", raw, 712 * k) for k in range(len(raw) // 712)]
    return recs


def phase_model(r):
    """The phase loop in Python, step by step as vx_phase.asm does it (integer restoring division,
    TRUNC and a remainder test for dtu, the sticky-bit halving for unsigned -> float), in float32
    (numpy). -> (outputs as the record holds them, paths taken). The C must agree with it too."""
    import numpy as np
    f = np.float32

    def bits(x):
        return int(np.array([x], dtype=np.float32).view(np.uint32)[0])

    def flt(w):
        return np.array([w], dtype=np.uint32).view(np.float32)[0]

    def float_by(i, scale):                       # FLOAT Rn BY scale: signed, one rounding
        i = i - (1 << 32) if i & 0x80000000 else i
        return f(float(i) * 2.0 ** scale)

    def u2f(u, scale):
        return float_by((u >> 1) | (u & 1), scale + 1) if u & 0x80000000 else float_by(u, scale)

    def div(a, b):
        ra, rb = bits(a), bits(b)
        assert 0x800000 <= ra < 0x7F800000 and 0x800000 <= rb < 0x7F800000, "not positive normal"
        rem, mb, q = (ra & 0x7FFFFF) | 0x800000, (rb & 0x7FFFFF) | 0x800000, 0
        for _ in range(26):
            q += q
            if rem - mb >= 0:
                rem -= mb
                q += 1
            rem += rem
        return float_by(q + q + (rem != 0), (ra >> 23) - (rb >> 23) - 26)

    def dtu_of(dt):
        assert 0 < dt < 0.5
        t = int(np.floor(float(dt) * 2.0 ** 32))
        return t + (f(dt - float_by(t, -32)) >= f(2.0 ** -33))

    def xs(s):
        s ^= (s << 13) & 0xFFFFFFFF
        s ^= s >> 17
        return s ^ ((s << 5) & 0xFFFFFFFF)

    incf, jit, shim, inv_base, fry, grwl = (flt(w) for w in r[:6])
    phu, nz, jf, sf, wprev, odd = r[6], r[7], flt(r[8]), flt(r[9]), flt(r[10]), r[11]
    one = f(1.0)
    fry_p, g_amp, g_len = f(f(0.5) * fry), f(one - f(f(0.7) * grwl)), f(f(0.1) * grwl)
    dt = f(incf * jf)
    dtu, inv_dt = dtu_of(dt), div(inv_base, jf)
    out = [[], [], [], [], []]
    c = dict.fromkeys(["samples", "wraps", "dtu rounded up", "ph top bit set", "jitter non-zero",
                       "FRY draws", "FRY hits", "GRWL odd", "GRWL even"], 0)
    c["dtu rounded up"] += dtu != int(np.floor(float(dt) * 2.0 ** 32))
    for _ in range(32):
        c["samples"] += 1
        nz = xs(nz)
        wn = float_by(nz ^ 0x80000000, -31)
        prev = phu
        phu = (phu + dtu) & 0xFFFFFFFF
        c["ph top bit set"] += phu >> 31
        if phu < prev:
            c["wraps"] += 1
            c["jitter non-zero"] += jit != 0
            jf = f(one + f(jit * wn))
            sf = f(one + f(shim * wprev))
            if fry > 0:
                c["FRY draws"] += 1
                nz = xs(nz)
                u = u2f(nz, -32)
                if u < fry_p:
                    c["FRY hits"] += 1
                    jf = f(jf * f(f(0.4) + f(f(0.25) * div(u, fry_p))))
                    sf = f(sf * f(one + f(f(0.6) * fry)))
            if grwl > 0:
                odd = 0 if odd else 1
                c["GRWL odd" if odd else "GRWL even"] += 1
                if odd:
                    sf = f(sf * g_amp)
                    jf = f(jf * f(one - g_len))
                else:
                    jf = f(jf * f(one + g_len))
            dt = f(incf * jf)
            dtu, inv_dt = dtu_of(dt), div(inv_base, jf)
            c["dtu rounded up"] += dtu != int(np.floor(float(dt) * 2.0 ** 32))
        wprev = wn
        for k, x in enumerate((u2f(phu, -32), dt, inv_dt, wn, sf)):
            out[k].append(bits(x))
    return sum(out, []) + [phu, nz, bits(jf), bits(sf), bits(wprev), odd], c


def phase_key(r):
    ph = [f32(w) for w in r[12:44]]
    wraps = sum(b < a for a, b in zip(ph, ph[1:])) + (ph[0] < r[6] / 2.0 ** 32)
    extra = ("+FRY" if r[4] & 0x7FFFFFFF else "") + ("+GRWL" if r[5] & 0x7FFFFFFF else "")
    return f"wraps {min(wraps, 3)}{'+' if wraps > 3 else ''}{extra}"


def check_phase(work, native):
    """Replays phase loops recorded from the C voice (voice_test --dump-phase, 178-word records:
    see engine/c/vox_voice.h). Each call must give the C's 32 x (ph, dt, inv_dt, wn, sf) and the
    end state bit for bit. Also checks the Python model of the kernel's steps against the C."""
    recs = phase_records()
    ST, TRI, NS = DATA + 0x40, DATA + 0x100, DATA + 0x300

    def layout(r):
        p = {DATA + 4 * k: r[k] for k in range(6)}
        p.update({DATA + 24: ST, DATA + 28: TRI, DATA + 32: NS, DATA + 36: 32})
        for k in range(6):
            p[ST + 4 * k] = r[6 + k]
        for k in range(96):
            p[TRI + 4 * k] = 0xDEADBEEF                      # so a word it fails to write shows
        for k in range(64):
            p[NS + 4 * k] = 0xDEADBEEF
        want = []
        for k in range(32):
            want += [(TRI + 12 * k, r[12 + k]), (TRI + 12 * k + 4, r[44 + k]), (TRI + 12 * k + 8, r[76 + k])]
            want += [(NS + 8 * k, r[108 + k]), (NS + 8 * k + 4, r[140 + k])]
        want += [(ST + 4 * k, r[172 + k]) for k in range(6)]
        return p, want

    both = pathlib.Path(f"{PHASE_DUMP.name} + {PHASE_EXTRA_DUMP.name}")
    ok, rows = replay("vx_phase", work, native, layout, "vx_phase", recs, both,
                      [(DATA, bytes(0x1000))], phase_key)
    cov, mbad = {}, 0
    for r in recs:
        got, c = phase_model(r)
        mbad += got != list(r[12:])
        for k, v in c.items():
            cov[k] = cov.get(k, 0) + v
    rows.append(f"  Python model of the kernel's steps vs the C: {len(recs)} blocks, {mbad} differ")
    rows.append("  paths taken by the recorded blocks: " + ", ".join(f"{k} {v}" for k, v in cov.items()))
    return ok and mbad == 0, rows


# -- kernel 5: phase + source merged --------------------------------------------------------

def phsrc_records():
    recs, gt = [], None
    for dump in (PHSRC_DUMP, PHSRC_EXTRA_DUMP):
        raw = dump.read_bytes()
        g = list(struct.unpack_from("<257I", raw, 0))
        if gt is not None and g != gt:
            raise SystemExit(f"{dump.name}: a different glottal table")
        gt, body = g, raw[4 * 257:]
        recs += [struct.unpack_from("<218I", body, 872 * k) for k in range(len(body) // 872)]
    return gt, recs


def phsrc_key(r):
    return f"{source_key(r)}, {phase_key(r[8:186])}"


def check_phsrc(work, native, name="vx_phsrc"):
    """Replays blocks recorded from the C voice (voice_test --dump-phsrc: the glottal table, then
    218-word records, see engine/c/vox_voice.h) through the merged kernel: per sample src, ph, wn,
    sf and the end state must be the C's bit for bit."""
    import numpy as np
    gt, recs = phsrc_records()
    g = np.array(gt, dtype=np.uint32).view(np.float32)
    dtab = (g[1:] - g[:-1]).astype(np.float32).view(np.uint32).tolist()
    S, Z, OUT, GT, DTB = DATA + 0x80, DATA + 0xE0, DATA + 0x200, DATA + 0x800, DATA + 0xC10
    blocks = [(DATA, bytes(0x1100)), (GT, struct.pack("<257I", *gt)), (DTB, struct.pack("<256I", *dtab))]

    def layout(r):
        p = {DATA + 4 * k: r[k] for k in range(8)}
        p.update({DATA + 32: GT, DATA + 36: DTB, DATA + 64: S, DATA + 68: OUT, DATA + 72: 32, DATA + 76: Z})
        for k in range(6):
            p[DATA + 40 + 4 * k] = r[8 + k]
            p[S + 4 * k] = r[14 + k]
        for k in range(128):
            p[OUT + 4 * k] = 0xDEADBEEF
        want = []
        for k in range(32):
            want += [(OUT + 16 * k, r[186 + k]), (OUT + 16 * k + 4, r[20 + k]),
                     (OUT + 16 * k + 8, r[116 + k]), (OUT + 16 * k + 12, r[148 + k])]
        want += [(S + 4 * k, r[180 + k]) for k in range(6)]
        return p, want

    both = pathlib.Path(f"{PHSRC_DUMP.name} + {PHSRC_EXTRA_DUMP.name}")
    ok, rows = replay(name, work, native, layout, name, recs, both, blocks, phsrc_key)
    srecs = [tuple(r[:8]) + tuple(r[20:52]) + tuple(r[52:84]) + tuple(r[84:116]) + tuple(r[186:218]) for r in recs]
    cov = source_coverage(gt, srecs)
    rows.append("  source paths taken by the recorded samples: " + ", ".join(f"{k} {v}" for k, v in cov.items()))
    pc = {}
    for r in recs:
        for k, v in phase_model(r[8:186])[1].items():
            pc[k] = pc.get(k, 0) + v
    rows.append("  phase paths taken: " + ", ".join(f"{k} {v}" for k, v in pc.items()))
    return ok, rows


# -- the audio path after the source: mix (kernel 6) ---------------------------------------------

AUDIO_WORDS = 448


def audio_records(dumps=None):
    recs = []
    for dump in dumps or (AUDIO_DUMP, AUDIO_EXTRA_DUMP):
        raw = dump.read_bytes()[4 * 257:]
        recs += [struct.unpack_from(f"<{AUDIO_WORDS}I", raw, 4 * AUDIO_WORDS * k)
                 for k in range(len(raw) // (4 * AUDIO_WORDS))]
    return recs


def audio_key(r):
    return ("nasal" if r[232] else "plain") + f", N={r[316]}"


def check_mix(work, native):
    """Replays blocks recorded from the C voice (voice_test --dump-audio) through vx_mix: the source
    kernel's per-sample src, ph, wn, sf in; cb and xb (the mix, after the nasal pair), fyb (the
    fricative) and the 9 state words out, bit for bit."""
    IN, CB, XB, FY, ST = DATA + 0x100, DATA + 0x308, DATA + 0x408, DATA + 0x508, DATA + 0x600

    def layout(r):
        p = {DATA: IN, DATA + 4: CB, DATA + 8: XB, DATA + 12: FY, DATA + 16: ST}
        # +5 ta, voiced_g, breath_open, breath_closed, asp_g, +10 oq, +11 af, fg, fb, fc, +15 nasal_on, +16 n0..n5
        for i, w in enumerate((r[218], r[220], r[221], r[222], r[223], r[3], r[224],
                               r[225], r[226], r[227], r[232]) + tuple(r[233:239])):
            p[DATA + 20 + 4 * i] = w
        for k in range(32):
            p[IN + 16 * k], p[IN + 16 * k + 4] = r[186 + k], r[20 + k]          # src, ph
            p[IN + 16 * k + 8], p[IN + 16 * k + 12] = r[116 + k], r[148 + k]    # wn, sf
            p[CB + 4 * k] = p[XB + 4 * k] = p[FY + 4 * k] = 0xDEADBEEF
        st_in = (r[219],) + tuple(r[228:232]) + tuple(r[239:243])
        for k in range(9):
            p[ST + 4 * k] = st_in[k]
        want = [(CB + 4 * k, r[243 + k]) for k in range(32)] + [(XB + 4 * k, r[243 + k]) for k in range(32)]
        want += [(FY + 4 * k, r[275 + k]) for k in range(32)]
        st_out = (r[307],) + tuple(r[308:312]) + (tuple(r[312:316]) if r[232] else tuple(r[239:243]))
        want += [(ST + 4 * k, st_out[k]) for k in range(9)]
        return p, want

    recs = audio_records()
    both = pathlib.Path(f"{AUDIO_DUMP.name} + {AUDIO_EXTRA_DUMP.name}")
    ok, rows = replay("vx_mix", work, native, layout, "vx_mix", recs, both, [(DATA, bytes(0x800))], audio_key)
    rows.append(f"  paths: {sum(1 for r in recs if r[232])} blocks with the nasal pair, "
                f"{sum(1 for r in recs if not r[232])} without")
    return ok, rows


def check_out(work, native):
    """Replays the same blocks through vx_out: cascade output, cascade input and fricative in; the
    block's float32 output and the high band's 4 state words out, bit for bit."""
    CB, XB, FY, OUT, HS, KT = DATA + 0x100, DATA + 0x200, DATA + 0x300, DATA + 0x400, DATA + 0x500, DATA + 0x580
    ktab = [struct.unpack("<I", struct.pack("<f", float(k)))[0] for k in range(33)]

    def layout(r):
        p = {DATA: CB, DATA + 4: XB, DATA + 8: FY, DATA + 12: OUT, DATA + 16: HS, DATA + 56: KT}
        for i, w in enumerate(r[399:402] + r[406:412]):          # hbc0..2, hg0, dhg, og0, dog, env0, denv
            p[DATA + 20 + 4 * i] = w
        for k in range(32):
            p[CB + 4 * k], p[XB + 4 * k], p[FY + 4 * k] = r[357 + k], r[243 + k], r[275 + k]
            p[OUT + 4 * k] = 0xDEADBEEF
        for k in range(33):
            p[KT + 4 * k] = ktab[k]
        for k in range(4):
            p[HS + 4 * k] = r[402 + k]
        want = [(OUT + 4 * k, r[412 + k]) for k in range(32)] + [(HS + 4 * k, r[444 + k]) for k in range(4)]
        return p, want

    recs = audio_records()
    both = pathlib.Path(f"{AUDIO_DUMP.name} + {AUDIO_EXTRA_DUMP.name}")
    return replay("vx_out", work, native, layout, "vx_out", recs, both, [(DATA, bytes(0x800))],
                  lambda r: "block")


# -- one voice block's audio: vx_audio + the four kernels (kernel 8) -------------------------------

AUDIO_PARTS = ["vx_audio", "vx_phsrc_fast", "vx_mix", "vx_cascade_fast", "vx_out"]


def assemble_parts(parts, work, name="vx_audio_all"):
    """Several kernel files assembled as one object (the first file first, at CODE_SW)."""
    src = work / f"{name}.asm"
    src.write_text("\n".join((ASM / f"{p}.asm").read_text(encoding="utf-8") for p in parts) + "\n",
                   encoding="utf-8")
    m3.m1._wsl, m3.m1._wsl_path, m3.m1.SELAS = native_selas, rel, "selas"
    CUR["work"] = work
    be, offs = m3._selas(src, work)
    be = patch_dp(be, offs, pathlib.Path(src).read_text(encoding="utf-8"))
    code = sharc_object.load_bytes(be)
    if CODE_SW + (len(code) + 1) // 2 > RETURN_SW:
        raise SystemExit(f"{name}: {len(code)} bytes of code reach the harness's return address")
    return code, offs


# vx_audio's memory in the harness (byte offsets from DATA); the stack (I7) grows down from STACK
AU = {"V": 0x000, "P": 0x010, "X": 0x060, "C": 0x0C0, "O": 0x0E0, "S": 0x120, "Z": 0x180, "SRC": 0x2A0,
      "CB": 0x4A8, "XB": 0x530, "FY": 0x5B8, "OUT": 0x640, "MST": 0x6C0, "HS": 0x6E4, "CREC": 0x700,
      "KT": 0x7A0, "GT": 0x830, "DTB": 0xC40}
AU_STACK = DATA + 0x10F0


def audio_layout(r, key_reset=True):
    """One recorded block -> (pokes, wants) for vx_audio: every kernel's parameters, inputs and state."""
    A = {k: DATA + v for k, v in AU.items()}
    p = {A["V"]: A["P"], A["V"] + 4: A["X"], A["V"] + 8: A["C"], A["V"] + 12: A["O"]}
    P, X, C, O, S = A["P"], A["X"], A["C"], A["O"], A["S"]
    for k in range(8):
        p[P + 4 * k] = r[k]
    p.update({P + 32: A["GT"], P + 36: A["DTB"], P + 64: S, P + 68: A["SRC"], P + 72: 32, P + 76: A["Z"]})
    for k in range(6):
        p[P + 40 + 4 * k] = r[8 + k]
        p[S + 4 * k] = r[14 + k]
    if key_reset:
        p[S + 44] = 0xFFFFFFFF                       # S+11: a new note's key (stage 5 does this)
    p.update({X: A["SRC"], X + 4: A["CB"], X + 8: A["XB"], X + 12: A["FY"], X + 16: A["MST"]})
    for i, w in enumerate((r[218], r[220], r[221], r[222], r[223], r[3], r[224],
                           r[225], r[226], r[227], r[232]) + tuple(r[233:239])):
        p[X + 20 + 4 * i] = w
    st_in = (r[219],) + tuple(r[228:232]) + tuple(r[239:243])
    for k in range(9):
        p[A["MST"] + 4 * k] = st_in[k]
    n = r[316]
    p.update({C: n, C + 4: A["CREC"], C + 8: A["CB"], C + 12: 32, C + 16: A["KT"]})
    for i in range(n):
        for j in range(3):
            p[A["CREC"] + 32 * i + 4 * j] = r[317 + 3 * i + j]
            p[A["CREC"] + 32 * i + 12 + 4 * j] = r[332 + 3 * i + j]
        p[A["CREC"] + 32 * i + 24], p[A["CREC"] + 32 * i + 28] = r[347 + 2 * i], r[348 + 2 * i]
    p.update({O: A["CB"], O + 4: A["XB"], O + 8: A["FY"], O + 12: A["OUT"], O + 16: A["HS"], O + 56: A["KT"]})
    for i, w in enumerate(r[399:402] + r[406:412]):
        p[O + 20 + 4 * i] = w
    for k in range(4):
        p[A["HS"] + 4 * k] = r[402 + k]
    for k in range(32):
        p[A["OUT"] + 4 * k] = 0xDEADBEEF
    want = [(A["OUT"] + 4 * k, r[412 + k]) for k in range(32)]
    want += [(S + 4 * k, r[180 + k]) for k in range(6)]
    st_out = (r[307],) + tuple(r[308:312]) + (tuple(r[312:316]) if r[232] else tuple(r[239:243]))
    want += [(A["MST"] + 4 * k, st_out[k]) for k in range(9)]
    for i in range(n):
        want += [(A["CREC"] + 32 * i + 24, r[389 + 2 * i]), (A["CREC"] + 32 * i + 28, r[390 + 2 * i])]
    want += [(A["HS"] + 4 * k, r[444 + k]) for k in range(4)]
    return p, want


def audio_blocks(gt):
    import numpy as np
    g = np.array(gt, dtype=np.uint32).view(np.float32)
    dtab = (g[1:] - g[:-1]).astype(np.float32).view(np.uint32).tolist()
    ktab = [struct.unpack("<I", struct.pack("<f", float(k)))[0] for k in range(33)]
    return [(DATA, bytes(0x1100)), (DATA + AU["GT"], struct.pack("<257I", *gt)),
            (DATA + AU["DTB"], struct.pack("<256I", *dtab)), (DATA + AU["KT"], struct.pack("<33I", *ktab))]


def check_audio(work, native):
    """Replays the recorded blocks through vx_audio (vx_phsrc_fast, vx_mix, vx_cascade_fast, vx_out
    assembled together): the block's 32 float32 outputs and every state word, bit for bit."""
    gt = list(struct.unpack_from("<257I", AUDIO_DUMP.read_bytes(), 0))
    if list(struct.unpack_from("<257I", AUDIO_EXTRA_DUMP.read_bytes(), 0)) != gt:
        raise SystemExit("audio dumps: a different glottal table")
    recs = audio_records()
    built = assemble_parts(AUDIO_PARTS, work)
    both = pathlib.Path(f"{AUDIO_DUMP.name} + {AUDIO_EXTRA_DUMP.name}")
    ok, rows = replay("vx_audio", work, native, audio_layout, "vx_audio (+ phsrc_fast, mix, cascade_fast, out)",
                      recs, both, audio_blocks(gt), audio_key, regs={"R4": DATA, "I7": AU_STACK},
                      built=built, max_steps=60_000)
    s_rows = []
    p_ok, p_rows = parts_static(AUDIO_PARTS)
    ok = ok and p_ok
    rows += s_rows + p_rows
    return ok, rows


# -- the fast exact division (vx_fdiv.asm: vx_fd, used by vx_phsrc_fast) ----------------------

def fdiv_pairs():
    """Operand pairs, fixed: 100,000 uniform in [1e-3, 1e4], 100,000 with random significands (every
    bit pattern near 1), and an edge grid (1, 2, 1.5, the largest and smallest significands, 3, 7,
    1/3). -> list of (a_bits, b_bits)."""
    import numpy as np
    rng = np.random.default_rng(20261212)
    a = rng.uniform(1e-3, 1e4, 100000).astype(np.float32)
    b = rng.uniform(1e-3, 1e4, 100000).astype(np.float32)
    sig = (rng.integers(0x800000, 0x1000000, (2, 100000)) | (127 << 23)).astype(np.uint32).view(np.float32)
    edge = np.array([1, 2, 1.5, 3, 7, 1 / 3], dtype=np.float32).view(np.uint32).tolist() + [0x3FFFFFFF, 0x3F800001, 0x3F7FFFFF]
    pairs = list(zip(a.view(np.uint32).tolist(), b.view(np.uint32).tolist()))
    pairs += list(zip(sig[0].view(np.uint32).tolist(), sig[1].view(np.uint32).tolist()))
    pairs += [(x, y) for x in edge for y in edge]
    return pairs


def check_fdiv(work, native):
    import numpy as np
    pairs = fdiv_pairs()
    want = (np.array([p[0] for p in pairs], dtype=np.uint32).view(np.float32)
            / np.array([p[1] for p in pairs], dtype=np.uint32).view(np.float32)).astype(np.float32).view(np.uint32).tolist()
    code, offs = assemble("vx_fdiv", work)
    CH = 10000
    IN, OUT = DATA + 0x100, DATA + 0x100 + 8 * CH
    mem = image(code, [(DATA, bytes(0x100 + 12 * CH))])
    rows = [f"vx_fdiv: {len(code)} bytes, {len(offs)} instructions; {len(pairs)} operand pairs against IEEE float32 division"]
    s_ok, s_rows = static_checks(code, offs, "vx_fdiv")
    rows += s_rows
    npy = 300
    p = {DATA: npy, DATA + 4: IN, DATA + 8: OUT}
    for k in range(npy):
        p[IN + 8 * k], p[IN + 8 * k + 4] = pairs[k]
    run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=p)
    run = run.fresh_call(CODE_SW, regs={"R4": DATA}, return_address=RETURN_SW)
    res = run.run(200_000)
    got = words(run.state, OUT, npy)
    bad = sum(g != w for g, w in zip(got, want[:npy])) + (res.final_pc_sw != RETURN_SW)
    kept = fixed_kept(run.state)
    rows.append(f"  Python runner: {npy} divisions, {bad} differ; {res.instructions} instructions "
                f"({res.instructions / npy:.0f} a division with the loop)")
    rows.append("  MODE1, M and L pins kept: " + ("yes" if not kept else "NO: " + ", ".join(kept)))
    ok = bad == 0 and s_ok and not kept
    if native:
        from tools.sharc_dev import sharc_transpile_run as nr
        state = sr.make_state(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        nbad, steps, first = 0, 0, None
        for c0 in range(0, len(pairs), CH):
            chunk = pairs[c0:c0 + CH]
            core.poke(DATA, len(chunk).to_bytes(4, "little"), 4)
            core.poke(DATA + 4, IN.to_bytes(4, "little"), 4)
            core.poke(DATA + 8, OUT.to_bytes(4, "little"), 4)
            for k, (x, y) in enumerate(chunk):
                core.poke(IN + 8 * k, x.to_bytes(4, "little"), 4)
                core.poke(IN + 8 * k + 4, y.to_bytes(4, "little"), 4)
            core.fresh_call(CODE_SW, RETURN_SW)
            core.set_reg(st.UREG_CODES["R4"], st.Const(DATA))
            steps += core.run(2_000_000)
            got = [core.peek(OUT + 4 * k, 4) for k in range(len(chunk))]
            for k, g in enumerate(got):
                if g != want[c0 + k]:
                    nbad += 1
                    first = c0 + k if first is None else first
        rows.append(f"  native engine: {len(pairs)} divisions, {nbad} differ"
                    + (f" (first: pair {first})" if first is not None else "")
                    + f"; {steps / len(pairs):.1f} instructions a division with the loop")
        ok = ok and nbad == 0
    return ok, rows


DMATH_IN = DUMPS / "dmath_in_261212-145439.bin"       # tools/vox_asm/make_dmath_vectors.py
DMATH_OUT = DUMPS / "dmath_out_261212-145439.bin"     # dmath_ref.exe (C build 261212-145028's vox_kernels.c)
DMATH_TABLES = ROOT / "engine" / "c" / "build" / "261212-145028" / "vox_tables.h"
DMATH_NAMES = ["recip", "sqrt", "exp", "log2", "cos", "sincos"]


def dmath_tests():
    import struct as _s
    raw, out = DMATH_IN.read_bytes(), DMATH_OUT.read_bytes()
    tests, at, ot = [], 0, 0
    while at < len(raw):
        fn, n = _s.unpack_from("<ii", raw, at)
        at += 8
        xs = list(_s.unpack_from(f"<{2 * n}I", raw, at))
        at += 8 * n
        m = n * (2 if fn == 5 else 1)
        ys = list(_s.unpack_from(f"<{2 * m}I", out, ot))
        ot += 8 * m
        tests.append((fn, n, xs, ys))
    return tests


def cos_table_words():
    import re as _re, struct as _s
    t = DMATH_TABLES.read_text(encoding="utf-8")
    body = t[t.index("VX_COS_TAB[1025] = {"):]
    body = body[body.index("{") + 1:body.index("};")]
    vals = [float(v.rstrip("f")) for v in _re.findall(r"[-0-9.eE+]+f", body)]
    assert len(vals) == 1025
    return list(_s.unpack(f"<{len(vals)}I", _s.pack(f"<{len(vals)}f", *vals)))


def check_dmath(work, native):
    """Kernel 9: the control step's double maths (engine/asm/vx_dmath.asm) vs the C's own routines."""
    code, offs = assemble("vx_dmath", work)
    tests = dmath_tests()
    tab = cos_table_words()
    rows = [f"vx_dmath: {len(code)} bytes, {len(offs)} instructions; {sum(t[1] for t in tests)} inputs, "
            f"results from the C (dmath_ref, vox_kernels.c of build 261212-145028)"]
    s_ok, s_rows = static_checks(code, offs, "vx_dmath")
    rows += s_rows
    CH = 2000
    TAB, IN = DATA + 0x100, DATA + 0x100 + 4 * 1028
    OUT = IN + 8 * CH
    mem = image(code, [(DATA, bytes(0x100 + 4 * 1028 + 8 * CH + 16 * CH))])
    ok = s_ok
    # Python runner: the first 40 inputs of each function
    for fn, n, xs, ys in tests:
        k = min(n, 40)
        p = {DATA: fn, DATA + 4: k, DATA + 8: IN, DATA + 12: OUT, DATA + 16: TAB}
        for i, w in enumerate(tab):
            p[TAB + 4 * i] = w
        for i in range(2 * k):
            p[IN + 4 * i] = xs[i]
        run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=p)
        run = run.fresh_call(CODE_SW, regs={"R4": DATA}, return_address=RETURN_SW)
        res = run.run(500_000)
        per = 4 if fn == 5 else 2
        got = words(run.state, OUT, per * k)
        bad = sum(got[per * i:per * i + per] != ys[per * i:per * i + per] for i in range(k)) + (res.final_pc_sw != RETURN_SW)
        kept = fixed_kept(run.state)
        rows.append(f"  Python runner, {DMATH_NAMES[fn]}: {k} inputs, {bad} differ; ~{res.instructions / k:.0f} "
                    f"instructions each with the loop" + ("" if not kept else "; pins NOT kept: " + ", ".join(kept)))
        ok = ok and bad == 0 and not kept
    if native:
        from tools.sharc_dev import sharc_transpile_run as nr
        state = sr.make_state(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        for i, w in enumerate(tab):
            core.poke(TAB + 4 * i, w.to_bytes(4, "little"), 4)
        for fn, n, xs, ys in tests:
            per = 4 if fn == 5 else 2
            nbad, steps, first = 0, 0, None
            for c0 in range(0, n, CH):
                k = min(CH, n - c0)
                for at, v in ((DATA, fn), (DATA + 4, k), (DATA + 8, IN), (DATA + 12, OUT), (DATA + 16, TAB)):
                    core.poke(at, v.to_bytes(4, "little"), 4)
                for i in range(2 * k):
                    core.poke(IN + 4 * i, xs[2 * c0 + i].to_bytes(4, "little"), 4)
                core.fresh_call(CODE_SW, RETURN_SW)
                core.set_reg(st.UREG_CODES["R4"], st.Const(DATA))
                steps += core.run(20_000_000)
                if core.pc() != RETURN_SW:
                    nbad += k
                    first = c0 if first is None else first
                    continue
                for i in range(k):
                    g = [core.peek(OUT + 4 * (per * i + j), 4) for j in range(per)]
                    if g != ys[per * (c0 + i):per * (c0 + i) + per]:
                        nbad += 1
                        first = c0 + i if first is None else first
            rows.append(f"  native engine, {DMATH_NAMES[fn]}: {n} inputs, {nbad} differ"
                        + (f" (first: input {first})" if first is not None else "")
                        + f"; {steps / n:.1f} instructions each with the loop")
            ok = ok and nbad == 0
    return ok, rows


# -- kernel 10: the control step's resonator maths (vx_ctlres.asm, on kernel 9's vx_dmath.asm) ----------------

# voice_test --dump-ctlres (vx_dump_kind 5), C build 261212-150933: every call in every 37th sounding block of the
# 28 frozen cases (at most 4000 blocks), and in every block of the 11 extra cases
# (cases: ctlres_extra_cases_261212-150956.txt, a copy of audio_extra_cases_261212-150038.txt)
CTLRES_DUMP = DUMPS / "ctlres_261212-150956.bin"
CTLRES_EXTRA_DUMP = DUMPS / "ctlres_extra_261212-150956.bin"
CTLRES_PARTS = ["vx_ctlres", "vx_dmath"]
CTLRES_NAMES = ["reso", "all_coefs", "fric", "cascade_level", "hb_bp", "hb_level"]
CR = {"P": 0x000, "IN": 0x040, "CO": 0x0C0, "HBC": 0x140, "OUT": 0x180, "S": 0x280, "TAB": 0x400}


def ctlres_records():
    """-> [(kind, in words, out words)] (doubles as two 32-bit words, low first)."""
    recs = []
    for path in (CTLRES_DUMP, CTLRES_EXTRA_DUMP):
        raw, at = path.read_bytes(), 0
        while at < len(raw):
            kind, ni, no = struct.unpack_from("<3i", raw, at)
            at += 12
            w = struct.unpack_from(f"<{2 * (ni + no)}I", raw, at)
            at += 8 * (ni + no)
            recs.append((kind, w[:2 * ni], w[2 * ni:]))
    return recs


def _d(w, i):
    return struct.unpack("<d", struct.pack("<2I", w[2 * i], w[2 * i + 1]))[0]


def ctlres_layout(r):
    kind, wi, wo = r
    A = {k: DATA + v for k, v in CR.items()}
    p = {A["P"]: kind, A["P"] + 4: A["IN"], A["P"] + 8: A["OUT"], A["P"] + 12: A["S"], A["P"] + 16: A["TAB"],
         A["P"] + 20: A["HBC"], A["P"] + 24: A["CO"], A["P"] + 28: 0}
    for k in range(60):
        p[A["OUT"] + 4 * k] = 0xDEADBEEF
    want = []

    def put(at, words):
        for k, w in enumerate(words):
            p[at + 4 * k] = w

    if kind == 0:                                   # f, bw -> a b c (through I5 = OUT), r
        put(A["IN"], wi)
        p[A["P"] + 24] = A["OUT"]                   # I5: where vx_reso_l writes a, b, c
        want = [(A["OUT"] + 4 * k, wo[k]) for k in range(8)]
    elif kind == 1:                                 # fs[5] B[3] bwmul resbw nasl fem | nres (int)
        n = int(_d(wi, 12))
        put(A["IN"], wi[:24])
        p[A["IN"] + 96] = n
        co, rest = wo[:6 * n], wo[6 * n:]
        want = [(A["OUT"] + 4 * k, co[k]) for k in range(6 * n)]
        want += [(A["OUT"] + 4 * (30 + k), rest[k]) for k in range(8)]          # f_top, f1b1, b1mul
        want += [(A["OUT"] + 4 * (38 + k), rest[8 + k]) for k in range(4 * n)]  # fb
    elif kind == 2:
        put(A["IN"], wi)
        want = [(A["OUT"] + 4 * k, wo[k]) for k in range(6)]
    else:
        if kind == 4:                               # f, hbc[3]
            put(A["IN"], wi[:2])
            put(A["HBC"], wi[2:8])
        else:
            n = int(_d(wi, 0))
            p[A["P"] + 28] = n
            if kind == 3:                           # n, f, co[n][3]
                put(A["IN"], wi[2:4])
                put(A["CO"], wi[4:])
            else:                                   # n, f_top, hbc[3], co[n][3]
                put(A["IN"], wi[2:4])
                put(A["HBC"], wi[4:10])
                put(A["CO"], wi[10:])
        want = [(A["OUT"], wo[0]), (A["OUT"] + 4, wo[1])]
    return p, want


def ctlres_key(r):
    kind, wi, _ = r
    n = int(_d(wi, 12)) if kind == 1 else int(_d(wi, 0)) if kind in (3, 5) else None
    return CTLRES_NAMES[kind] + ("" if n is None else f" n={n}")


def ctlres_coverage(recs):
    """Which of the C's branches the recorded calls take."""
    import math
    c = {"reso f clamped (f > 0.45 SR)": 0, "all_coefs fem > 0": 0, "hb_level fx = 0.4 SR": 0,
         "hb_level fx = f_top": 0, "a < 0 in a level": 0}
    quad = set()
    for kind, wi, wo in recs:
        if kind == 0 and _d(wi, 0) > 0.45 * 48000:
            c["reso f clamped (f > 0.45 SR)"] += 1
        if kind == 1 and _d(wi, 11) > 0.0:
            c["all_coefs fem > 0"] += 1
        if kind in (3, 4, 5):
            f = _d(wi, 0 if kind == 4 else 1)
            if kind == 5:
                c["hb_level fx = 0.4 SR" if 0.4 * 48000 < f else "hb_level fx = f_top"] += 1
                f = min(0.4 * 48000, f)
            quad.add(int(2.0 * math.pi * f * (1.0 / 48000) * (2.0 / math.pi) + 0.5) & 3)
        if kind in (3, 5):
            n, o = int(_d(wi, 0)), (2 if kind == 3 else 5)
            if any(_d(wi, o + 3 * i) < 0 for i in range(n)):
                c["a < 0 in a level"] += 1
    return "  coverage: " + ", ".join(f"{k} {v}" for k, v in c.items()) + f"; sin/cos quarter turns {sorted(quad)}"


def check_ctlres(work, native):
    """Kernel 10: every recorded resonator-maths call through vx_ctlres (+ vx_dmath), bit for bit."""
    recs = ctlres_records()
    first, rest, seen = [], [], {}
    for r in recs:                                  # the Python runner's calls: the first 7 of each kind
        if seen.get(r[0], 0) < 7:
            seen[r[0]] = seen.get(r[0], 0) + 1
            first.append(r)
        else:
            rest.append(r)
    recs = first + rest
    built = assemble_parts(CTLRES_PARTS, work, "vx_ctlres_all")
    both = pathlib.Path(f"{CTLRES_DUMP.name} + {CTLRES_EXTRA_DUMP.name}")
    tab = cos_table_words()
    blocks = [(DATA, bytes(0x1500)), (DATA + CR["TAB"], struct.pack(f"<{len(tab)}I", *tab))]
    ok, rows = replay("vx_ctlres", work, native, ctlres_layout, "vx_ctlres (+ vx_dmath)", recs, both, blocks,
                      ctlres_key, built=built, max_steps=60_000)
    p_ok, p_rows = parts_static(CTLRES_PARTS)
    ok = ok and p_ok
    rows += p_rows
    rows.append(ctlres_coverage(recs))
    return ok, rows


# -- kernel 12: the formant targets (vx_formants.asm, on vx_dmath.asm), 2026-12-13 ---------------------------------

FORMANTS_DUMPS = [DUMPS / "formants_261213-121007.bin",          # voice_test --dump-formants: 28 frozen cases, every 37th
                  DUMPS / "formants_extra_261213-121007.bin",    # every block of formants_extra_cases_261213-121007.txt
                  DUMPS / "formants_knobs_261213-121007.bin"]    # every block of ctlstep_knobs_cases_261213-120939.txt
FORMANTS_BUILD = ROOT / "engine" / "c" / "build" / "261213-120943"   # the C build that recorded them
FORMANTS_PARTS = ["vx_formants", "vx_dmath"]
FM = {"P": 0x000, "IN": 0x040, "OUT": 0x080, "S": 0x100, "GRID": 0x200, "SLOT": 0x600}
FM_FIELDS = [("pr", None), ("d.size", 0), ("d.strk_mul", 0), ("F", 0), ("F", 1), ("F", 2), ("vowl_now", 0),
             ("d.open_a", 0), ("t", 0), ("d.open_t", 0), ("d.wndr", 0), ("d.human", 0), ("wnd", 0), ("wnd", 1),
             ("wnd", 2), ("d.fem", 0), ("f0_now", 0), ("d.whsp", 0), ("vibn", 0), ("d.nasl", 0), ("d.fmul", 0),
             ("d.fmul", 1), ("d.fmul", 2)]                       # the order of dump kind 7's record 0 (vox_voice.h)


def record_slot_offsets():
    """{field name: word offset in the L1 slot} from tools/vox_asm/vox_record_layout.py (WORK, then NOTE)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("vox_record_layout", ROOT / "tools" / "vox_asm" / "vox_record_layout.py")
    lay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lay)
    out, tot = lay.layout()
    offs = {}
    for cls, base in (("WORK", 0), ("NOTE", tot["WORK"])):
        for name, fmt, n, at, w, note in out[cls]:
            offs[name] = base + at
    return offs, tot["WORK"] + tot["NOTE"]


def fem_grid_words(build=FORMANTS_BUILD):
    import re
    text = (build / "vox_tables.h").read_text(encoding="utf-8")
    vals = [float(x.strip().rstrip("f")) for x in
            re.search(r"VX_FEM_GRID\[243\] = \{([^}]+)\}", text).group(1).split(",") if x.strip()]
    return [struct.unpack("<I", struct.pack("<f", v))[0] for v in vals]


def formants_records():
    recs = []
    for path in FORMANTS_DUMPS:
        raw, at = path.read_bytes(), 0
        while at < len(raw):
            kind, ni, no = struct.unpack_from("<3i", raw, at)
            at += 12
            w = struct.unpack_from(f"<{2 * (ni + no)}I", raw, at)
            at += 8 * (ni + no)
            recs.append((kind, w[:2 * ni], w[2 * ni:]))
    return recs


def formants_layout_fn():
    offs, slot_words = record_slot_offsets()
    A = {k: DATA + v for k, v in FM.items()}
    fill = {A["SLOT"] + 4 * k: 0xDEADBEEF for k in range(slot_words)}    # any field the kernel must not read

    def layout(r):
        kind, wi, wo = r
        p = dict(fill)
        p.update({A["P"]: kind, A["P"] + 4: A["SLOT"], A["P"] + 8: A["OUT"], A["P"] + 12: A["S"],
                  A["P"] + 16: A["GRID"], A["P"] + 24: A["IN"]})
        for k in range(10):
            p[A["OUT"] + 4 * k] = 0xDEADBEEF
        for k in range(24):
            p[A["S"] + 4 * k] = 0xDEADBEEF
        if kind == 0:
            p[A["P"] + 20] = int(_d(wi, 0))
            for i, (name, j) in enumerate(FM_FIELDS[1:], 1):
                at = A["SLOT"] + 4 * (offs[name] + 2 * j)
                p[at], p[at + 4] = wi[2 * i], wi[2 * i + 1]
            want = [(A["OUT"] + 4 * k, wo[k]) for k in range(10)]
        else:
            p[A["P"] + 20] = 0
            for k in range(4):
                p[A["IN"] + 4 * k] = wi[k]
            want = [(A["OUT"], wo[0]), (A["OUT"] + 4, wo[1])]
        return p, want
    return layout


def formants_key(r):
    kind, wi, _ = r
    if kind == 1:
        return "vowel_gain"
    tags = [n for n, i in (("vowl", 6), ("open", 7), ("wndr", 10), ("fem", 15)) if _d(wi, i) != (0.5 if i == 6 else 0.0)]
    return "formants" + ("" if int(_d(wi, 0)) else " pr0") + ("".join(" " + t for t in tags))


def formants_coverage(recs):
    c = {"vv < 0": 0, "vv > 0": 0, "open": 0, "wndr": 0, "fem": 0, "pitch_rules 0": 0, "vz < 1 (whsp or pr 0)": 0,
         "m > 0": 0, "vz == 1": 0, "vz == 1 and f1 < 1.15 f0": 0, "grid x clamped": 0, "grid y clamped": 0,
         "vowel_gain clamped": 0}
    import math
    for kind, wi, wo in recs:
        if kind == 1:
            f1, f2 = _d(wi, 0), _d(wi, 1)
            db = -0.6 * (6.72 * math.log2(f1 / 500) - 2.68 * math.log2(f2 / 1500))
            c["vowel_gain clamped"] += abs(db) > 8
            continue
        d = [_d(wi, i) for i in range(23)]
        pr, size, strk, F0, F1, F2, vowl, oa, t, ot, wndr, hum, w0, w1, w2, fem, f0, whsp = d[:18]
        c["vv < 0"] += vowl < 0.5
        c["vv > 0"] += vowl > 0.5
        c["open"] += oa != 0
        c["wndr"] += wndr != 0
        c["fem"] += fem > 0
        c["pitch_rules 0"] += pr == 0
        vz = 1.0 - whsp if pr else 0.0
        c["vz < 1 (whsp or pr 0)"] += vz < 1
        c["m > 0"] += min(0.6, max(0.0, (f0 - 350) / 700)) * (vz if vz < 1 else 1) > 0
        c["vz == 1"] += vz == 1
        c["vz == 1 and f1 < 1.15 f0"] += vz == 1 and F0 * size * strk < 1.15 * f0
        if fem > 0:
            s = size * strk
            x = (math.log2(max(F0 * s / s, 1)) - 7.965784284662087) / (9.731319031025064 - 7.965784284662087) * 8
            y = (math.log2(max(F1 * s / s, 1)) - 9.451211111832329) / (11.287712379549449 - 9.451211111832329) * 8
            c["grid x clamped"] += not 0 < x < 7.9999
            c["grid y clamped"] += not 0 < y < 7.9999
    return "  coverage (rough, before vowl/open/wndr): " + ", ".join(f"{k} {v}" for k, v in c.items())


def check_formants(work, native):
    """Kernel 12: every recorded vx_voice_formants and vowel_gain call through vx_formants (+ vx_dmath), bit for
    bit; the voice's fields are read from a slot laid out by vox_record_layout.py, every other word garbage."""
    recs = formants_records()
    first, rest, seen = [], [], {}
    for r in recs:                                  # the Python runner's calls: a few of each kind of call
        key = formants_key(r)
        if seen.get(key, 0) < 3:
            seen[key] = seen.get(key, 0) + 1
            first.append(r)
        else:
            rest.append(r)
    recs = first + rest
    built = assemble_parts(FORMANTS_PARTS, work, "vx_formants_all")
    grid = fem_grid_words()
    blocks = [(DATA, bytes(0x1200)), (DATA + FM["GRID"], struct.pack("<243I", *grid))]
    label = pathlib.Path(" + ".join(p.name for p in FORMANTS_DUMPS))
    ok, rows = replay("vx_formants", work, native, formants_layout_fn(), "vx_formants (+ vx_dmath)", recs, label,
                      blocks, formants_key, built=built, max_steps=60_000)
    p_ok, p_rows = parts_static(FORMANTS_PARTS)
    ok = ok and p_ok
    rows += p_rows
    rows.append(formants_coverage(recs))
    return ok, rows


# -- kernel 11: the high-note guard and harmonic evening (vx_guard.asm, on kernels 12, 10b and 9), 2026-12-13 --------

GUARD_DUMPS = [DUMPS / "guard_261215-103637.bin",                # voice_test --dump-guard: 28 frozen cases, every 37th
               DUMPS / "guard_extra_261215-103637.bin",          # every 5th block of formants_extra_cases_261213-121007.txt
               DUMPS / "guard_knobs_261215-103637.bin"]          # every 5th block of ctlstep_knobs_cases_261213-120939.txt
GUARD_PARTS = ["vx_guard", "vx_formants", "vx_ctlres_fast", "vx_dmath"]
GD = {"P": 0x000, "CO": 0x040, "X": 0x100, "TAB": 0x400, "GRID": 0x1500, "SLOT": 0x1A00}
GD_X_WORDS = 176                    # 116 + the breath look's term memo (speed pass 2, 2026-12-15)


def record_dump(path):
    """Dump kinds 8 and up: 'VXRk', WORK, NOTE, 0, then records of int32 tag, int32 extra, 15 doubles, the record
    (WORK, NOTE) before and after. -> [(tag, extra, co words (30), before (W+N words), after (W+N words))]"""
    raw = path.read_bytes()
    magic, nw, nn, _ = struct.unpack_from("<4I", raw, 0)
    offs, slot_words = record_slot_offsets()
    if nw + nn != slot_words:
        raise SystemExit(f"{path.name}: record of {nw}+{nn} words, the layout has {slot_words}")
    size, at, out = 8 + 120 + 8 * slot_words, 16, []
    while at < len(raw):
        tag, extra = struct.unpack_from("<2i", raw, at)
        co = struct.unpack_from("<30I", raw, at + 8)
        before = struct.unpack_from(f"<{slot_words}I", raw, at + 128)
        after = struct.unpack_from(f"<{slot_words}I", raw, at + 128 + 4 * slot_words)
        out.append((tag, extra, co, before, after))
        at += size
    return out


def asm_word_ranges():
    """The slot words the C does not have (kernel 5b's S, kernel 10b's cache): never compared."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("vox_record_layout", ROOT / "tools" / "vox_asm" / "vox_record_layout.py")
    lay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lay)
    out, tot = lay.layout()
    return [range(at, at + w) for name, fmt, n, at, w, note in out["WORK"] if name.startswith("asm_")]


def guard_layout_fn():
    offs, slot_words = record_slot_offsets()
    A = {k: DATA + v for k, v in GD.items()}
    skip = set().union(*asm_word_ranges())
    cache0 = offs["asm_ctl_cache"]

    def layout(r):
        tag, extra, co, before, after = r
        p = {A["P"]: tag, A["P"] + 4: A["SLOT"], A["P"] + 8: A["X"], A["P"] + 12: A["TAB"], A["P"] + 16: A["GRID"],
             A["P"] + 20: A["CO"], A["P"] + 24: extra}
        for k in range(30):
            p[A["CO"] + 4 * k] = co[k] if tag == 0 else 0xDEADBEEF
        for k in range(GD_X_WORDS):
            p[A["X"] + 4 * k] = 0xDEADBEEF
        for k, w in enumerate(before):
            p[A["SLOT"] + 4 * k] = w
        for k in range(48):                         # kernel 10b's scratch: garbage; its cache: reset (0xFFFFFFFF)
            p[A["SLOT"] + 4 * (cache0 + k)] = 0xDEADBEEF
        want = [(A["SLOT"] + 4 * k, after[k]) for k in range(slot_words) if k not in skip]
        return p, want
    return layout


def guard_key(r):
    tag, extra = r[0], r[1]
    return f"hi_guard n={extra}" if tag == 0 else f"harm_even vowel={extra}"


def check_guard(work, native):
    """Kernel 11: every recorded hi_guard and harm_even call through vx_guard (+ kernels 12, 10b, 9), bit for bit: the
    whole voice record after the call (WORK and NOTE, every word but the assembly's own), from the record before it."""
    recs = []
    for path in GUARD_DUMPS:
        recs += record_dump(path)
    offs, _ = record_slot_offsets()
    first, rest, seen = [], [], {}
    for r in recs:                                  # the Python runner's calls: a few of each kind, looked or not
        f0 = struct.unpack("<d", struct.pack("<2I", *r[3][offs["f0_now"]:offs["f0_now"] + 2]))[0]
        key = (r[0], r[1], f0 > 350, r[3][offs["hg_n"]] % 4)
        if seen.get(key, 0) < 2:
            seen[key] = seen.get(key, 0) + 1
            first.append(r)
        else:
            rest.append(r)
    recs = first + rest
    built = assemble_parts(GUARD_PARTS, work, "vx_guard_all")
    tab, grid = cos_table_words(), fem_grid_words()
    blocks = [(DATA, bytes(0x2600)), (DATA + GD["TAB"], struct.pack(f"<{len(tab)}I", *tab)),
              (DATA + GD["GRID"], struct.pack("<243I", *grid))]
    label = pathlib.Path(" + ".join(p.name for p in GUARD_DUMPS))
    ok, rows = replay("vx_guard", work, native, guard_layout_fn(), "vx_guard (+ vx_formants, vx_ctlres_fast, vx_dmath)",
                      recs, label, blocks, guard_key, built=built, max_steps=200_000)
    p_ok, p_rows = parts_static(GUARD_PARTS)
    ok = ok and p_ok
    rows += p_rows
    return ok, rows


# -- kernel 13: the control step (vx_control.asm, on kernels 11, 12, 10b and 9), 2026-12-13 -------------------------

CONTROL_DUMPS = [DUMPS / "control_261215-103637.bin",            # voice_test --dump-control: 28 frozen cases, every 37th
                 DUMPS / "control_extra_261215-103637.bin",      # every 5th block of formants_extra_cases_261213-121007.txt
                 DUMPS / "control_knobs_261215-103637.bin"]      # every 5th block of ctlstep_knobs_cases_261213-120939.txt
CONTROL_PARTS = ["vx_control", "vx_guard", "vx_formants", "vx_ctlres_fast", "vx_dmath"]
CT = {"P": 0x000, "KN": 0x040, "OUT": 0x100, "WIN": 0x200, "SCAN": 0x400, "X": 0x800, "Y": 0xC00, "TAB": 0x1000,
      "GRID": 0x2200, "SLOT": 0x2800}
CT_Y_WORDS, CT_X_WORDS = 256, 176   # X: 116 + the term memo (speed pass 2, 2026-12-15); Y moved 0xA00 -> 0xC00


def control_dump(path):
    """Dump kind 9 -> [(first, ncoef, knobs (24 words), scan (192), segw (102), before, after, out (36))]"""
    raw = path.read_bytes()
    magic, nw, nn, nsg = struct.unpack_from("<4I", raw, 0)
    offs, slot_words = record_slot_offsets()
    if magic != 0x39525856 or nw + nn != slot_words:
        raise SystemExit(f"{path.name}: not kind 9 or record of {nw}+{nn} words, the layout has {slot_words}")
    at, out = 16, []
    size = 8 + 96 + 768 + 4 * nsg + 8 * slot_words + 144
    while at < len(raw):
        first, ncoef = struct.unpack_from("<2i", raw, at)
        w = struct.unpack_from(f"<{24 + 192 + nsg + 2 * slot_words + 36}I", raw, at + 8)
        kn, scan, segw = w[:24], w[24:216], w[216:216 + nsg]
        b = w[216 + nsg:216 + nsg + slot_words]
        a = w[216 + nsg + slot_words:216 + nsg + 2 * slot_words]
        o = w[216 + nsg + 2 * slot_words:]
        out.append((first, ncoef, kn, scan, segw, b, a, o))
        at += size
    return out


CONTROL_WARM = [False]                 # --warm: the assembly's own words (caches, memo) carry from call to call


def control_layout_fn():
    offs, slot_words = record_slot_offsets()
    A = {k: DATA + v for k, v in CT.items()}
    skip = set().union(*asm_word_ranges())
    cache0, scan_w = offs["asm_ctl_cache"], offs["scan_tab"]
    calls = [0]

    def layout(r):
        first, ncoef, kn, scan, segw, before, after, o = r
        p = {A["P"]: A["SLOT"], A["P"] + 4: A["Y"], A["P"] + 8: A["TAB"], A["P"] + 12: A["GRID"], A["P"] + 16: A["KN"],
             A["P"] + 20: A["WIN"], A["P"] + 24: first, A["P"] + 28: A["OUT"], A["P"] + 32: A["X"]}
        for k, w in enumerate(kn):
            p[A["KN"] + 4 * k] = w
        for k, w in enumerate(scan):
            p[A["SCAN"] + 4 * k] = w
        for k, w in enumerate(segw):
            p[A["WIN"] + 4 * k] = w
        for k in range(36):
            p[A["OUT"] + 4 * k] = 0xDEADBEEF
        for k in range(CT_X_WORDS):
            p[A["X"] + 4 * k] = 0xDEADBEEF
        for k in range(CT_Y_WORDS):
            p[A["Y"] + 4 * k] = 0xDEADBEEF
        warm = CONTROL_WARM[0] and calls[0] > 0
        calls[0] += 1
        for k, w in enumerate(before):
            if not (warm and k in skip):            # warm: caches and memo stay as the last call left them; a hit
                p[A["SLOT"] + 4 * k] = w            # gives the same bits only if its key really decides its result
        for k in range(48):                         # kernel 10b's scratch: garbage; its cache: reset (0xFFFFFFFF)
            p[A["SLOT"] + 4 * (cache0 + k)] = 0xDEADBEEF
        p[A["SLOT"] + 4 * scan_w] = A["SCAN"]       # the bank's scan table (a DDR address on the chip)
        want = [(A["SLOT"] + 4 * k, after[k] if k != scan_w else A["SCAN"]) for k in range(slot_words) if k not in skip]
        want += [(A["OUT"] + 4 * k, o[k]) for k in range(36)]
        return p, want
    return layout


def control_key(r):
    first, ncoef, kn, scan, segw, b, a, o = r
    offs, _ = record_slot_offsets()
    flags = []
    if a[offs["loops"]] != b[offs["loops"]]:
        flags.append("wrap")
    if a[offs["si"]] != b[offs["si"]]:
        flags.append("next seg")
    if a[offs["done"]] and not b[offs["done"]]:
        flags.append("done")
    elif a[offs["fading"]]:
        flags.append("fading")
    if b[offs["d.robo_hold"]]:
        flags.append("robo")
    if struct.unpack("<d", struct.pack("<2I", *b[offs["scan_now"]:offs["scan_now"] + 2]))[0] > 0:
        flags.append("scan")
    return " ".join(flags) or "plain"


def check_control(work, native):
    """Kernel 13: every recorded control() call through vx_control (+ kernels 11, 12, 10b, 9), bit for bit: the whole
    voice record after the call (WORK and NOTE, every word but the assembly's own) and the outputs (inc, jit, shim,
    nw[5][3]), from the record before it, the knob values, the segment window and the bank's scan table."""
    recs = []
    for path in CONTROL_DUMPS:
        recs += control_dump(path)
    first, rest, seen = [], [], {}
    for r in recs:                                  # the Python runner's calls: a few of each kind first
        key = control_key(r)
        if seen.get(key, 0) < 3:
            seen[key] = seen.get(key, 0) + 1
            first.append(r)
        else:
            rest.append(r)
    recs = first + rest
    built = assemble_parts(CONTROL_PARTS, work, "vx_control_all")
    tab, grid = cos_table_words(), fem_grid_words()
    blocks = [(DATA, bytes(0x3400)), (DATA + CT["TAB"], struct.pack(f"<{len(tab)}I", *tab)),
              (DATA + CT["GRID"], struct.pack("<243I", *grid))]
    label = pathlib.Path(" + ".join(p.name for p in CONTROL_DUMPS))
    ok, rows = replay("vx_control", work, native, control_layout_fn(),
                      "vx_control (+ vx_guard, vx_formants, vx_ctlres_fast, vx_dmath)", recs, label, blocks, control_key,
                      built=built, max_steps=400_000)
    p_ok, p_rows = parts_static(CONTROL_PARTS)
    return ok and p_ok, rows + p_rows


# -- kernel 10b: the fast version (vx_ctlres_fast.asm, on vx_dmath.asm), with its per-voice cache -----------------

CTLRES_FAST_PARTS = ["vx_ctlres_fast", "vx_dmath"]
CRF_S = 0x1600                         # S, the voice's area (scratch + cache), past the cos table
CRF_WORDS = 208                        # 204 used
CRF_CACHE = (48, 204)                  # the cache words: stage 5 fills them with 0xFFFFFFFF at a voice's set-up


def ctlres_fast_layout(r, reset=False):
    """ctlres_layout with S moved to CRF_S; the cache is poked to 0xFFFFFFFF only when RESET (else it persists)."""
    p, want = ctlres_layout(r)
    p[DATA + CR["P"] + 12] = DATA + CRF_S
    if reset:
        for k in range(*CRF_CACHE):
            p[DATA + CRF_S + 4 * k] = 0xFFFFFFFF
    return p, want


def ctlres_fast_hits(recs):
    """The cache's outcome for every call, in order (a model of the kernel's keys) -> list of dicts."""
    slots, fric, hb, out, terms = {}, None, None, [], {}

    def reso(slot, f, bw):
        fk, bk = slots.get(slot, (None, None))
        slots[slot] = (f, bw)
        return "hit" if (fk, bk) == (f, bw) else "bw" if bk == bw else "miss"

    for kind, wi, wo in recs:
        o = {}
        if kind == 0:
            o["single"] = [reso(6, wi[0:2], wi[2:4])]     # the harness's own calls (slot 6), not the voice's
        elif kind == 1:
            n = int(_d(wi, 12))
            rest = wo[6 * n:]
            o["reso"] = [reso(i, tuple(wi[2 * i:2 * i + 2]), tuple(rest[8 + 4 * i + 2:8 + 4 * i + 4])) for i in range(n)]
        elif kind == 2:
            o["fric"] = "hit" if fric == wi else "miss"
            if fric != wi:
                f = struct.unpack("<2I", struct.pack("<d", _d(wi, 0) * _d(wi, 2) * _d(wi, 3)))
                o["reso"] = [reso(5, tuple(f), tuple(wi[2:4]))]
            fric = wi
        elif kind == 5:
            o["hb"] = "hit" if hb == wi[2:10] else "miss"
            if hb != wi[2:10]:
                terms = {}                          # a new angle clears every term's key
            hb = wi[2:10]
            n = int(_d(wi, 0))
            o["term"] = []
            for i in range(n):
                row = tuple(wi[10 + 6 * i:16 + 6 * i])
                o["term"].append("hit" if terms.get(i) == row else "miss")
                terms[i] = row
        out.append(o)
    return out


def ctlres_cost_rows(label, recs, steps, n_frozen):
    """Per kind mean instructions and mean instructions a voice block (kinds 1-5; blocks = fric_coefs calls)."""
    rows = []
    for fname, lo, hi in (("frozen", 0, n_frozen), ("extra", n_frozen, len(recs))):
        per, blocks, total = {}, 0, 0
        for r, n in zip(recs[lo:hi], steps[lo:hi]):
            per.setdefault(ctlres_key(r), []).append(n)
            blocks += r[0] == 2
            total += n if r[0] else 0
        rows.append(f"  {label}, {fname} file: {total / max(blocks, 1):.0f} instructions a voice block ({blocks} blocks); "
                    + ", ".join(f"{k} {sum(v) / len(v):.0f}" for k, v in sorted(per.items())))
    return rows, None


def check_ctlres_fast(work, native):
    """Kernel 10b: every recorded resonator-maths call through vx_ctlres_fast (+ vx_dmath), bit for bit: once with
    the cache kept across calls (hit and miss paths), once with it reset at every call (miss paths only)."""
    allrecs = ctlres_records()
    n_frozen = sum(1 for _ in ctlres_records_of(CTLRES_DUMP))
    first, seen = [], {}
    for r in allrecs:                               # the Python runner's calls: the first 7 of each kind
        if seen.get(r[0], 0) < 7:
            seen[r[0]] = seen.get(r[0], 0) + 1
            first.append(r)
    recs = first + allrecs                          # then every call in recorded order (the cache sees real order)
    built = assemble_parts(CTLRES_FAST_PARTS, work, "vx_ctlres_fast_all")
    both = pathlib.Path(f"{CTLRES_DUMP.name} + {CTLRES_EXTRA_DUMP.name}")
    tab = cos_table_words()
    blocks = [(DATA, bytes(0x1600)), (DATA + CR["TAB"], struct.pack(f"<{len(tab)}I", *tab)),
              (DATA + CRF_S, b"\xff" * (4 * CRF_WORDS))]
    steps = []
    ok, rows = replay("vx_ctlres_fast", work, native, ctlres_fast_layout, "vx_ctlres_fast (+ vx_dmath), cache kept",
                      recs, both, blocks, ctlres_key, built=built, max_steps=60_000, steps_out=steps)
    ok2, rows2 = replay("vx_ctlres_fast", work, native, lambda r: ctlres_fast_layout(r, True),
                        "vx_ctlres_fast (+ vx_dmath), cache reset every call", recs, both, blocks, ctlres_key,
                        built=built, max_steps=60_000)
    rows += rows2[1:]
    ok = ok and ok2
    p_ok, p_rows = parts_static(CTLRES_FAST_PARTS)
    ok = ok and p_ok
    rows += p_rows
    hits = ctlres_fast_hits(recs[len(first):])
    for fname, lo, hi in (("frozen", 0, n_frozen), ("extra", n_frozen, len(allrecs))):
        c = {}
        for o in hits[lo:hi]:
            for kname, v in o.items():
                for x in (v if isinstance(v, list) else [v]):
                    c[(kname, x)] = c.get((kname, x), 0) + 1

        def pc(kname, x):
            tot = sum(v for (a, _), v in c.items() if a == kname)
            return f"{100 * c.get((kname, x), 0) / max(tot, 1):.1f} %"
        rows.append(f"  cache, {fname} file: all_coefs/fric resonators: all hit {pc('reso', 'hit')}, bw only {pc('reso', 'bw')}, "
                    f"miss {pc('reso', 'miss')}; fric_coefs hit {pc('fric', 'hit')}; hb_level angle + 1/bp hit "
                    f"{pc('hb', 'hit')}, its product terms hit {pc('term', 'hit')}")
    if native and steps:
        rows += ctlres_cost_rows("fast, cache kept", recs[len(first):], steps[len(first):], n_frozen)[0]
        if "--ctlres-cost" in sys.argv:             # the plain kernel's counts, the same calls (slow: a third run)
            psteps = []
            pbuilt = assemble_parts(CTLRES_PARTS, work, "vx_ctlres_all")
            pblocks = [(DATA, bytes(0x1500)), (DATA + CR["TAB"], struct.pack(f"<{len(tab)}I", *tab))]
            okp, _ = replay("vx_ctlres", work, native, ctlres_layout, "vx_ctlres", allrecs, both, pblocks, ctlres_key,
                            built=pbuilt, max_steps=60_000, steps_out=psteps)
            rows += ctlres_cost_rows("plain", allrecs, psteps, n_frozen)[0]
            ok = ok and okp
    return ok, rows


def ctlres_records_of(path):
    raw, at = path.read_bytes(), 0
    while at < len(raw):
        kind, ni, no = struct.unpack_from("<3i", raw, at)
        at += 12 + 8 * (ni + no)
        yield kind


# -- record movement (stage 4, 2026-12-12): vx_rec (core copy) and vx_rec_mdma (chain + channel registers) --

REC_JOB = 0x2E7000                     # L1: the job block (84 words)
REC_L1 = (0x2E2000, 0x4000)            # L1 area the pieces may use (two slots fit here)
REC_DDR = (DATA, 0x8000)               # DDR area (the store)
REC_SRC, REC_DST = 0x310A7100, 0x310A7180      # MDMA1 source / destination channel (digikit's table)
REC_ALIAS = 0x28000000


def rec_cases():
    """Job lists: the voice-switch chain of the layout (write back WORK, fetch WORK+NOTE, fetch the segment
    window), a note-start write-back, and random lists. Sizes from tools/vox_asm/vox_record_layout.py."""
    import random
    sys.path.insert(0, str(ROOT / "tools" / "vox_asm"))
    import vox_record_layout as RL
    _, tot = RL.layout()
    W, N, C = tot["WORK"], tot["NOTE"], tot["COLD"]
    slot0, slot1 = REC_L1[0], REC_L1[0] + 0x1000
    stA, stB = REC_DDR[0], REC_DDR[0] + 0x2000                   # two voices' stores (6,024 B each)
    seg = lambda st: st + 4 * (W + N + C)
    cases = []
    for slot, win in ((slot0, 0), (slot1, 7), (slot0, 17)):
        cases.append((f"voice switch, window at segment {win}",
                      [(slot, stA, W), (stB, slot, W + N), (seg(stB) + 4 * 34 * win, slot + 4 * (W + N), 102)]))
    cases.append(("note start write-back (WORK+NOTE, then 2 x 10 segments through staging)",
                  [(slot1, stA, W + N), (slot0, seg(stA), 340), (slot0 + 1360, seg(stA) + 1360, 340)]))
    rnd = random.Random(261212)
    for k in range(16):
        pieces = []
        for _ in range(rnd.randint(1, 6)):
            n = rnd.choice([1, 2, 3, rnd.randint(4, 900)])
            ends = []
            for _ in range(2):
                lo, size = REC_L1 if rnd.random() < 0.5 else REC_DDR
                ends.append(lo + 4 * rnd.randrange(size // 4 - n))
            pieces.append((ends[0], ends[1], n))
        cases.append((f"random list {k}", pieces))
    return cases


def rec_job(pieces, poll=0):
    w = [len(pieces), 0, 0, 0, poll, 0] + [x for p in pieces for x in p]
    return w + [0] * (84 - len(w))


def rec_expect(init, pieces):
    m = dict(init)
    for s, d, n in pieces:
        for k in range(n):
            m[d + 4 * k] = m[s + 4 * k]
    return m


def rec_hwr_replay(read, init):
    """A small model of the HWR's descriptor-list mode for the two MDMA1 channels: from what vx_rec_mdma
    wrote (registers, descriptors) -> (memory after the copy, problems)."""
    bad = []
    core = lambda a: a - REC_ALIAS if REC_ALIAS <= a < REC_ALIAS + 0x400000 else a

    def chain(base, wnr):
        units, cfg, ptr = [], read(base + 8), read(base)
        if read(base + 0x30) != 3:
            bad.append(f"{base:#x} STAT not cleared with 3")
        if cfg & 0x37F7FF != 0x44221 | (2 * wnr):
            bad.append(f"{base:#x} kick CFG {cfg:#x}")
        for _ in range(8):
            nxt, addr, cfg, xcnt, xmod = (read(core(ptr) + 4 * i) for i in range(5))
            units.append((core(addr), cfg, xcnt, xmod))
            flow, nd, intr = (cfg >> 12) & 7, (cfg >> 16) & 7, (cfg >> 20) & 3
            if cfg & 0x7F3 != 0x221 | (2 * wnr):
                bad.append(f"{base:#x} unit CFG {cfg:#x} (EN, WNR, PSIZE/MSIZE 4 B)")
            if xmod != 4 or xcnt < 1:
                bad.append(f"{base:#x} unit XCNT {xcnt} XMOD {xmod}")
            if flow == 0:
                if intr != (1 if wnr else 0):
                    bad.append(f"{base:#x} last unit INT {intr}")
                return units
            if flow != 4 or nd != 4 or intr:
                bad.append(f"{base:#x} unit FLOW {flow} NDSIZE {nd} INT {intr}")
            ptr = nxt
        bad.append(f"{base:#x}: chain longer than 8 units")
        return units

    src, dst = chain(REC_SRC, 0), chain(REC_DST, 1)
    m = dict(init)
    if [u[2] for u in src] != [u[2] for u in dst]:
        bad.append("source and destination units differ in length")
    for (sa, _, n, _), (da, _, _, _) in zip(src, dst):
        for k in range(n):
            m[da + 4 * k] = m[sa + 4 * k]
    return m, bad, [(s[0], d[0], s[2]) for s, d in zip(src, dst)]


def check_rec(work, native):
    import random
    rows, ok = [], True
    rnd = random.Random(1212)
    addrs = [REC_L1[0] + 4 * k for k in range(REC_L1[1] // 4)] + [REC_DDR[0] + 4 * k for k in range(REC_DDR[1] // 4)]
    init = {a: rnd.getrandbits(32) for a in addrs}
    l1 = b"".join(init[REC_L1[0] + 4 * k].to_bytes(4, "little") for k in range(REC_L1[1] // 4))
    ddr = b"".join(init[REC_DDR[0] + 4 * k].to_bytes(4, "little") for k in range(REC_DDR[1] // 4))
    cases = rec_cases()
    pack = lambda w: b"".join(x.to_bytes(4, "little") for x in w)
    for name in ("vx_rec", "vx_rec_mdma"):
        code, offs = assemble(name, work)
        rows.append(f"{name}: {len(code)} bytes, {len(offs)} instructions")
        s_ok, s_rows = static_checks(code, offs, name)
        rows += s_rows
        ok &= s_ok
        nbad, nnat, steps, kept_bad = 0, 0, [], set()
        for label, pieces in cases:
            job = rec_job(pieces)
            mem = image(code, [(REC_ALIAS + REC_L1[0], l1), (REC_ALIAS + REC_JOB, pack(job)), (REC_DDR[0], ddr)])
            regs = {"R4": REC_JOB, "R8": 0}
            s, res = call(mem, regs, MODE1_RND32)
            kept_bad |= set(fixed_kept(s))
            steps.append(res.instructions)
            want = rec_expect(init, pieces)
            if res.final_pc_sw != RETURN_SW:
                rows.append(f"  {label}: did not return ({res.halt.reason})")
                nbad += 1
                continue
            rd = lambda a: words(s, a, 1)[0]
            if name == "vx_rec":
                got = {a: rd(a) for a in addrs}
                probs = []
            else:
                got, probs, units = rec_hwr_replay(rd, init)
                if units != [tuple(p) for p in pieces]:
                    probs.append(f"units {units[:2]}... differ from the job")
            diff = sum(got[a] != want[a] for a in addrs)
            if diff or probs:
                nbad += 1
                rows.append(f"  {label}: {diff} words differ; " + "; ".join(probs[:4]))
            if native:
                outs = addrs if name == "vx_rec" else (
                    [REC_JOB + 4 * k for k in range(84)] + [b + o for b in (REC_SRC, REC_DST) for o in (0, 8, 0x30)])
                gotn, nsteps, why = native_call(mem, regs, MODE1_RND32, {}, outs)
                if why != "returned" or any(gotn[a] != (got[a] if name == "vx_rec" else rd(a)) for a in outs):
                    nnat += 1
        if name == "vx_rec_mdma":            # known positive for the replay model: break the written chain
            label, pieces = cases[0]
            mem = image(code, [(REC_ALIAS + REC_L1[0], l1), (REC_ALIAS + REC_JOB, pack(rec_job(pieces))),
                               (REC_DDR[0], ddr)])
            s, _ = call(mem, {"R4": REC_JOB, "R8": 0}, MODE1_RND32)
            caught = []
            for at, flip in ((REC_JOB + 4 * (24 + 20 + 5 + 2), 0x100000), (REC_JOB + 4 * (24 + 10 + 3), 1),
                             (REC_JOB + 4 * (24 + 1), 4)):
                rd = lambda a, at=at, flip=flip: words(s, a, 1)[0] ^ (flip if a == at else 0)
                got, probs, _ = rec_hwr_replay(rd, init)
                caught.append(bool(probs) or any(got[a] != rec_expect(init, pieces)[a] for a in addrs))
            rows.append(f"  replay model's known positive (last INT dropped, a count off by one, a source moved): "
                        f"{sum(caught)}/3 caught")
            ok &= all(caught)
        what = "memory after the copy" if name == "vx_rec" else "memory after replaying the written chain (HWR model)"
        rows.append(f"  go: {len(cases) - nbad}/{len(cases)} job lists give the expected {what}; "
                    f"{min(steps)}-{max(steps)} instructions a call")
        if native:
            rows.append(f"  native engine: {len(cases) - nnat}/{len(cases)} calls agree word for word with the runner")
        rows.append("  MODE1, M and L pins kept: " + ("yes" if not kept_bad else "NO: " + ", ".join(sorted(kept_bad))))
        ok &= nbad == 0 and nnat == 0 and not kept_bad
        if name == "vx_rec_mdma":            # the wait: done, error, timeout
            wrows, wok = [], True
            for stat, limit, want_t, want_e in ((1, 50, 0, 0), (2, 50, 0, 1), (0, 50, 1, 0), (0x1000, 50, 1, 0)):
                job = rec_job([(REC_L1[0], REC_DDR[0], 1)], poll=limit)
                mem = image(code, [(REC_ALIAS + REC_JOB, pack(job)), (REC_DST + 0x30, stat.to_bytes(4, "little"))])
                s, res = call(mem, {"R4": REC_JOB, "R8": 1}, MODE1_RND32)
                t, e, last = (words(s, REC_JOB + 4 * k, 1)[0] for k in (1, 2, 3))
                cleared = words(s, REC_DST + 0x30, 1)[0]
                good = (res.final_pc_sw == RETURN_SW and t == want_t and e == want_e and last == stat
                        and cleared == (3 if stat & 3 else stat))
                if native:
                    gotn, _, why = native_call(mem, {"R4": REC_JOB, "R8": 1}, MODE1_RND32, {},
                                               [REC_JOB + 4, REC_JOB + 8, REC_JOB + 12, REC_DST + 0x30])
                    good &= why == "returned" and [gotn[REC_JOB + 4], gotn[REC_JOB + 8], gotn[REC_JOB + 12],
                                                   gotn[REC_DST + 0x30]] == [t, e, last, cleared]
                wrows.append(f"STAT {stat:#x}: {res.instructions} instr, timeouts {t} errors {e}" + ("" if good else " WRONG"))
                wok &= good
            rows.append("  wait: " + "; ".join(wrows))
            ok &= wok
    rows.append("  (the MDMA itself, its registers' addresses and bits, and a free channel are NOT checked here:"
                " digikit has no memory DMA; hardware probe)")
    return ok, rows


# -- kernel 14: the block set-up (vx_setup.asm, on kernels 8 (audio), 10b and 9), 2026-12-13 ------------------------

# voice_test --dump-setup (dump kind 10), C build 261213-183316 (layout v5): the same cases and "every n-th block" as the
# control recordings (format in engine/c/vox_voice.h; recorded by tools/vox_asm/record_setup.py)
SETUP_STAMP = "261215-103641"
SETUP_DUMPS = [DUMPS / f"setup_{SETUP_STAMP}.bin",            # 28 frozen cases, every 37th sounding voice block
               DUMPS / f"setup_extra_{SETUP_STAMP}.bin",      # every 5th block of formants_extra_cases (= audio extras)
               DUMPS / f"setup_knobs_{SETUP_STAMP}.bin"]      # every 5th block of ctlstep_knobs_cases_261213-120939.txt
SETUP_PARTS = ["vx_setup", "vx_audio", "vx_phsrc_fast", "vx_mix", "vx_cascade_fast", "vx_out", "vx_ctlres_fast",
               "vx_dmath"]
SU = {"SLOT": 0x2000, "Q": 0x3000, "OUTC": 0x3040, "PAR": 0x3100, "IN": 0x4000, "OUTV": 0x200000}
SU_E = 100


def setup_dump(path):
    """-> [(n, nasal, k (4 words), Wb, Wc, Nc, out (36), E (100), outf (32), Wa, Na)], all 32-bit words."""
    raw = path.read_bytes()
    magic, nw, nn, ne = struct.unpack_from("<4I", raw, 0)
    offs, slot_words = record_slot_offsets()
    if magic != 0x41525856 or nw + nn != slot_words or ne != SU_E:
        raise SystemExit(f"{path.name}: not a kind-10 recording of this layout ({nw}+{nn} words, layout {slot_words})")
    size = 2 + 4 + 3 * nw + 2 * nn + 36 + ne + 32
    a = struct.unpack_from(f"<{(len(raw) - 16) // 4}I", raw, 16)
    out = []
    for at in range(0, len(a) - size + 1, size):
        r = a[at:at + size]
        i = 6
        Wb, Wc, Nc = r[i:i + nw], r[i + nw:i + 2 * nw], r[i + 2 * nw:i + 2 * nw + nn]
        i += 2 * nw + nn
        o, E, of = r[i:i + 36], r[i + 36:i + 36 + ne], r[i + 36 + ne:i + 68 + ne]
        i += 68 + ne
        out.append((r[0], r[1], r[2:6], Wb, Wc, Nc, o, E, of, r[i:i + nw], r[i + nw:i + nw + nn]))
    return out


def setup_layout_fn():
    """-> layout(r, mode) giving (pokes, wants) for vx_setup_test: mode 0 (pre) on the record before control();
    modes 1-3 on the record after it (the set-up, + the audio, + the write-back). Layout v6 (2026-12-15): A, the
    voice's vx_audio area, is the slot's asm_A; the states are read and written in place (S = phase.., MST = tilt_y..,
    cascade rows = asm_crec<i> + ys<i>); only the buffers and tables (SRC CB XB FY OUT Z KT GT DTB) are shared."""
    offs, slot_words = record_slot_offsets()
    asm = set()
    for rg in asm_word_ranges():
        asm |= set(rg)
    G = {k: DATA + v for k, v in AU.items()}                  # the shared buffers and tables
    SLOT, Q, OUTC, PAR = (DATA + SU[k] for k in ("SLOT", "Q", "OUTC", "PAR"))
    AV = SLOT + 4 * offs["asm_A"]
    P, X, C, O = AV + 16, AV + 96, AV + 192, AV + 224         # A's word offsets 4, 24, 48, 56
    S, MST, CREC, HS = (SLOT + 4 * offs[k] for k in ("phase", "tilt_y", "asm_crec0", "hbs"))

    def layout(r, mode):
        n, nasal, kk, Wb, Wc, Nc, o, E, of, Wa, Na = r
        p = {PAR: mode, PAR + 4: SLOT, PAR + 8: Q, Q: OUTC, Q + 4: AV, Q + 8: kk[0], Q + 12: kk[1],
             Q + 16: kk[2], Q + 20: kk[3]}
        rec = (Wb if mode == 0 else Wc) + Nc
        for k in range(slot_words):
            p[SLOT + 4 * k] = rec[k]
        # A's fixed pointer words (stage 5 writes them at voice set-up)
        p.update({P + 32: G["GT"], P + 36: G["DTB"], P + 68: G["SRC"], P + 72: 32, P + 76: G["Z"]})
        p.update({X: G["SRC"], X + 4: G["CB"], X + 8: G["XB"], X + 12: G["FY"]})
        p.update({C + 8: G["CB"], C + 12: 32, C + 16: G["KT"]})
        p.update({O: G["CB"], O + 4: G["XB"], O + 8: G["FY"], O + 12: G["OUT"], O + 56: G["KT"]})
        if mode == 0:
            p[O + 48] = 0xDEADBEEF
            return p, [(O + 48, E[94])]
        for k in range(36):
            p[OUTC + 4 * k] = o[k]
        # every word the set-up writes poisoned: values, A's pointers into the slot, the cascade rows' co0 cst
        for w in range(4):
            p[AV + 4 * w] = 0xDEADBEEF
        for w in list(range(0, 8)) + list(range(10, 17)):
            p[P + 4 * w] = 0xDEADBEEF
        for w in range(4, 22):
            p[X + 4 * w] = 0xDEADBEEF
        p[C], p[C + 4] = 0xDEADBEEF, 0xDEADBEEF
        for w in range(4, 14):
            p[O + 4 * w] = 0xDEADBEEF
        p[O + 48] = E[94]                                     # env0, from vx_pre (checked in mode 0)
        for i in range(5):
            for j in range(6):
                p[CREC + 32 * i + 4 * j] = 0xDEADBEEF
        for k in range(32):
            p[G["OUT"] + 4 * k] = 0xDEADBEEF
        want = [(AV, P), (AV + 4, X), (AV + 8, C), (AV + 12, O)]
        want += [(P + 4 * w, E[w]) for w in range(8)] + [(P + 40 + 4 * w, E[8 + w]) for w in range(6)]
        want += [(P + 64, S), (C, n), (C + 4, CREC), (O + 16, HS), (X + 16, MST)]
        want += [(X + 20 + 4 * w, E[20 + w]) for w in range(17)]
        want += [(O + 20 + 4 * w, E[87 + w]) for w in range(9)]
        for i in range(n):
            want += [(CREC + 32 * i + 4 * j, E[47 + 8 * i + j]) for j in range(6)]
        if mode == 1:                                         # the states in place, before the audio
            want += [(S + 4 * w, E[14 + w]) for w in range(6)]
            want += [(MST + 4 * w, E[37 + w]) for w in range(9)]
            want += [(CREC + 32 * i + 24 + 4 * j, E[53 + 8 * i + j]) for i in range(n) for j in range(2)]
        if mode >= 2:
            want += [(G["OUT"] + 4 * k, of[k]) for k in range(32)]
        if mode == 3:
            after = Wa + Na
            want += [(SLOT + 4 * k, after[k]) for k in range(slot_words) if k not in asm]
        return p, want

    return layout


def setup_own_words():
    """The slot's words kernel 14 keeps from block to block (byte addresses): its memos (asm_smemo, asm_nmemo), A
    (asm_A: the note values and the slot pointers) and kernel 10b's hb_level part of its cache."""
    offs, _ = record_slot_offsets()
    SLOT = DATA + SU["SLOT"]
    own = set()
    for name, lo, hi in (("asm_smemo", 0, 10), ("asm_ctl_cache", 146, 204), ("asm_A", 0, 72), ("asm_nmemo", 0, 2)):
        own |= {SLOT + 4 * (offs[name] + k) for k in range(lo, hi)}
    own.discard(SLOT + 4 * (offs["asm_A"] + 56 + 12))          # O's env0: vx_pre's output, given by the harness here
    return own


def setup_blocks():
    gt = list(struct.unpack_from("<257I", AUDIO_DUMP.read_bytes(), 0))
    return audio_blocks(gt) + [(DATA + 0x2000, bytes(0x2200))]


def patched_rows(code, offs, parts):
    """Decodes every instruction the harness patched (@DP, @CVT, @CVTD) with digikit's decoder: the CVT ones must
    decode as the 64-bit ALU conversions. -> (ok, rows)"""
    src = "\n".join((ASM / f"{p}.asm").read_text(encoding="utf-8") for p in parts) + "\n"
    run = sr.Runner(image(code, []), CODE_SW)
    seen, bad = {}, []
    from tools.sharc_dev.sharc_core import compute_alu
    for k, line in dp_lines(src):
        ins = run._decode(CODE_SW + offs[k] // 2)
        f = ins.fields
        comp = (f.get("compute[22:16]", 0) << 16) | f.get("compute[15:0]", 0)
        cu, op = (comp >> 20) & 3, (comp >> 12) & 0xFF
        kind = "@CVTD" if "@CVTD" in line else "@CVT" if "@CVT" in line else "@DP"
        seen[kind] = seen.get(kind, 0) + 1
        h = compute_alu.ALU_OPS.get(op) if cu == 0 else None
        name = getattr(h, "__name__", "?")
        if kind != "@DP" and (ins.type_name != "2a" or name != {"@CVT": "alu_double_to_float32",
                                                                  "@CVTD": "alu_float32_to_double"}[kind]):
            bad.append(f"{kind} decodes as type {ins.type_name}, cu {cu} op {op:#x} ({name})")
    return not bad, [f"  patched: " + ", ".join(f"{v} {k}" for k, v in sorted(seen.items()))
                     + ("; every CVT decodes (digikit's decoder) as the 64-bit ALU conversion, single-function" if not bad else " -- FAIL: " + "; ".join(bad[:3]))]


def check_setup(work, native):
    """Kernel 14 (vx_setup.asm: vx_pre, vx_setup, vx_wback) on blocks recorded from the C voice (dump kind 10):
    mode 0 (vx_pre on the record before control()) gives env0; mode 3 (set-up, vx_audio, write-back on the record after
    control()) gives every value of the four audio kernels' parameter blocks, the block's 32 outputs and the whole
    voice record after the block (but the assembly's own words), bit for bit. Also mode 4 (1/x, the set-up's own
    reciprocal) on the recorded incf values and 200,000 random floats, and mode 5 (FN = CVT FX:Y) on edge and random
    doubles, against IEEE float32 with the C's flush-to-zero."""
    import numpy as np
    import random
    code, offs = assemble_parts(SETUP_PARTS, work, "vx_setup_all")
    layout = setup_layout_fn()
    mem = image(code, setup_blocks())
    recs = []
    for d in SETUP_DUMPS:
        recs += setup_dump(d)
    npy = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--python-calls=")), 10)
    rows = [f"vx_setup (+ vx_audio and its kernels, 10b, 9): {len(code)} bytes, {len(offs)} instructions; "
            f"{len(recs)} recorded blocks from " + " + ".join(d.name for d in SETUP_DUMPS)]
    s_ok, s_rows = static_checks(code, offs, None)
    p_ok, p_rows = parts_static(SETUP_PARTS)
    d_ok, d_rows = patched_rows(code, offs, SETUP_PARTS)
    rows += s_rows + p_rows + d_rows
    ok = s_ok and p_ok and d_ok
    regs = {"R4": DATA + SU["PAR"], "I7": AU_STACK}
    bad, kept_bad, steps = 0, set(), {0: [], 3: []}
    for r in recs[:npy]:
        for mode in (0, 3):
            p, want = layout(r, mode)
            run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=p)
            run = run.fresh_call(CODE_SW, regs=regs, return_address=RETURN_SW)
            res = run.run(200_000)
            got = [_dm_read(run.state, a, 4) for a, _ in want]
            got = [g.value if isinstance(g, st.Const) else None for g in got]
            steps[mode].append(res.instructions)
            bad += got != [w for _, w in want] or res.final_pc_sw != RETURN_SW
            kept_bad.update(fixed_kept(run.state))
    rows.append(f"  Python runner: {min(npy, len(recs))} blocks x (mode 0, mode 3), {bad} differ")
    rows.append("  MODE1, M and L pins kept: " + ("yes" if not kept_bad else "NO: " + ", ".join(sorted(kept_bad))))
    ok &= bad == 0 and not kept_bad
    # the reciprocal (mode 4) and the conversion (mode 5)
    incs = sorted({r[7][8] for r in recs})
    rnd = random.Random(14)
    fl = incs + [struct.unpack("<I", struct.pack("<f", x))[0] for x in (1.0, 2.0, 3.0, 0.5, 1e-3, 7.0, 1.5)]
    # 1/x is checked for normal x with a normal reciprocal, 2^-125 <= x < 2^125 (exponent fields 2..251); incf is
    # 1e-4..0.5. Outside that the RECIPS seed or the result leaves the normal range (not a set-up input).
    fl += [(rnd.randrange(2, 252) << 23) | rnd.randrange(1 << 23) for _ in range(200_000)]
    fl += [(e << 23) | m for e in (2, 100, 126, 127, 128, 150, 251) for m in (0, 1, 0x7FFFFF, 0x400000, 0x2AAAAB)]
    def recip_want(u):
        x = np.array([u], dtype=np.uint32).view(np.float32)
        with np.errstate(all="ignore"):
            y = (np.float32(1.0) / x).view(np.uint32)[0]
        return int(y) & 0x80000000 if (int(y) >> 23) & 0xFF == 0 else int(y)
    dbl = [1 / 3, 1.0, -2.5, 1e-40, -1e-40, 2.0 ** -126, 2.0 ** -126 - 2.0 ** -150, 2.0 ** -126 - 2.0 ** -152, 2.0 ** -149,
           1e39, -1e39, 3.4028234663852886e38, 3.4028235677973366e38, 0.0, -0.0, 1 + 2 ** -24, 1 + 3 * 2 ** -24,
           1 + 2 ** -24 + 2 ** -50, -(1 + 2 ** -24), 2.0 ** -100]
    dbl += [rnd.choice([rnd.uniform(-10, 10), rnd.uniform(0, 1), rnd.uniform(-1, 1) * 2.0 ** rnd.randint(-140, 130)])
            for _ in range(100_000)]
    def cvt_want(x):
        with np.errstate(all="ignore"):
            u = int(np.array([x], dtype=np.float64).astype(np.float32).view(np.uint32)[0])
        return u & 0x80000000 if (u >> 23) & 0xFF == 0 else u      # the C's FTZ: a denormal result is +-0
    for mode, ins, want, label in ((4, fl, [recip_want(u) for u in fl], "1/x"),
                                   (5, [w for x in dbl for w in struct.unpack("<2I", struct.pack("<d", x))],
                                    [cvt_want(x) for x in dbl], "CVT")):
        nval = len(want)
        IN, OV = DATA + SU["IN"], DATA + SU["OUTV"]
        m2 = image(code, setup_blocks() + [(IN, struct.pack(f"<{len(ins)}I", *ins)), (OV, bytes(4 * nval))])
        par = {DATA + SU["PAR"]: mode, DATA + SU["PAR"] + 12: nval, DATA + SU["PAR"] + 16: IN, DATA + SU["PAR"] + 20: OV}
        if native:
            from tools.sharc_dev import sharc_transpile_run as nr
            state = sr.make_state(m2, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED})
            core = nr.NativeCore(nr.pack_image(m2), str(NATIVE))
            nr.to_native(core, state)
            core.set_option(nr.OPT_RUNTIME_DECODE, 1)
            for at, v in par.items():
                core.poke(at, v.to_bytes(4, "little"), 4)
            core.fresh_call(CODE_SW, RETURN_SW)
            for rn, rv in regs.items():
                core.set_reg(st.UREG_CODES[rn], st.Const(rv))
            core.run(60 * nval + 1000)
            got = [int.from_bytes(core.peek(OV + 4 * k, 4), "little") if isinstance(core.peek(OV, 4), bytes)
                   else core.peek(OV + 4 * k, 4) for k in range(nval)]
            eng = "native engine"
        else:
            got, eng = None, ""
        # the Python runner on the first 300 values (it is slow)
        par_py = dict(par)
        par_py[DATA + SU["PAR"] + 12] = min(300, nval)
        run = sr.Runner(m2, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=par_py)
        run = run.fresh_call(CODE_SW, regs=regs, return_address=RETURN_SW)
        run.run(60 * 300 + 1000)
        gpy = words(run.state, OV, min(300, nval))
        # CVT: digikit flushes |x| in [2^-126 - 2^-150, 2^-126 - 2^-151) to 0, where the PC (FTZ, tininess after
        # rounding) rounds up to 2^-126. Reported apart; no set-up value comes near 1e-38 (silicon: unchecked).
        band = set(k for k in range(nval) if mode == 5 and 2.0 ** -126 - 2.0 ** -150 <= abs(dbl[k]) < 2.0 ** -126 - 2.0 ** -151)
        nb_py = sum(g != w for k, (g, w) in enumerate(zip(gpy, want)) if k not in band)
        diff = [k for k in range(nval) if got is not None and got[k] != want[k] and k not in band]
        band_d = [k for k in band if got is not None and got[k] != want[k]]
        text = f"  mode {mode} ({label}): Python runner {min(300, nval)} values, {nb_py} differ"
        if got is not None:
            text += f"; {eng} {nval} values, {len(diff)} differ"
            if diff:
                k = diff[0]
                text += f" (first: in {ins[k] if mode == 4 else dbl[k]!r}, got {got[k]:#x}, want {want[k]:#x})"
        if mode == 4:
            text += f" ({len(incs)} of them the recorded incf values)"
        if mode == 5:
            text += (f"; apart from that: {len(band)} value(s) in the band just below 2^-126, {len(band_d)} of them flushed"
                     f" by digikit where the PC gives 2^-126 (known, unreachable)")
        rows.append(text)
        ok &= nb_py == 0 and not diff
    if native:
        from tools.sharc_dev import sharc_transpile_run as nr
        state = sr.make_state(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        nbad, first, cnt = 0, None, {0: [], 3: [], "3c": []}
        cover = {"nasal": 0, "n=5": 0, "hbg_set=0": 0, "og_set=0": 0, "k<1": 0}
        own, saved = setup_own_words(), {}
        for i, r in enumerate(recs):
            for mode in (0, 3, "3c"):              # "3c": mode 3 with kernel 14's own words carried within the note
                p, want = layout(r, 3 if mode == "3c" else mode)
                if mode == "3c":
                    p.update(saved.get(tuple(r[5]), {}))
                for at, v in p.items():
                    core.poke(at, v.to_bytes(4, "little"), 4)
                core.fresh_call(CODE_SW, RETURN_SW)
                for rn, rv in regs.items():
                    core.set_reg(st.UREG_CODES[rn], st.Const(rv))
                cnt[mode].append(core.run(200_000))
                if [core.peek(a, 4) for a, _ in want] != [w for _, w in want] or core.pc() != RETURN_SW:
                    nbad += 1
                    first = (i, mode) if first is None else first
                if mode == "3c":
                    saved[tuple(r[5])] = {a: core.peek(a, 4) for a in own}
            cover["nasal"] += r[1]
            cover["n=5"] += r[0] == 5
        rows.append(f"  native engine: {len(recs)} blocks x (mode 0, mode 3 cold, mode 3 with its memos carried within the "
                    f"note), {nbad} differ"
                    + (f" (first: block {first[0]}, mode {first[1]})" if first is not None else "")
                    + f"; mode 0 {min(cnt[0])}-{max(cnt[0])} instructions, mode 3 (set-up + audio + write-back) cold "
                      f"{min(cnt[3])}-{max(cnt[3])}, carried {min(cnt['3c'])}-{max(cnt['3c'])}")
        rows.append("  coverage: " + ", ".join(f"{k} {v}" for k, v in cover.items() if k in ("nasal", "n=5")))
        ok &= nbad == 0
    return ok, rows


# -- kernel 15: one whole voice block (vx_voice.asm: kernels 14 pre, 13, 14 set-up, 8, 14 write-back), 2026-12-15 --------

VOICE_STAMP = "261215-152441"           # voice_test --dump-voice (kind 11), C build 261215-152340 (tools/vox_asm/record_voice.py)
VOICE_DUMPS = [DUMPS / f"voice_{VOICE_STAMP}.bin",             # 28 frozen cases, every 37th sounding voice block
               DUMPS / f"voice_extra_{VOICE_STAMP}.bin",       # every 5th block of formants_extra_cases_261213-121007.txt
               DUMPS / f"voice_knobs_{VOICE_STAMP}.bin"]       # every 5th block of ctlstep_knobs_cases_261213-120939.txt
VOICE_CHAINS = [DUMPS / f"voice_chain_extra_{VOICE_STAMP}.bin",  # every block (first 4000) of the formant extras
                DUMPS / f"voice_chain_W3_{VOICE_STAMP}.bin"]     # every block (first 8000) of W3 (16 voices)
VOICE_PARTS = ["vx_voice", "vx_control", "vx_guard", "vx_formants", "vx_setup", "vx_audio", "vx_phsrc_fast", "vx_mix",
               "vx_cascade_fast", "vx_out", "vx_ctlres_fast", "vx_dmath"]
# byte offsets from DATA: vx_audio's shared buffers (AU, 0..0x10F0, stack below 0x10F0), the slot and Q as kernel 14's
# harness; kernel 13's areas moved up past them
VO = {"SLOT": 0x2000, "Q": 0x3000, "OUTC": 0x3040, "PAR": 0x3200, "KN": 0x8040, "WIN": 0x8200, "SCAN": 0x8400,
      "X": 0x8800, "Y": 0x8C00, "TAB": 0x9000, "GRID": 0xA200}


def voice_dump(path):
    """Dump kind 11 -> [(first, ncoef, knobs (24), scan (192), segw, Nb, kind-10 tuple as setup_dump gives it)]"""
    raw = path.read_bytes()
    magic, nw, nn, nsg = struct.unpack_from("<4I", raw, 0)
    offs, slot_words = record_slot_offsets()
    if magic != 0x42525856 or nw + nn != slot_words:
        raise SystemExit(f"{path.name}: not a kind-11 recording of this layout ({nw}+{nn} words, layout {slot_words})")
    k10 = 2 + 4 + 3 * nw + 2 * nn + 36 + SU_E + 32
    size = 2 + 24 + 192 + nsg + nn + k10
    a = struct.unpack_from(f"<{(len(raw) - 16) // 4}I", raw, 16)
    out = []
    for at in range(0, len(a) - size + 1, size):
        r = a[at:at + size]
        i = 2 + 24 + 192 + nsg
        nb = r[i:i + nn]
        q = r[i + nn:]
        j = 6
        Wb, Wc, Nc = q[j:j + nw], q[j + nw:j + 2 * nw], q[j + 2 * nw:j + 2 * nw + nn]
        j += 2 * nw + nn
        o, E, of = q[j:j + 36], q[j + 36:j + 36 + SU_E], q[j + 36 + SU_E:j + 68 + SU_E]
        j += 68 + SU_E
        k = (q[0], q[1], q[2:6], Wb, Wc, Nc, o, E, of, q[j:j + nw], q[j + nw:j + nw + nn])
        out.append((r[0], r[1], r[2:26], r[26:218], r[218:218 + nsg], nb, k))
    return out


def voice_blocks():
    tab, grid = cos_table_words(), fem_grid_words()
    return setup_blocks() + [(DATA + 0x8000, bytes(0x2C00)),
                             (DATA + VO["TAB"], struct.pack(f"<{len(tab)}I", *tab)),
                             (DATA + VO["GRID"], struct.pack("<243I", *grid))]


def voice_layout_fn():
    """-> layout(r, slot=True) giving (pokes, wants) for vx_voice_test: the record before the block (WORK, NOTE), the
    knob values, segment window, scan table and k0 k1 in; the 32 outputs, control()'s outputs and the whole record after
    the block (every word but the assembly's own) out. slot=False leaves the slot as it is (a chained block)."""
    offs, slot_words = record_slot_offsets()
    asm = set()
    for rg in asm_word_ranges():
        asm |= set(rg)
    G = {k: DATA + v for k, v in AU.items()}
    A = {k: DATA + v for k, v in VO.items()}
    SLOT = A["SLOT"]
    AV = SLOT + 4 * offs["asm_A"]
    P, X, C, O = AV + 16, AV + 96, AV + 192, AV + 224
    cache0, scan_w = offs["asm_ctl_cache"], offs["scan_tab"]

    def layout(r, slot=True):
        first, ncoef, kn, scan, segw, nb, (n, nasal, kk, Wb, Wc, Nc, o, E, of, Wa, Na) = r
        p = {A["PAR"]: SLOT, A["PAR"] + 4: A["Q"], A["PAR"] + 8: A["Y"], A["PAR"] + 12: A["TAB"], A["PAR"] + 16: A["GRID"],
             A["Q"]: A["OUTC"], A["Q"] + 4: AV, A["Q"] + 8: kk[0], A["Q"] + 12: kk[1], A["Q"] + 16: kk[2],
             A["Q"] + 20: kk[3]}
        for k in range(CT_Y_WORDS):
            p[A["Y"] + 4 * k] = 0xDEADBEEF
        p.update({A["Y"]: A["KN"], A["Y"] + 4: A["WIN"], A["Y"] + 8: first, A["Y"] + 12: A["OUTC"], A["Y"] + 16: A["X"]})
        for k in range(CT_X_WORDS):
            p[A["X"] + 4 * k] = 0xDEADBEEF
        for k in range(36):
            p[A["OUTC"] + 4 * k] = 0xDEADBEEF
        for k, w in enumerate(kn):
            p[A["KN"] + 4 * k] = w
        for k, w in enumerate(scan):
            p[A["SCAN"] + 4 * k] = w
        for k, w in enumerate(segw):
            p[A["WIN"] + 4 * k] = w
        for k in range(32):
            p[G["OUT"] + 4 * k] = 0xDEADBEEF
        if slot:
            for k, w in enumerate(tuple(Wb) + tuple(nb)):
                p[SLOT + 4 * k] = w
            p[SLOT + 4 * scan_w] = A["SCAN"]                  # the bank's scan table (a DDR address on the chip)
            # A's fixed pointer words (stage 5 writes them at voice set-up)
            p.update({P + 32: G["GT"], P + 36: G["DTB"], P + 68: G["SRC"], P + 72: 32, P + 76: G["Z"]})
            p.update({X: G["SRC"], X + 4: G["CB"], X + 8: G["XB"], X + 12: G["FY"]})
            p.update({C + 8: G["CB"], C + 12: 32, C + 16: G["KT"]})
            p.update({O: G["CB"], O + 4: G["XB"], O + 8: G["FY"], O + 12: G["OUT"], O + 56: G["KT"]})
        for k in range(48):                                   # kernel 10b's scratch: garbage
            p[SLOT + 4 * (cache0 + k)] = 0xDEADBEEF
        after = tuple(Wa) + tuple(Na)
        want = [(G["OUT"] + 4 * k, of[k]) for k in range(32)]
        want += [(A["OUTC"] + 4 * k, o[k]) for k in range(36)]
        want += [(SLOT + 4 * k, after[k] if k != scan_w else A["SCAN"]) for k in range(slot_words) if k not in asm]
        return p, want
    return layout


def voice_carry_words():
    """The slot's assembly words a voice keeps from block to block that are memos or caches (keyed by their inputs'
    exact bits, so carrying them across unrecorded blocks of the same note is sound): kernel 10b's cache, kernels 13,
    11 and 14's memos, A. Not kernel 5b's asm_S (state of the running phase) and not 10b's scratch."""
    offs, _ = record_slot_offsets()
    SLOT = DATA + VO["SLOT"]
    out = set()
    for name, lo, hi in (("asm_ctl_cache", 48, 204), ("asm_memo", 0, 56), ("asm_gmemo", 0, 28), ("asm_smemo", 0, 10),
                         ("asm_A", 0, 72), ("asm_nmemo", 0, 2)):
        out |= {SLOT + 4 * (offs[name] + k) for k in range(lo, hi)}
    return out


# The C's voice_block (stage 5's part, not the block's): before render_audio it may step age_blocks, pbend, released,
# rel_si, rel_st, steal_left. A chained block takes these from its own recorded record before.
VOICE_WRAP = ["released", "rel_si", "age_blocks", "steal_left", "rel_st", "pbend"]


def voice_wrap_words():
    offs, _ = record_slot_offsets()
    out = set()
    for name in VOICE_WRAP:
        w = 2 if name in ("rel_st", "pbend") else 1                     # doubles: two words
        out |= set(range(offs[name], offs[name] + w))
    return sorted(out)


def voice_chains(recs):
    """Links recorded blocks (every block recorded) into voices: block j follows block i when j's record before equals
    i's record after on every word the C has but voice_block's (VOICE_WRAP). -> list of chains (lists of indices)."""
    offs, slot_words = record_slot_offsets()
    asm = set(voice_wrap_words())
    for rg in asm_word_ranges():
        asm |= set(rg)
    keep = [k for k in range(slot_words) if k not in asm]
    nxt_of, by_before = {}, {}
    for i, r in enumerate(recs):
        before = tuple(r[6][3]) + tuple(r[5])
        by_before.setdefault(tuple(before[k] for k in keep), []).append(i)
    starts = set(range(len(recs)))
    for i, r in enumerate(recs):
        after = tuple(r[6][9]) + tuple(r[6][10])
        cand = [j for j in by_before.get(tuple(after[k] for k in keep), []) if j > i]
        if cand:
            nxt_of[i] = cand[0]
            starts.discard(cand[0])
    chains, seen = [], set()
    for s in sorted(starts):
        c, i = [], s
        while i is not None and i not in seen:
            seen.add(i)
            c.append(i)
            i = nxt_of.get(i)
        chains.append(c)
    return chains


def voice_core(mem):
    from tools.sharc_dev import sharc_transpile_run as nr
    state = sr.make_state(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED})
    core = nr.NativeCore(nr.pack_image(mem), str(NATIVE))
    nr.to_native(core, state)
    core.set_option(nr.OPT_RUNTIME_DECODE, 1)
    return core


def voice_run(core, layout, r, slot=True, extra=None):
    """One block in the native engine -> (instructions, ok)."""
    p, want = layout(r, slot)
    p.update(extra or {})
    for at, val in p.items():
        core.poke(at, val.to_bytes(4, "little"), 4)
    core.fresh_call(CODE_SW, RETURN_SW)
    core.set_reg(st.UREG_CODES["R4"], st.Const(DATA + VO["PAR"]))
    core.set_reg(st.UREG_CODES["I7"], st.Const(AU_STACK))
    n = core.run(800_000)
    ok = all(core.peek(a, 4) == w for a, w in want) and core.pc() == RETURN_SW
    return n, ok


def voice_chain_run(core, layout, recs, chains, counts=None):
    """Runs every chain block after block on its own carried slot (the first block from its record, cold). -> (blocks,
    differ, first bad (chain, position) or None)."""
    offs, slot_words = record_slot_offsets()
    SLOT = DATA + VO["SLOT"]
    saved, nb, bad, first = {}, 0, 0, None
    wrap = voice_wrap_words()
    order = sorted((i, ci, pos) for ci, c in enumerate(chains) for pos, i in enumerate(c))
    for i, ci, pos in order:
        if pos > 0:
            sl = saved.pop(ci)
            before = tuple(recs[i][6][3]) + tuple(recs[i][5])
            for k in wrap:                                    # voice_block's words, as the C stepped them
                sl[k] = before[k]
            for k, w in enumerate(sl):
                core.poke(SLOT + 4 * k, w.to_bytes(4, "little"), 4)
        n, ok = voice_run(core, layout, recs[i], slot=pos == 0)
        if counts is not None:
            counts.append((ci, pos, n))
        nb += 1
        if not ok:
            bad += 1
            first = (ci, pos) if first is None else first
        if pos + 1 < len(chains[ci]):
            saved[ci] = [core.peek(SLOT + 4 * k, 4) for k in range(slot_words)]
    return nb, bad, first


def check_voice(work, native):
    """Kernel 15 (vx_voice.asm): whole voice blocks recorded from the C voice (dump kind 11) through vx_voice (kernels
    14, 13 with 11 12 10b 9, 8 with 5b 6 2b 7), bit for bit: the block's 32 outputs, control()'s outputs and the whole
    voice record after the block (every word but the assembly's own), from the record before it, the knob values, the
    segment window, the scan table and k0 k1. Sampled blocks run cold (every assembly word as at voice set-up) and with
    the memos and caches carried within the note; chained blocks (every block recorded) run voice by voice on their own
    carried slot, as on the chip."""
    code, offs_i = assemble_parts(VOICE_PARTS, work, "vx_voice_all")
    layout = voice_layout_fn()
    mem = image(code, voice_blocks())
    recs = []
    for d in VOICE_DUMPS:
        recs += voice_dump(d)
    rows = [f"vx_voice (kernels 14, 13, 11, 12, 10b, 9, 8, 5b, 6, 2b, 7): {len(code)} bytes, {len(offs_i)} instructions; "
            f"{len(recs)} recorded blocks from " + " + ".join(d.name for d in VOICE_DUMPS)]
    s_ok, s_rows = static_checks(code, offs_i, None)
    p_ok, p_rows = parts_static(VOICE_PARTS)
    d_ok, d_rows = patched_rows(code, offs_i, VOICE_PARTS)
    rows += s_rows + p_rows + d_rows
    ok = s_ok and p_ok and d_ok
    npy = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--python-calls=")), 3)
    bad, kept_bad, steps = 0, set(), []
    for r in recs[:npy]:
        p, want = layout(r)
        run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=p)
        run = run.fresh_call(CODE_SW, regs={"R4": DATA + VO["PAR"], "I7": AU_STACK}, return_address=RETURN_SW)
        res = run.run(800_000)
        got = [_dm_read(run.state, a, 4) for a, _ in want]
        got = [g.value if isinstance(g, st.Const) else None for g in got]
        steps.append(res.instructions)
        bad += got != [w for _, w in want] or res.final_pc_sw != RETURN_SW
        kept_bad.update(fixed_kept(run.state))
    rows.append(f"  Python runner: {min(npy, len(recs))} blocks, {bad} differ"
                + (f"; {min(steps)}-{max(steps)} instructions" if steps else ""))
    rows.append("  MODE1, M and L pins kept: " + ("yes" if not kept_bad else "NO: " + ", ".join(sorted(kept_bad))))
    ok &= bad == 0 and not kept_bad
    if native:
        core = voice_core(mem)
        carry, saved = voice_carry_words(), {}
        nbad, first, cnt = 0, None, {"cold": [], "carried": []}
        for i, r in enumerate(recs):
            nk = tuple(r[5])
            for mode in ("cold", "carried"):
                n, good = voice_run(core, layout, r, extra=saved.get(nk) if mode == "carried" else None)
                cnt[mode].append(n)
                if not good:
                    nbad += 1
                    first = (i, mode) if first is None else first
                if mode == "carried":
                    saved[nk] = {a: core.peek(a, 4) for a in carry}
        rows.append(f"  native engine, sampled: {len(recs)} blocks x (cold, memos carried within the note), {nbad} differ"
                    + (f" (first: block {first[0]}, {first[1]})" if first is not None else "")
                    + f"; cold {min(cnt['cold'])}-{max(cnt['cold'])} instructions (mean {sum(cnt['cold']) / len(recs):.0f}), "
                      f"carried {min(cnt['carried'])}-{max(cnt['carried'])} (mean {sum(cnt['carried']) / len(recs):.0f})")
        ok &= nbad == 0
        for d in VOICE_CHAINS:
            crecs = voice_dump(d)
            chains = voice_chains(crecs)
            counts = []
            nb, cbad, cfirst = voice_chain_run(core, layout, crecs, chains, counts)
            later = [n for ci, pos, n in counts if pos > 0]
            rows.append(f"  native engine, chained ({d.name}): {nb} blocks in {len(chains)} voice runs (longest "
                        f"{max(len(c) for c in chains)}), each run block after block on its own carried slot, {cbad} differ"
                        + (f" (first: run {cfirst[0]}, block {cfirst[1]})" if cfirst is not None else "")
                        + (f"; carried blocks {min(later)}-{max(later)} instructions (mean {sum(later) / len(later):.0f})"
                           if later else ""))
            ok &= cbad == 0 and nb == len(crecs)
    return ok, rows


# -- kernel 16: note start (vx_start.asm, on kernels 12, 10b and 9), stage 5.3, 2026-12-15 ----------------------------

FRAMES_DIR = ROOT / "tools" / "vox_asm" / "frames_261215-194223"     # tools/vox_asm/gen_frames.py; C build 261215-194103
START_DUMPS = sorted(FRAMES_DIR.glob("*_starts_c.bin"))             # voice_test --frames (dump kind 12)
START_PARTS = ["vx_start", "vx_formants", "vx_ctlres_fast", "vx_dmath"]
# byte offsets from DATA; vox_data.bin at VXD (DDR on the chip too)
ST = {"SLOT": 0x2000, "PAR": 0x3200, "Y": 0x3400, "TAB": 0x9000, "GRID": 0xA200, "FRAME": 0xC000, "STAGE": 0xE000,
      "VXD": 0x100000}
ST_Y_WORDS = 300
VXD_FILE = ROOT / "engine" / "c" / "build" / "261215-194103" / "vox_data.bin"
VXD_INDEX_AT, VXD_LANGS, VXD_SLOTS = 24, 7, 32


def start_dump(path):
    """Dump kind 12 -> [(head (45 words: frame vi seed noteword velword slot words 25..64), WORK+NOTE words, nseg,
    segments (20 x 34 words))]"""
    raw = path.read_bytes()
    magic, nw, nn, sw = struct.unpack_from("<4I", raw, 0)
    offs, slot_words = record_slot_offsets()
    if magic != 0x43525856 or nw + nn != slot_words or sw != 34:
        raise SystemExit(f"{path.name}: not a kind-12 recording of this layout")
    size = 45 + slot_words + 1 + 20 * 34
    a = struct.unpack_from(f"<{(len(raw) - 16) // 4}I", raw, 16)
    out = []
    for at in range(0, len(a) - size + 1, size):
        r = a[at:at + size]
        out.append((r[:45], r[45:45 + slot_words], r[45 + slot_words], r[46 + slot_words:]))
    return out


def start_layout_fn():
    """-> layout(r) giving (pokes, wants) for vx_start_test: the frame's words for the voice in, garbage everywhere
    else (slot, Y, staging list); every record word but asm_A and kernel 10b's area (a cache keyed by its inputs'
    bits, with scratch) out, scan_tab as the DDR address; the note's segments and the two zero ones after them out."""
    offs, slot_words = record_slot_offsets()
    A = {k: DATA + v for k, v in ST.items()}
    skip = set(range(offs["asm_A"], offs["asm_A"] + 72)) | set(range(offs["asm_ctl_cache"], offs["asm_ctl_cache"] + 204))
    scan_w = offs["scan_tab"]

    def layout(r):
        head, rec, nseg, segs = r
        frame, vi, seed, nword, vword = head[:5]
        sl = head[5:45]
        p = {A["PAR"]: A["SLOT"], A["PAR"] + 4: A["Y"], A["PAR"] + 8: A["TAB"], A["PAR"] + 12: A["GRID"],
             A["PAR"] + 16: A["FRAME"], A["PAR"] + 20: vi, A["PAR"] + 24: seed, A["PAR"] + 28: A["VXD"],
             A["PAR"] + 32: A["STAGE"]}
        for k in range(ST_Y_WORDS):
            p[A["Y"] + 4 * k] = 0xDEADBEEF
        for k in range(slot_words):
            if k not in skip:
                p[A["SLOT"] + 4 * k] = 0xDEADBEEF
        for k in range(48):                                   # kernel 10b's scratch: garbage
            p[A["SLOT"] + 4 * (offs["asm_ctl_cache"] + k)] = 0xDEADBEEF
        for k in range(22 * 34):
            p[A["STAGE"] + 4 * k] = 0xDEADBEEF
        fr = bytearray(2688)
        struct.pack_into("<H", fr, 2 + 2 * vi, nword)
        struct.pack_into("<H", fr, 52 + 2 * vi, vword)
        for s, w in enumerate(sl):
            struct.pack_into("<H", fr, 218 + 146 * vi + 2 * s, w)
        for k in range(2688 // 4):
            p[A["FRAME"] + 4 * k] = struct.unpack_from("<I", fr, 4 * k)[0]
        bank = min(max(sl[1] >> 8, 0), 15)
        lang = min(max(sl[0] >> 8, 0), VXD_LANGS - 1)
        scan = A["VXD"] + VXD_INDEX_AT + (bank * VXD_LANGS + lang) * VXD_SLOTS * 24
        rec = list(rec)
        rec[scan_w] = scan
        # the dump is packed after vx_frame_events, which releases the voice when the same frame also had its note-off
        # (kernel 17's step, not note start's): released, rel_si, rel_st as vx_voice_start leaves them
        rec[offs["released"]], rec[offs["rel_si"]] = 0, 0xFFFFFFFF
        rec[offs["rel_st"]], rec[offs["rel_st"] + 1] = 0, 0
        want = [(A["SLOT"] + 4 * k, rec[k]) for k in range(slot_words) if k not in skip]
        nwant = min(nseg + 2, 20)
        want += [(A["STAGE"] + 4 * k, segs[k]) for k in range(34 * nwant)]
        return p, want
    return layout


def start_blocks():
    tab, grid = cos_table_words(), fem_grid_words()
    return [(DATA, bytes(0x10000)), (DATA + ST["TAB"], struct.pack(f"<{len(tab)}I", *tab)),
            (DATA + ST["GRID"], struct.pack("<243I", *grid)), (DATA + ST["VXD"], VXD_FILE.read_bytes())]


def check_start(work, native):
    """Kernel 16 (vx_start.asm): note starts recorded from the C's frame mode (dump kind 12: the voice record and the
    note's segments right after vx_voice_start, for the note vx_frame_note made from the frame's words), bit for bit:
    every word of the record the C has, the assembly's own words as at voice set-up (0xFFFFFFFF), scan_tab as the
    bank's scan table's DDR address, and the segments in the staging list, from the frame's words alone."""
    code, offs_i = assemble_parts(START_PARTS, work, "vx_start_all")
    layout = start_layout_fn()
    mem = image(code, start_blocks())
    recs = []
    for d in START_DUMPS:
        recs += start_dump(d)
    rows = [f"vx_start (kernels 16, 12, 10b, 9): {len(code)} bytes, {len(offs_i)} instructions; {len(recs)} recorded "
            f"note starts from " + " + ".join(d.name for d in START_DUMPS) + f" ({FRAMES_DIR.name})"]
    s_ok, s_rows = static_checks(code, offs_i, None)
    p_ok, p_rows = parts_static(START_PARTS)
    d_ok, d_rows = patched_rows(code, offs_i, START_PARTS)
    rows += s_rows + p_rows + d_rows
    ok = s_ok and p_ok and d_ok
    npy = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--python-calls=")), 2)
    bad, kept_bad, steps = 0, set(), []
    for r in recs[:npy]:
        p, want = layout(r)
        run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=p)
        run = run.fresh_call(CODE_SW, regs={"R4": DATA + ST["PAR"]}, return_address=RETURN_SW)
        res = run.run(400_000)
        got = [_dm_read(run.state, a, 4) for a, _ in want]
        got = [g.value if isinstance(g, st.Const) else None for g in got]
        steps.append(res.instructions)
        bad += got != [w for _, w in want] or res.final_pc_sw != RETURN_SW
        kept_bad.update(fixed_kept(run.state))
    rows.append(f"  Python runner: {min(npy, len(recs))} note starts, {bad} differ"
                + (f"; {min(steps)}-{max(steps)} instructions" if steps else ""))
    rows.append("  MODE1, M and L pins kept: " + ("yes" if not kept_bad else "NO: " + ", ".join(sorted(kept_bad))))
    ok &= bad == 0 and not kept_bad
    if native:
        core = voice_core(mem)
        nbad, first, cnt, worst = 0, None, [], None
        offs, slot_words = record_slot_offsets()
        names = {}
        for name, (o, n) in ((nm, (offs[nm], 1)) for nm in offs):
            names[o] = name
        for i, r in enumerate(recs):
            p, want = layout(r)
            for at, val in p.items():
                core.poke(at, val.to_bytes(4, "little"), 4)
            core.fresh_call(CODE_SW, RETURN_SW)
            core.set_reg(st.UREG_CODES["R4"], st.Const(DATA + ST["PAR"]))
            n = core.run(400_000)
            cnt.append(n)
            got = [core.peek(a, 4) for a, _ in want]
            if got != [w for _, w in want] or core.pc() != RETURN_SW:
                nbad += 1
                if first is None:
                    first = i
                    diffs = [(a, g, w) for (a, w), g in zip(want, got) if g != w]
                    worst = []
                    for a, g, w in diffs[:8]:
                        k = (a - DATA - ST["SLOT"]) // 4
                        where = (f"slot word {k} ({names[max(o for o in names if o <= k)]})"
                                 if 0 <= k < slot_words else f"staging word {(a - DATA - ST['STAGE']) // 4}")
                        worst.append(f"{where}: got 0x{g:08X}, want 0x{w:08X}")
                    worst.append(f"({len(diffs)} words differ; pc 0x{core.pc():X})")
        rows.append(f"  native engine: {len(recs)} note starts, {nbad} differ"
                    + (f" (first: start {first})" if first is not None else "")
                    + f"; {min(cnt)}-{max(cnt)} instructions (mean {sum(cnt) / len(cnt):.0f})")
        if worst:
            rows += ["    " + x for x in worst]
        ok &= nbad == 0
    return ok, rows


# -- kernel 17: one voice's frame (vx_frame.asm: events, note start (16), the block (15), the record's copies), 5.3 --

FRAME_PARTS = ["vx_frame", "vx_start", "vx_voice", "vx_control", "vx_guard", "vx_formants", "vx_setup", "vx_audio",
               "vx_phsrc_fast", "vx_mix", "vx_cascade_fast", "vx_out", "vx_ctlres_fast", "vx_dmath", "vx_rec"]
FRAME_SCEN = ["presets", "moves", "events", "starts", "colour"]
# byte offsets from DATA: vx_audio's buffers and stack (AU, 0..0x10F0) and kernel 15's areas (VO) as kernel 15's harness;
# the rest past them
FR = {"SLOT": 0x2000, "Q": 0x3000, "OUTC": 0x3040, "P": 0x3200, "HEAD": 0x3500, "JOB": 0x3600, "WIN": 0x8200,
      "X": 0x8800, "Y": 0x8C00, "TAB": 0x9000, "GRID": 0xA200, "SY": 0xB000, "FRAME": 0xC000, "STAGE": 0xE000,
      "STORE": 0x10000, "VXD": 0x100000}
FR_P_WORDS = 160


def frames_input(path):
    raw = path.read_bytes()
    magic, nf, vi, _ = struct.unpack_from("<4I", raw, 0)
    assert magic == 0x31465856
    out = [(struct.unpack_from("<I", raw, 16 + k * 2692)[0], raw[20 + k * 2692:20 + k * 2692 + 2688]) for k in range(nf)]
    return vi, out


def frames_c(path):
    """Dump kind 13 -> [(head (12 words), outputs (32 float32 words), WORK+NOTE after (words))]"""
    raw = path.read_bytes()
    magic, nw, nn, nf = struct.unpack_from("<4I", raw, 0)
    offs, slot_words = record_slot_offsets()
    if magic != 0x44525856 or nw + nn != slot_words:
        raise SystemExit(f"{path.name}: not a kind-13 recording of this layout")
    size = 12 + 32 + slot_words
    a = struct.unpack_from(f"<{nf * size}I", raw, 16)
    return [(a[k * size:k * size + 12], a[k * size + 12:k * size + 44], a[k * size + 44:(k + 1) * size]) for k in range(nf)]


def frame_blocks():
    return voice_blocks() + [(DATA + 0xB000, bytes(0x15000)), (DATA + FR["VXD"], VXD_FILE.read_bytes())]


def frame_params(vi):
    A = {k: DATA + v for k, v in FR.items()}
    G = {k: DATA + v for k, v in AU.items()}
    p = [A["FRAME"], vi, 0, 0, A["HEAD"], A["SLOT"], A["STORE"], A["Y"], A["Q"], A["OUTC"], A["X"], A["WIN"],
         A["TAB"], A["GRID"], A["VXD"], A["STAGE"], A["JOB"], A["SY"], G["OUT"], G["GT"], G["DTB"], G["SRC"], G["Z"],
         G["CB"], G["XB"], G["FY"], G["OUT"], G["KT"]]
    return {A["P"] + 4 * k: w for k, w in enumerate(p)}


def frame_compare(get, head_c, outs_c, rec_c, skip, offs, slot_words):
    """-> list of what differs for one frame (get(address) reads the engine's memory)"""
    A = {k: DATA + v for k, v in FR.items()}
    G = {k: DATA + v for k, v in AU.items()}
    bad = []
    budget_out, notes_out, pend, pend_off, started, sounded = (head_c[3], head_c[5], head_c[8], head_c[9], head_c[10],
                                                               head_c[11])
    got = [get(A["P"] + 8), get(A["P"] + 12), get(A["HEAD"] + 4), get(A["HEAD"] + 8), get(A["P"] + 112),
           get(A["P"] + 116)]
    for name, g, w in zip(("budget", "notes", "pend", "pend_off", "started", "sounded"), got,
                          (budget_out, notes_out, pend, pend_off, started, sounded)):
        if g != w:
            bad.append(f"{name} {g} vs {w}")
    if get(A["HEAD"]) != rec_c[offs["done"]] and (sounded or started):
        bad.append(f"HEAD done {get(A['HEAD'])} vs {rec_c[offs['done']]}")
    for k in range(32):
        if get(G["OUT"] + 4 * k) != outs_c[k]:
            bad.append(f"output {k}: 0x{get(G['OUT'] + 4 * k):08X} vs 0x{outs_c[k]:08X}")
            break
    if sounded or started:
        names = sorted(offs.items(), key=lambda kv: kv[1])
        for k in range(slot_words):
            if k in skip:
                continue
            g = get(A["STORE"] + 4 * k)
            if g != rec_c[k]:
                nm = max((kv for kv in names if kv[1] <= k), key=lambda kv: kv[1])[0]
                bad.append(f"store word {k} ({nm}): 0x{g:08X} vs 0x{rec_c[k]:08X}")
                break
    return bad


def check_frame(work, native):
    """Kernel 17 (vx_frame.asm): one voice driven by frames, frame after frame, against the C's frame mode (dump kind
    13: tools/vox_asm/gen_frames.py's five scenarios): the frame's budget and note count, HEAD's pend and pend_off, the
    32 outputs every frame, and the voice's record in its store (every word the C has but scan_tab) after every frame
    the voice sounded or started in. The record lives in the store and moves through vx_rec (the core copy standing in
    for the MDMA); nothing is carried by the harness between frames but the memory itself."""
    code, offs_i = assemble_parts(FRAME_PARTS, work, "vx_frame_all")
    mem = image(code, frame_blocks())
    offs, slot_words = record_slot_offsets()
    skip = {offs["scan_tab"]}
    for rg in asm_word_ranges():
        skip |= set(rg)
    rows = [f"vx_frame (kernels 17, 16, 15 with 14 13 11 12 10b 9 8 5b 6 2b 7, vx_rec): {len(code)} bytes, "
            f"{len(offs_i)} instructions; scenarios {', '.join(FRAME_SCEN)} ({FRAMES_DIR.name})"]
    s_ok, s_rows = static_checks(code, offs_i, None)
    p_ok, p_rows = parts_static(FRAME_PARTS)
    d_ok, d_rows = patched_rows(code, offs_i, FRAME_PARTS)
    rows += s_rows + p_rows + d_rows
    ok = s_ok and p_ok and d_ok
    A = {k: DATA + v for k, v in FR.items()}
    G = {k: DATA + v for k, v in AU.items()}

    def init_pokes(vi):
        p = frame_params(vi)
        p.update({A["HEAD"]: 1, A["HEAD"] + 4: 0, A["HEAD"] + 8: 0})
        return p

    # Python runner: the first frames of "presets" up to the second rendered frame after its first note start
    npy = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--python-calls=")), 1)
    if npy:
        vi, frames = frames_input(FRAMES_DIR / "presets.vxf")
        cres = frames_c(FRAMES_DIR / "presets_frames_c.bin")
        first_start = next(i for i, c in enumerate(cres) if c[0][10])
        last = first_start + 1 + npy
        run = sr.Runner(mem, CODE_SW, regs={"MODE1": MODE1_RND32, **FIXED}, pokes=init_pokes(vi))
        nbad, steps = 0, []
        for f in range(last + 1):
            budget, fr = frames[f]
            pk = {A["P"] + 8: budget}
            for k in range(672):
                pk[A["FRAME"] + 4 * k] = struct.unpack_from("<I", fr, 4 * k)[0]
            run = run.fresh_call(CODE_SW, regs={"R4": A["P"], "I7": AU_STACK}, return_address=RETURN_SW)
            for at, val in pk.items():
                _dm_write(run.state, at, 4, st.Const(val))
            res = run.run(2_000_000)
            steps.append(res.instructions)

            def get(a):
                v_ = _dm_read(run.state, a, 4)
                return v_.value if isinstance(v_, st.Const) else None
            nbad += bool(frame_compare(get, *cres[f], skip, offs, slot_words)) or res.final_pc_sw != RETURN_SW
        if True:
            rows.append(f"  Python runner: frames 0..{last} of presets (note start at frame {first_start}), {nbad} differ; "
                        f"{min(steps)}-{max(steps)} instructions a frame")
            ok &= nbad == 0
    if native:
        core = voice_core(mem)
        for scen in FRAME_SCEN:
            vi, frames = frames_input(FRAMES_DIR / f"{scen}.vxf")
            cres = frames_c(FRAMES_DIR / f"{scen}_frames_c.bin")
            assert len(cres) == len(frames)
            for at, val in init_pokes(vi).items():
                core.poke(at, val.to_bytes(4, "little"), 4)
            nbad, first, cnt = 0, None, {"silent": [], "block": [], "start": []}
            for f, (budget, fr) in enumerate(frames):
                core.poke(A["P"] + 8, budget.to_bytes(4, "little"), 4)
                core.poke(A["FRAME"], fr, 4)
                core.fresh_call(CODE_SW, RETURN_SW)
                core.set_reg(st.UREG_CODES["R4"], st.Const(A["P"]))
                core.set_reg(st.UREG_CODES["I7"], st.Const(AU_STACK))
                n = core.run(3_000_000)
                hc = cres[f][0]
                cnt["start" if hc[10] else ("block" if hc[11] else "silent")].append(n)
                diff = frame_compare(lambda a: core.peek(a, 4), *cres[f], skip, offs, slot_words)
                if core.pc() != RETURN_SW:
                    diff.append(f"stopped at pc 0x{core.pc():X}")
                if diff:
                    nbad += 1
                    if first is None:
                        first = (f, diff[:4])
            rows.append(f"  native engine, {scen} (voice {vi}): {len(frames)} frames, {nbad} differ"
                        + (f" (first: frame {first[0]}: {'; '.join(first[1])})" if first else "")
                        + "; instructions a frame: " + ", ".join(
                            f"{k} {min(v_)}-{max(v_)} (mean {sum(v_) / len(v_):.0f})" for k, v_ in cnt.items() if v_))
            ok &= nbad == 0
    return ok, rows


KERNELS = {"noise": check_noise, "cascade": check_cascade, "cascade_fast": check_cascade_fast,
           "source": check_source, "source_fast": check_source_fast,
           "phase": check_phase, "phsrc": check_phsrc, "fdiv": check_fdiv,
           "phsrc_fast": lambda w, n: check_phsrc(w, n, "vx_phsrc_fast"), "mix": check_mix,
           "out": check_out, "audio": check_audio, "dmath": check_dmath, "ctlres": check_ctlres,
           "ctlres_fast": check_ctlres_fast, "rec": check_rec, "formants": check_formants,
           "guard": check_guard, "control": check_control, "setup": check_setup,
           "voice": check_voice, "start": check_start, "frame": check_frame}


def main():
    names = [a for a in sys.argv[1:] if not a.startswith("--")] or list(KERNELS)
    native = "--native" in sys.argv
    if "--warm" in sys.argv:                        # kernel 13's caches and memo kept between calls (native only)
        assert native and "--python-calls=0" in sys.argv, "--warm needs --native --python-calls=0"
        CONTROL_WARM[0] = True
    work_root = ROOT / "tools" / "vox_asm" / time.strftime("%y%m%d-%H%M%S")
    work_root.mkdir(parents=True)
    report, all_ok = [], True
    for name in names:
        work = work_root / name
        work.mkdir()
        ok, rows = KERNELS[name](work, native)
        report += rows + ["  " + ("PASS" if ok else "FAIL"), ""]
        all_ok &= ok
    report.append("ALL KERNELS PASS" if all_ok else "SOME KERNELS FAIL")
    text = "\n".join(report) + "\n"
    (work_root / "report.txt").write_text(text, encoding="utf-8")
    print(text + f"(report: {work_root / 'report.txt'})")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
