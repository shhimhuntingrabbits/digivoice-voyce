"""Digivoice, 2026-12-16: why the first VOX hardware run (sheet 261216c) failed. Reading only: changes no file but its own
new report folder.

    python -B tools\\vox_cf\\diag_hw_261216.py      # writes a NEW tools/vox_cf/diaghw_<stamp>/report.txt

Two checks on the build that went to the unit (`firmware/builds/Digivoice_vox_1.11_261216-094253.syx`, engine
`tools/vox_cf/eng_261216-093204`, ColdFire code `tools/vox_cf/code_261216-073436`):

1. **DSP: every shift by a negative immediate in VOX's code carries the sign bits.** dnfw found on silicon
   (`external/dn2_firmware_explore/docs/waverider-dsp-compare.md` section 11, 2026-09-29) that selas writes the 12-bit
   shift field of `Rn = LSHIFT Rx BY -k` without its top bits (0x00 where stock DN2 1.11 has 0x78 in every one of its
   368 negative shifts); the ADSP-21569 raises ILOPI (illegal opcode, even on look-ahead) and the firmware's handler
   parks the core; digikit, selmap and the runner ignore those bits. dnfw's post-pass `fix_shift_imm`
   (`scripts/sharc_waverider_m3.py`), which VOX's assembly goes through, only recognises the unconditional form
   (first parcel 0x023E). A conditional shift (`IF NE ...`) has another first parcel, so it is left unfixed.
   This check reads the build's own instruction list (`work/vox_l1_chip_lab.asm`, `vox_l2_chip_lab.asm` and their
   objects) and the final linked bytes in `vox_engine.json`.
2. **ColdFire: VOX's unpacked tables against dnfw's hook bus.** VOX unpacks 1,153,568 B to 0x46D00000 (to 0x46E19A20);
   dnfw's platform puts the hook bus's dispatchers at 0x46E00000 (`src/dnfw/mods/bus.py`, code in
   `platform_code.json`), with `ev_param_slot` at 0x46E00060.

Our own code (AGPL-3.0-or-later). Uses dnfw's `sharc_object` reader (angellinares/dn2_firmware_explore, AGPL-3.0-or-later).
"""
from __future__ import annotations

import datetime
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
sys.dont_write_bytecode = True
sys.path.insert(0, str(DNFW / "src"))
from dnfw.image import sharc_object   # noqa: E402

ENG = HERE / "eng_261216-093204"
CODE = HERE / "code_261216-073436" / "vox_code.json"
NEG_SHIFT = re.compile(r"\b(LSHIFT|ASHIFT|ROT)\b.*\bBY\s+-\d", re.I)


def dsp_check(rows: list[str]) -> int:
    eng = json.loads((ENG / "vox_engine.json").read_text(encoding="utf-8"))
    bad_total = 0
    # the L2 bytes in vox_engine.json start with the 1,024-byte record-copy slot, then the L2 object
    for obj, key, base_key, pre in (("vox_l1_chip", "l1_chip", "L1", 0), ("vox_l2_chip", "l2_chip", "REC", 0x400)):
        data = (ENG / "work" / f"{obj}.doj").read_bytes()
        syms = sharc_object.symbols(data)
        lab = (ENG / "work" / f"{obj}_lab.asm").read_text(encoding="utf-8").splitlines()
        final = bytes.fromhex(eng[key])
        base_sw = eng["bases"][base_key]
        n = good = 0
        bad = []
        for i, line in enumerate(lab):
            m = re.match(r"x_i(\d+):", line.strip())
            if not m or i + 1 >= len(lab):
                continue
            text = lab[i + 1].split("//", 1)[0].strip()
            if not NEG_SHIFT.search(text):
                continue
            o = pre + 2 * syms[f"x_i{m.group(1)}"]
            b = final[o:o + 6]                    # stored as 16-bit parcels, low byte first
            n += 1
            if b[3] == 0x78:
                good += 1
            else:
                bad.append(f"    sw {base_sw + o // 2:#x} (+{o:#06x}): {b.hex(' ')}   {text}")
        bad_total += len(bad)
        rows.append(f"  {obj}: {n} shifts by a negative immediate; {good} with the sign bits (0x78), {len(bad)} without")
        rows += bad
    return bad_total


def cf_check(rows: list[str]) -> int:
    code = json.loads(CODE.read_text(encoding="utf-8"))
    plat = json.loads((DNFW / "src" / "dnfw" / "mods" / "platform_code.json").read_text(encoding="utf-8"))
    bus = plat["bus"]
    bus_lo = bus["load"]
    bus_hi = bus_lo + len(bus["code"]) // 2
    rows.append(f"  dnfw's hook bus: {bus_lo:#010x}..{bus_hi:#010x} ({bus_hi - bus_lo} B); "
                + ", ".join(f"{k} at {v:#010x}" for k, v in bus["symbols"].items()))
    hits = 0
    for r in code.get("load", {}).get("ram", []):
        lo = int(r["at"], 0) if isinstance(r["at"], str) else r["at"]
        size = int(r["bytes"], 0) if isinstance(r["bytes"], str) else r["bytes"]
        hi = lo + size
        over = lo < bus_hi and bus_lo < hi
        hits += over
        rows.append(f"  VOX {r['what']}: {lo:#010x}..{hi:#010x}" + ("   ** OVERLAPS THE HOOK BUS **" if over else ""))
    return hits


def main() -> int:
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    out = HERE / f"diaghw_{stamp}"
    out.mkdir()
    rows = [f"VOX hardware failure diagnosis (sheet 261216c), run {stamp}", f"engine {ENG.name}, ColdFire code {CODE.parent.name}", "",
            "1. DSP: shifts by a negative immediate (dnfw waverider-dsp-compare.md section 11: unfixed ones raise ILOPI)"]
    nd = dsp_check(rows)
    rows += ["", "2. ColdFire: VOX's RAM against dnfw's hook bus"]
    nc = cf_check(rows)
    rows += ["", f"RESULT: {nd} unfixed negative shift(s) in the DSP code; {nc} VOX RAM range(s) over the hook bus",
             "FAULTS FOUND (both explain the unit's behaviour)" if nd and nc else ("FAULT FOUND" if nd or nc else "nothing found")]
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"\nreport: {out / 'report.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
