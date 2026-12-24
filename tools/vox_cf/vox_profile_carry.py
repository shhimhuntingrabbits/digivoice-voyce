"""Carry a hot-code profile across the D19 fix's one-instruction edits (2026-12-16, late evening).

    python -B tools\\vox_cf\\vox_profile_carry.py [--profile tools\\vox_cf\\hotprof_261216-091851]

Why: vox_split.py reads a profile (vox_hot_profile.py's trace.json.gz) by each part's instruction number (ordinal).
The D19 fix (2026-12-16 evening) replaced one instruction by two in each of two helpers: `IF NE R8 = LSHIFT R8 BY -16;`
became `IF EQ JUMP <helper>_lo; R8 = LSHIFT R8 BY -16;` in `vx_fr_rd16` (vx_frame, instruction 1213) and `vx_st_rd16`
(vx_start, instruction 5241). Every later instruction of those two kernels is one further on, so the old profile no
longer names the right units. vox_hot_profile.py itself only reads an engine whose kernels are placed whole (before
the re-split), so it cannot profile the current engine.

How: the old trace is copied with one extra map entry per edited kernel, at the old conditional shift's pc + 1 (a
free number: instructions are 2 or 3 short words apart), same part and label, 6 bytes. That makes every later
instruction's ordinal one higher, as in the new sources; the run starts are unchanged. The only inexactness: a recorded
run that passed through the old shift is counted one instruction short at its end (the helpers run once or twice a
frame). The script checks the edit points are where the D19 sources say before it writes.

Writes a NEW tools/vox_cf/hotprof_<stamp>_carried/ (trace.json.gz, report.txt). Our own code (AGPL-3.0-or-later).
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

EDITS = [("vx_frame", 1213, "vx_fr_rd16"), ("vx_start", 5241, "vx_st_rd16")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", type=pathlib.Path, default=HERE / "hotprof_261216-091851")
    a = ap.parse_args()
    import vox_split as S                          # noqa: PLC0415
    import vox_engine as E                         # noqa: PLC0415
    blob = json.load(gzip.open(a.profile / "trace.json.gz", "rt", encoding="utf-8"))
    imap = {int(k): v for k, v in blob["map"].items()}
    # the new sources' units: each edited helper's shift must now be at old ordinal + 1, the IF EQ JUMP at the old one
    units = S.units_of(E.split_parts_text())
    rows = [f"profile {a.profile.name} (engine {blob['engine']}) carried across the D19 fix", ""]
    for part, k, label in EDITS:
        pcs = sorted(pc for pc, v in imap.items() if v[1] == part)
        pc = pcs[k]
        if imap[pc][2] != label:
            raise SystemExit(f"{part}: old instruction {k} is in {imap[pc][2]}, not {label}")
        new = {u["k0"]: u for u in units if u["part"] == part}
        shift_unit = new.get(k + 1)
        if shift_unit is None:
            raise SystemExit(f"{part}: no new unit starts at {k + 1} (the plain shift)")
        first = [ln.split("//", 1)[0].strip() for ln in shift_unit["lines"] if ln.split("//", 1)[0].strip()
                 and not ln.split("//", 1)[0].strip().endswith(":")]
        if not first or not first[0].startswith("R8 = LSHIFT R8 BY -16"):
            raise SystemExit(f"{part}: unit {k + 1} starts with {first[:1]}, not the plain shift")
        if pc + 1 in imap:
            raise SystemExit(f"{part}: pc {pc + 1:#x} is taken")
        imap[pc + 1] = [imap[pc][0], part, label, 6]
        rows.append(f"{part}: old instruction {k} at sw {pc:#x} ({label}); entry added at {pc + 1:#x}; new unit "
                    f"{part}:{k + 1} starts with '{first[0]}'")
    blob["map"] = {str(k): v for k, v in sorted(imap.items())}
    blob["engine"] = blob["engine"] + "+d19carry"
    out = HERE / f"hotprof_{datetime.datetime.now():%y%m%d-%H%M%S}_carried"
    out.mkdir()
    with gzip.open(out / "trace.json.gz", "wt", encoding="utf-8") as f:
        json.dump(blob, f)
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
