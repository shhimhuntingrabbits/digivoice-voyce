"""Gate: VOX's ColdFire RAM against the platform's, every included mod's, stock's and the stack's (2026-12-16).

    python -B tools\\vox_cf\\vox_ram_gate.py [--code tools\\vox_cf\\code_<stamp>\\vox_code.json]

Why: on the first VOX hardware run (sheet 261216c) the ColdFire raised V04 at 0x46E00060. VOX's unpacked tables
(0x46D00000..0x46E19A20) covered dnfw's hook bus (0x46E00000..0x46E000F6, `ev_param_slot` at 0x46E00060), and no
gate compared them: `dnfw check`'s RAM test sees only CODE and data chunks, and VOX is registered into dnfw's mod
registry at build time, so dnfw's own comparison of declarations never saw VOX's `ram()` (docs/vox_hw_diagnosis_261216.md).

What it compares (every range is [start, end)):
- VOX's `ram()` (tools/vox_cf/vox_mod.py, from the code json: SYN pages, the setter's mark, the table loader, the
  packed and unpacked tables, the loader's queue) with
- the platform's `ram()` (dnfw `mods/platform.py`: the data window and the hook bus),
- every other mod build_vox.py includes (its MODS list), through its own `ram()` where it has one,
- stock's data below BSS end 0x466B74D0 and stock's DMA section 0x466B8000..0x46701340 (dnfw `mods/ramcheck.py`),
- the stack's 128 KiB reserve below sp0 0x48000000 (dnfw `ramcheck.in_stack_reserve`),
- and VOX's own ranges with each other.
It also requires every VOX range below 0x47000000, the top of the window dnfw's `ramcheck` scans ("nothing is placed
above it"), so dnfw's address scan keeps covering VOX.

Writes a NEW tools/vox_cf/ramgate_<stamp>/report.txt. Exit 0 = PASS (no overlap, nothing outside the rules).

Our own code (AGPL-3.0-or-later). Reads dnfw's mod modules (angellinares/dn2_firmware_explore, AGPL-3.0-or-later)
through their own `ram()` functions; nothing in external/ is edited.
"""
from __future__ import annotations

import argparse
import datetime
import inspect
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(PROJECT / "external" / "dn2_firmware_explore" / "src"))
sys.path.insert(0, str(HERE))

from dnfw.cli import mods as cli_mods      # noqa: E402
from dnfw.mods import RAM, platform, ramcheck   # noqa: E402
import build_vox                           # noqa: E402
import vox_mod                             # noqa: E402

BSS_END = 0x466B74D0
DMA = ramcheck.STOCK_DMA
SCAN_TOP = ramcheck.HI                     # 0x47000000
STACK_LO = ramcheck.STACK_TOP - ramcheck.STACK_RESERVE


def mod_ram(mod) -> list:
    fn = getattr(mod, "ram", None)
    if fn is None:
        return []
    params = inspect.signature(fn).parameters
    return list(fn(os="1.11") if "os" in params else fn())


def gate(code: pathlib.Path) -> tuple[bool, list[str]]:
    vox_mod.configure(code)
    vox = [(x.start, x.end, x.what) for x in vox_mod.ram() if x.section == RAM]
    others = [("platform", x.start, x.end, x.what) for x in platform.ram() if x.section == RAM]
    rows = [f"VOX code json: {code.relative_to(PROJECT)}", ""]
    for m in build_vox.MODS:
        if m == "vox":
            continue
        mod = cli_mods.REGISTRY.get(m)
        if mod is None:
            rows.append(f"  mod {m}: not in dnfw's registry ** FAIL **")
            others.append((m, 0, 0, "missing"))
            continue
        got = [x for x in mod_ram(mod) if x.section == RAM]
        rows.append(f"  mod {m}: {len(got)} RAM range(s)" + ("" if got else " (declares none)"))
        others += [(m, x.start, x.end, x.what) for x in got]
    others += [("stock", 0x40000000, BSS_END, "stock's image and data (to BSS end)"),
               ("stock", DMA[0], DMA[1], "stock's DMA section (cached addresses)"),
               ("stack", STACK_LO, ramcheck.STACK_TOP, "the stack's 128 KiB reserve below sp0")]
    rows += ["", "Ranges compared:"]
    for who, lo, hi, what in sorted(others, key=lambda r: r[1]):
        rows.append(f"  {who:16s} {lo:#010x}..{hi:#010x} {hi - lo:>10,} B  {what}")
    for lo, hi, what in sorted(vox):
        rows.append(f"  {'VOX':16s} {lo:#010x}..{hi:#010x} {hi - lo:>10,} B  {what}")
    bad = []
    for lo, hi, what in vox:
        for who, a, b, w in others:
            if lo < b and a < hi:
                bad.append(f"VOX {what} {lo:#010x}..{hi:#010x} OVERLAPS {who}'s {w} {a:#010x}..{b:#010x}")
        if hi > SCAN_TOP:
            bad.append(f"VOX {what} ends at {hi:#010x}, above {SCAN_TOP:#010x} (dnfw ramcheck's scan window)")
    s = sorted(vox)
    for (a0, a1, w0), (b0, b1, w1) in zip(s, s[1:]):
        if b0 < a1:
            bad.append(f"VOX {w0} and VOX {w1} overlap")
    rows += ["", f"{len(vox)} VOX range(s) against {len(others)} other range(s)"]
    rows += [f"  ** {b}" for b in bad]
    rows.append("RESULT: " + ("PASS" if not bad else f"FAIL ({len(bad)})"))
    return not bad, rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--code", type=pathlib.Path, default=None)
    a = ap.parse_args()
    code = (a.code or build_vox.newest_code()).resolve()
    ok, rows = gate(code)
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    out = HERE / f"ramgate_{stamp}"
    out.mkdir()
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report {out.relative_to(PROJECT)}/report.txt")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
