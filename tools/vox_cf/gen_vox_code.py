"""Assemble VOX's ColdFire half ahead of time (stage 5.4, 2026-12-15).

    python -B tools\\vox_cf\\gen_vox_code.py

Runs `vox_coldfire.compose` on our stock DN2 1.11 MAIN OS (the m68k assembler, through WSL, is
needed here and nowhere else) and writes a NEW folder `tools/vox_cf/code_<yymmdd-HHMMSS>/` with
`vox_code.json` (every edit with the stock bytes it replaces, the guards, the layout, the RAM chunk,
the MIDI map, the 40 ranges and defaults; since stage 5.5 also the table loader: its two hooks, its code chunk and
the packed tables' chunk, `vox_load_build.py`) and `report.txt`. Then replays the edits on the stock image
and refuses to write unless the result is the compose output byte for byte.

**Source.** dnfw's `scripts/gen_waverider_code.py` (angellinares/dn2_firmware_explore, commit
3e0a73f931, AGPL-3.0-or-later), copied and cut down: no +Drive chunk; the page C (csrc/vx_page.c) is compiled through vox_cpage. See CREDITS.md.
Nothing is written into `external/`.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(PROJECT / "external" / "dn2_firmware_explore" / "src"))
sys.path.insert(0, str(HERE))

from dnfw.cli.files import read_image                   # noqa: E402
from dnfw.firmware.load import load                     # noqa: E402
from dnfw.patch.assemble import assemble, available     # noqa: E402
import vox_coldfire as VC                               # noqa: E402
import vox_pages as VP                                  # noqa: E402
import vox_cpage as VCP                                 # noqa: E402
import vox_load_build as VLB                            # noqa: E402

STOCK = PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx"
STOCK_SHA256 = "2af43e65e3d8390b41c9f66222620f8cce027d73ed87db00c80b440f628472e0"


def replay(stock: bytes, edits: list[dict]) -> bytes:
    content = bytearray(stock)
    for e in edits:
        at = e["va"] - VC.BASE
        old, new = bytes.fromhex(e["stock"]), bytes.fromhex(e["new"])
        if bytes(content[at:at + len(old)]) != old:
            raise SystemExit(f"{e['va']:#010x}: the recorded stock bytes are not stock")
        content[at:at + len(new)] = new
    return bytes(content)


def main() -> int:
    if hashlib.sha256(STOCK.read_bytes()).hexdigest() != STOCK_SHA256:
        raise SystemExit(f"{STOCK} is not the owner's stock DN2 1.11 file")
    problems = VP.check()
    if problems:
        raise SystemExit("vox_pages: " + "; ".join(problems))
    if not available():
        raise SystemExit("no m68k assembler found (m68k-linux-gnu-as; WSL is fine)")
    stock = load(read_image(STOCK)).container.find(3).unpack()
    built = VC.compose(stock, assemble, VCP.compile_page)
    loader = VLB.build(stock, VC.BASE)
    content = bytearray(built["content"])
    for va, old, new, what in loader["edits"]:
        for e in built["edits"]:
            if e.va < va + len(old) and va < e.va + len(e.new):
                raise SystemExit(f"the loader's hook at {va:#010x} overlaps a page edit at {e.va:#010x}")
        content[va - VC.BASE:va - VC.BASE + len(new)] = new
    edits = sorted([e.to_json() for e in built["edits"]] +
                   [{"va": va, "stock": old.hex(), "new": new.hex(), "what": what}
                    for va, old, new, what in loader["edits"]], key=lambda e: e["va"])
    if replay(stock, edits) != bytes(content):
        raise SystemExit("the edits do not reproduce the compose output and the loader's hooks -- not written")
    code = {
        "os": "Digitone II 1.11",
        "stock_length": len(stock),
        "new_type": VC.NEW_TYPE,
        "clone": VC.CLONE,
        "names": [VC.LONG_NAME, VC.SHORT_NAME],
        "edits": edits,
        "guards": [{"va": va, "bytes": want, "what": why} for va, want, why in VC.CF.GUARDS],
        "layout": {k: v for k, v in sorted(built["layout"].items())},
        "chunk": {"load": built["chunk"]["load"], "code": built["chunk"]["code"].hex()},
        "load": {"chunks": [{"load": at, "code": img.hex(), "what": w} for at, img, w in loader["chunks"]],
                 "ram": [{"at": at, "bytes": n, "what": w} for at, n, w in loader["ram"]],
                 "symbols": loader["symbols"], "tables": loader["figures"]},
        "midi": {"rows": [list(r) for r in VP.midi_rows()]},
        "slots": {str(s): {"knob": VP.SLOT_KNOB[s], "record": VP.SLOT_RECORD[s],
                           "range": list(VP.RANGES[VP.SLOT_RECORD[s]]), "default": VP.DEFAULTS[s]}
                  for s in range(25, 65)},
        "pages": [list(p) for p in VP.PAGE_KNOBS],
    }
    out = HERE / f"code_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    path = out / "vox_code.json"
    path.write_bytes((json.dumps(code, indent=1) + "\n").encode())
    size = sum(len(e["new"]) // 2 for e in edits)
    lines = [f"VOX ColdFire half, {datetime.datetime.now():%Y-%m-%d %H:%M}",
             f"stock MAIN OS {len(stock):,} B (sha256 of the .syx checked)",
             f"{len(edits)} edits, {size} B in section 3; {len(code['guards'])} guards; replays to the compose output byte for byte",
             f"RAM chunk at {built['chunk']['load']:#010x}: {len(built['chunk']['code']):,} B "
             f"(room to {VP.CHUNK_END:#010x}: {VP.CHUNK_END - VP.LOAD:,} B)",
             f"table loader at {VLB.LOAD:#010x}: {len(loader['chunks'][0][1]):,} B; packed tables at "
             f"{loader['chunks'][1][0]:#010x}: {len(loader['chunks'][1][1]):,} B ({loader['figures']['tables']:,} B unpacked, "
             f"sha256 {loader['figures']['sha256'][:16]}); hooks {', '.join(f'{e[0]:#010x}' for e in loader['edits'])}",
             f"vox_code.json sha256 {hashlib.sha256(path.read_bytes()).hexdigest()}",
             "", "slot  knob  record  min..max  default"]
    lines += [f"{s:4}  {VP.SLOT_KNOB[s]:4}  {VP.SLOT_RECORD[s]:6}  {VP.RANGES[VP.SLOT_RECORD[s]][0]:#06x}.."
              f"{VP.RANGES[VP.SLOT_RECORD[s]][1]:#06x}  {VP.DEFAULTS[s]:#06x}" for s in range(25, 65)]
    lines += ["", "edits:"] + [f"  {e['va']:#010x} {len(e['new']) // 2:4} B  {e['what']}" for e in edits]
    (out / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:7]))
    print(f"wrote {path.relative_to(PROJECT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
