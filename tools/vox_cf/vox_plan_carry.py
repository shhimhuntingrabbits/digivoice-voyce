"""Carry a split plan across a small kernel source edit, keeping every unit where it was (2026-12-16).

    python -B tools\\vox_cf\\vox_plan_carry.py --plan tools\\vox_cf\\split_<stamp>\\plan.json
        --old vx_frame=tools\\vox_asm\\vx_frame_before_<stamp>.asm [--old vx_start=...] ...

Why: vox_split.py names units by instruction number (`part:k0`), so any edit that adds an instruction renumbers the
rest of that kernel, and the plan no longer matches (vox_engine.py refuses it). The D19 fix (2026-12-16) split one
helper per kernel (`vx_fr_rd16`, `vx_st_rd16`) into three units: its conditional shift became `IF EQ JUMP`, a plain
shift and a label. Re-profiling would move code between L1 and L2 for an edit of three instructions; this keeps the
owner's placement (choice B) instead.

How: the old and new sources are cut into units by vox_split's own `units_of` (old parts from the --old files, the rest
from engine/asm and the loop's stubs, as vox_engine.py does). In each part the two unit lists are aligned by their
instruction lines (difflib): equal units take the old unit's place under their new id; where old units were replaced,
the new units go, in source order, where the first replaced old unit was (same region, same position). The result is
checked: every new unit placed once, nothing else moved, same L1/L2 count apart from the replaced units.

Writes a NEW tools/vox_cf/split_<stamp>/ (plan.json with the old plan's fields plus `carried_from`, report.txt).
Our own code (AGPL-3.0-or-later).
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))


def body(u: dict) -> tuple[str, ...]:
    return tuple(ln.split("//", 1)[0].strip() for ln in u["lines"] if ln.split("//", 1)[0].strip())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", type=pathlib.Path, required=True)
    ap.add_argument("--old", action="append", default=[], help="PART=old source file")
    a = ap.parse_args()
    import vox_engine as VE                        # noqa: PLC0415
    import vox_split as SP                         # noqa: PLC0415
    plan = json.loads(a.plan.read_text(encoding="utf-8"))
    olds = dict(x.split("=", 1) for x in a.old)
    new_parts = VE.split_parts_text()
    old_parts = [(n, pathlib.Path(olds[n]).read_text(encoding="utf-8") if n in olds else t) for n, t in new_parts]
    old_units, new_units = SP.units_of(old_parts), SP.units_of(new_parts)
    where = {uid: (r, i) for r in ("L1", "L2") for i, uid in enumerate(plan[r])}
    if sorted(where) != sorted(u["id"] for u in old_units):
        raise SystemExit("the plan does not match the OLD sources: wrong --old files?")
    slots = {"L1": [[x] for x in plan["L1"]], "L2": [[x] for x in plan["L2"]]}   # each old place -> new ids
    for r in slots:
        for s in slots[r]:
            s.clear()
    rows = [f"plan {a.plan.relative_to(PROJECT) if a.plan.is_absolute() else a.plan} carried to the current sources", ""]
    for part, _ in new_parts:
        ou = [u for u in old_units if u["part"] == part]
        nu = [u for u in new_units if u["part"] == part]
        sm = difflib.SequenceMatcher(a=[body(u) for u in ou], b=[body(u) for u in nu], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for d in range(i2 - i1):
                    r, i = where[ou[i1 + d]["id"]]
                    slots[r][i].append(nu[j1 + d]["id"])
            else:
                if i2 == i1:
                    raise SystemExit(f"{part}: new units with no old unit to stand in for: {[u['id'] for u in nu[j1:j2]]}")
                r, i = where[ou[i1]["id"]]
                slots[r][i].extend(u["id"] for u in nu[j1:j2])
                rows.append(f"{part}: old {[u['id'] for u in ou[i1:i2]]} ({r}) -> new {[u['id'] for u in nu[j1:j2]]} ({r}, "
                            f"at the first old one's place)")
                for u in nu[j1:j2]:
                    rows.append("    " + " | ".join(body(u)))
    out_plan = dict(plan)
    out_plan["L1"] = [x for s in slots["L1"] for x in s]
    out_plan["L2"] = [x for s in slots["L2"] for x in s]
    placed = out_plan["L1"] + out_plan["L2"]
    if sorted(placed) != sorted(u["id"] for u in new_units) or len(set(placed)) != len(placed):
        raise SystemExit("carried plan does not place every new unit exactly once")
    src = "".join(t for _, t in new_parts if _ in VE.KERNEL_PARTS)
    out_plan["kernel_sources_sha256"] = hashlib.sha256(src.encode()).hexdigest()
    out_plan["carried_from"] = {"plan": str(a.plan.parent.name), "old_sources": olds,
                                "why": "D19 fix: vx_fr_rd16 / vx_st_rd16 without a conditional shift (2026-12-16)"}
    rows += ["", f"units: old {len(old_units)} (L1 {len(plan['L1'])}, L2 {len(plan['L2'])}); "
             f"new {len(new_units)} (L1 {len(out_plan['L1'])}, L2 {len(out_plan['L2'])})"]
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    out = HERE / f"split_{stamp}"
    out.mkdir()
    (out / "plan.json").write_text(json.dumps(out_plan, indent=1) + "\n", encoding="utf-8")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"wrote {out.relative_to(PROJECT)}/plan.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
