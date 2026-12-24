"""Stage 5.1 gate: rebuild dnfw's Waverider ColdFire half here and compare it byte for byte.

    python -B tools\\vox_cf\\regen_waverider_check.py

Runs dnfw's own `scripts/gen_waverider_code.py` (external/dn2_firmware_explore, AGPL-3.0-or-later,
angellinares/dn2_firmware_explore; see CREDITS.md) **without writing anything into the clone**:
- the stock image is ours (`firmware/stock/Digitone_II_OS1.11.syx`, read only);
- the output JSON goes to a new `tools/vox_cf/regen_<stamp>/waverider_code.json`;
- the page compiler's temporary `wr_gen.h` folder is made in that output folder, not in csrc/.
Then compares the result with the clone's committed `src/dnfw/mods/waverider_code.json`.
Exit 0 = identical byte for byte.
"""
from __future__ import annotations

import datetime
import hashlib
import importlib.util
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
STOCK = PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx"
COMMITTED = DNFW / "src" / "dnfw" / "mods" / "waverider_code.json"

sys.dont_write_bytecode = True
sys.path.insert(0, str(DNFW / "src"))

out_dir = HERE / f"regen_{datetime.datetime.now():%y%m%d-%H%M%S}"
out_dir.mkdir()
out_json = out_dir / "waverider_code.json"

spec = importlib.util.spec_from_file_location("gen_waverider_code", DNFW / "scripts" / "gen_waverider_code.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)
gen.STOCK = STOCK
gen.OUT_JSON = out_json
gen.ROOT = out_dir.parent  # only used to print the path relative to it

from dnfw.waverider import cpage  # noqa: E402
from dnfw.patch import cbuild      # noqa: E402


def compile_page_outside(header: str, *, base: int):
    """cpage.compile_page, with its temporary header folder in our output folder (same flags, same sources)."""
    with tempfile.TemporaryDirectory(prefix="wr_gen_", dir=out_dir) as tmp:
        (pathlib.Path(tmp) / "wr_gen.h").write_bytes(header.encode())
        defs = dict(kv.split("=", 1) for kv in os.environ.get("DNFW_WAVERIDER_CDEFS", "").split(";") if kv)
        linked = cbuild.build([cpage.SOURCE, *cpage.MODULES], base=base, entries=[cpage.ENTRY, cpage.POLL],
                              include=[pathlib.Path(tmp)], defines=defs or None)
    return linked.image, linked.symbols, linked.bss


cpage.compile_page = compile_page_outside
gen.cpage.compile_page = compile_page_outside

rc = gen.main()
a, b = out_json.read_bytes(), COMMITTED.read_bytes()
ha, hb = hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest()
lines = [f"rebuilt   {out_json.relative_to(PROJECT)}  {len(a):,} B  sha256 {ha}",
         f"committed {COMMITTED.relative_to(PROJECT)}  {len(b):,} B  sha256 {hb}"]
if a == b:
    lines.append("RESULT: IDENTICAL byte for byte")
else:
    first = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
    lines.append(f"RESULT: DIFFER (first difference at byte {first})")
(out_dir / "report.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
sys.exit(0 if a == b and rc == 0 else 1)
