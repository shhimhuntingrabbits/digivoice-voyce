"""Gate D19 on the linked engine's bytes: every shift by an immediate carries stock's sign bits (2026-12-16).

    python -B tools\\vox_cf\\vox_shift_gate.py [--eng tools\\vox_cf\\eng_<stamp>]

Why: the first VOX hardware run halted the DSP (docs/vox_hw_diagnosis_261216.md). selas writes the 12-bit shift field
of `Rn = LSHIFT Rx BY -k` with its top 4 bits ("dataex", bits 30:27 of the word) 0; stock DN2 1.11 carries 0xF there
(the third byte 0x78) in all 368 of its negative shifts and 0 in all 281 positive ones (dnfw
docs/waverider-dsp-compare.md section 11); the ADSP-21569 raises ILOPI on the other form, digikit ignores it. dnfw's
post-pass fixes only the unconditional form; VOX's two conditional ones went to the unit unfixed (trap D19).

What it does: walks every instruction of the engine as linked (vox_engine.json: vx_load, L1 code, L2 code with the
record-copy slot), decoding the final bytes with digikit's decoder (no source text involved), and for every
LSHIFT / ASHIFT / ROT by an immediate (any type, conditional or not) checks dataex = 0xF when the immediate is
negative and 0 when it is not. It also counts the conditional ones (the static check D19 in scripts/vox_asm_check.py
forbids them at the source). Known positive: the engine flashed on 2026-12-16 (`eng_261216-093204`) must show its two
unfixed words, at sw 0x16F5D7 and 0xBEFC07; the gate refuses to pass if it does not.

Writes a NEW tools/vox_cf/shiftgate_<stamp>/report.txt. Exit 0 = PASS.

Our own code (AGPL-3.0-or-later). Uses digikit's decoder (ElekLabs/digikit, sharc_disasm; run as a library).
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(PROJECT / "external" / "dn2_firmware_explore" / "src"), str(PROJECT / "external" / "digikit"), str(HERE)]
sys.path.append(str(PROJECT / "tools" / "pyvenv_digikit" / "Lib" / "site-packages"))

from tools.sharc_dev import sharc_disasm   # noqa: E402

KNOWN_POSITIVE = HERE / "eng_261216-093204"
KNOWN_BAD = {0x16F5D7, 0xBEFC07}


def shifts(eng: pathlib.Path, variant: str = "chip"):
    """-> [(blob, sw, raw hex, op, imm (signed 12-bit as the low 8 bits mean it), dataex, conditional)]
    VARIANT (2026-12-17): chip (default), emu or meas; for meas the counters' code at 0x200E0000 is walked on its own
    too (after the L2 code's zeros)."""
    import vox_dsp as VD                   # noqa: PLC0415
    e = json.loads((eng / "vox_engine.json").read_text(encoding="utf-8"))
    out, n = [], 0
    blobs = [("vx_load", VD.VX_LOAD_SW, bytes.fromhex(e["vx_load"])),
             ("L1", e["bases"]["L1"], bytes.fromhex(e[f"l1_{variant}"])),
             ("L2", e["bases"]["REC"], bytes.fromhex(e[f"l2_{variant}"]))]
    if variant == "meas":
        m = e["meas"]
        l2 = bytes.fromhex(e["l2_meas"])
        at = m["ms_l2"] - e["l2_range"][0]
        blobs.append(("MS", m["ms_sw"], l2[at:at + m["ms_bytes"]]))
    for what, base, data in blobs:
        for ins in sharc_disasm.disassemble(data, 0, None, on_unknown="yield"):
            if ins.kind == "unknown":
                break
            n += 1
            f = ins.fields
            if not any(k.startswith("dataex") for k in f):
                continue
            form = sharc_disasm.ISA.decode_words(
                [(ins.raw >> (16 * (ins.length_bytes // 2 - 1 - k))) & 0xFFFF for k in range(ins.length_bytes // 2)]
            ).instruction.form
            comp = 0
            for fl in form.fields:
                root = re.sub(r"\[.*", "", fl.label)
                if root in ("shiftimm", "compute"):
                    comp |= f[fl.label] << fl.operand_lo
            dataex = next(v for k, v in f.items() if k.startswith("dataex"))
            shiftop = (comp >> 16) & 0x3F
            low8 = (comp >> 8) & 0xFF
            # Type 6 shifter immediate ops (SHARC+ PRM Table 19-1): LSHIFT 0x00, OR LSHIFT 0x08, ASHIFT 0x04,
            # OR ASHIFT 0x0C, ROT 0x10 (bits 21:16 of the compute field; bit 22 = 0 for single-function)
            op = {0x00: "LSHIFT", 0x08: "OR LSHIFT", 0x04: "ASHIFT", 0x0C: "OR ASHIFT", 0x10: "ROT"}.get(shiftop)
            if op is None:
                continue
            imm = low8 - 256 if low8 & 0x80 else low8
            cond = f.get("cond[4:0]", f.get("cond", 31)) != 31
            out.append((what, base + ins.offset // 2, f"{ins.raw:0{2 * ins.length_bytes}x}", op, imm, dataex, cond))
    return out, n


def judge(found) -> list:
    return [s for s in found if s[5] != (0xF if s[4] < 0 else 0)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=None)
    a = ap.parse_args()
    eng = (a.eng or sorted(HERE.glob("eng_*"))[-1]).resolve()
    kp, _ = shifts(KNOWN_POSITIVE)
    kp_bad = {s[1] for s in judge(kp)}
    rows = [f"D19 byte gate, engine {eng.relative_to(PROJECT)}",
            f"known positive {KNOWN_POSITIVE.name}: unfixed words at " + ", ".join(f"{x:#x}" for x in sorted(kp_bad))
            + (" (as expected)" if kp_bad == KNOWN_BAD else f" ** EXPECTED {sorted(KNOWN_BAD)} **")]
    found, n = shifts(eng)
    bad = judge(found)
    neg = sum(1 for s in found if s[4] < 0)
    conds = [s for s in found if s[6]]
    rows += [f"{n} instructions walked; {len(found)} shifts by an immediate ({neg} negative, {len(found) - neg} not), "
             f"{len(conds)} conditional",
             f"{len(found) - len(bad)} carry stock's sign bits (0xF negative, 0 otherwise); {len(bad)} do not"]
    rows += [f"  ** {w} sw {sw:#x} {raw} {op} BY {imm} dataex {dx:#x}{' (conditional)' if c else ''}"
             for w, sw, raw, op, imm, dx, c in bad]
    rows += [f"  conditional: {w} sw {sw:#x} {raw} {op} BY {imm}" for w, sw, raw, op, imm, dx, c in conds]
    ok = kp_bad == KNOWN_BAD and not bad and not conds
    rows.append("RESULT: " + ("PASS" if ok else "FAIL"))
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    out = HERE / f"shiftgate_{stamp}"
    out.mkdir()
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report {out.relative_to(PROJECT)}/report.txt")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
