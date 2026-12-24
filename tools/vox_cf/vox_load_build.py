"""VOX's table loader on the ColdFire (stage 5.5, 2026-12-16): its code chunk, its data chunk, its two hooks.

Used by gen_vox_code.py. Owner, 2026-12-16: VOX's tables load at start-up over the frame link (vox_tables.py has why
and where). This builds:

- **the loader chunk** at `LOAD` (0x467F0000, Waverider's +Drive chunk address: VOX replaces Waverider, so that RAM
  is free in a VOX build): `csrc/vx_load.c` compiled by dnfw's cbuild (m68k GCC through WSL), no BSS allowed;
- **the packed tables** as a second platform CODE chunk at `vox_tables.CF_PACKED` (0x46C00000);
- **two hooks**, both dnfw's sites for Waverider (`dnfw.waverider.drive.FRAME_SITE`, `dnfw.waverider.coldfire.POLL_SITE`),
  each checked as stock first:
  - the audio ISR before the stock send (0x40025E82, `move.l 0x402876f8,%d0` -> `jmp vx_frame_hook`): the frame, or
    a table chunk in its place (dnfw's rule: only when this frame and the last sent carry no note events);
  - the UI loop's redraw test (0x4002E464, `jsr 0x4011d2f4` -> `jsr vx_poll`): the loader's UI work, then isDirty
    as stock.
- **RAM it uses** past the chunks (for the mod's `ram()`): the chunk queue at `vox_tables.CF_QUEUE` (16 x 2,688 B,
  Waverider's queue address) and the unpacked tables at `vox_tables.CF_TABLES` (1,153,568 B). All above the stock
  BSS end 0x466B74D0 and below the stack top 0x48000000 (dnfw docs/memory-map.md), clear of every dnfw mod's RAM
  but Waverider's, which VOX replaces.

Adapted from dnfw's `src/dnfw/waverider/drive.py` (angellinares/dn2_firmware_explore, commit 3e0a73f931,
AGPL-3.0-or-later): the chunk's build and checks, the frame hook's site and stock bytes. See CREDITS.md.
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
sys.path.insert(0, str(DNFW / "src"))
sys.path.insert(0, str(HERE))

from dnfw.patch import cbuild                     # noqa: E402
from dnfw.waverider import coldfire as WCF        # noqa: E402  (read-only: POLL_SITE)
from dnfw.waverider import drive as WDR           # noqa: E402  (read-only: FRAME_SITE, LOAD, LIMIT)
import vox_tables as VT                           # noqa: E402

SOURCE = HERE / "csrc" / "vx_load.c"
LOAD = WDR.LOAD                                   # 0x467F0000
LIMIT = WDR.LIMIT                                 # 0x46800000
ENTRIES = ["vx_frame_hook", "vx_poll", "vx_load"]
FRAME_SITE, FRAME_STOCK = WDR.FRAME_SITE, WDR.FRAME_STOCK
POLL_SITE, POLL_STOCK = WCF.POLL_SITE, WCF.POLL_STOCK
QUEUE_BYTES = 16 * 2688


class LoadBuildError(ValueError):
    pass


def defines() -> dict:
    return {"VX_PACKED": f"{VT.CF_PACKED:#x}u", "VX_TABLES": f"{VT.CF_TABLES:#x}u", "VX_QUEUE": f"{VT.CF_QUEUE:#x}u",
            "VX_TABLES_OFFSET": f"{VT.TABLES_OFFSET:#x}u", "VX_AREA_BYTES": f"{VT.AREA_BYTES:#x}u",
            "VX_MAGIC": f"{VT.MAGIC:#x}u", "VX_FORMAT": f"{VT.FORMAT}u"}


def build(stock: bytes, base_va: int) -> dict:
    """STOCK = the stock MAIN OS (loaded at BASE_VA) -> {"edits": [(va, stock, new, what)], "chunks": [(load, image,
    what)], "ram": [(address, bytes, what)], "symbols": {...}, "figures": {...}}."""
    linked = cbuild.build([SOURCE], base=LOAD, entries=ENTRIES, defines=defines())
    if linked.bss:
        raise LoadBuildError(f"the loader has {linked.bss} bytes of BSS; nothing zeroes it")
    image = linked.image + bytes(-len(linked.image) % 4)
    if LOAD + len(image) > LIMIT:
        raise LoadBuildError(f"the loader ends at {LOAD + len(image):#x}, past {LIMIT:#x}")
    packed, figures = VT.cf_chunk()
    edits = []
    for va, want, sym, op, what in (
            (FRAME_SITE, FRAME_STOCK, "vx_frame_hook", "4ef9",
             "the audio ISR, before the stock send: the frame or a VOX table chunk (vx_frame_hook, dnfw's "
             "wr_frame_hook), then on at 0x40025eb2"),
            (POLL_SITE, POLL_STOCK, "vx_poll", "4eb9",
             "the UI loop's redraw test: VOX's table loader (unpack, queue), then isDirty as stock")):
        got = stock[va - base_va:va - base_va + len(want)]
        if got != want:
            raise LoadBuildError(f"{va:#010x} is {got.hex()}, not stock {want.hex()}")
        new = bytes.fromhex(op) + linked.symbols[sym].to_bytes(4, "big")
        if len(new) != len(want):
            raise LoadBuildError(f"{sym}'s hook is {len(new)} bytes, the site {len(want)}")
        edits.append((va, want, new, what))
    end_packed = VT.CF_PACKED + len(packed)
    ram = [(LOAD, len(image), "VOX's table loader (csrc/vx_load.c): code and its .data state"),
           (VT.CF_PACKED, len(packed), "VOX's tables, packed (vox_tables.cf_chunk)"),
           (VT.CF_QUEUE, QUEUE_BYTES, "VOX's table loader: its 16 chunks of 2,688 B"),
           (VT.CF_TABLES, figures["tables"], "VOX's tables, unpacked at start-up")]
    spans = sorted((a, a + n, w) for a, n, w in ram)
    for (a0, a1, w0), (b0, b1, w1) in zip(spans, spans[1:]):
        if b0 < a1:
            raise LoadBuildError(f"{w0} and {w1} overlap")
    if spans[0][0] < 0x466B74D0 or spans[-1][1] > 0x47000000:
        raise LoadBuildError("the loader's RAM leaves 0x466b74d0..0x47000000")
    if end_packed > VT.CF_TABLES:
        raise LoadBuildError("the packed chunk runs into the unpacked tables")
    from dnfw.mods import platform as _platform                      # noqa: PLC0415
    for x in _platform.ram():                                        # 2026-12-16: never over the bus or data window
        for a, n, w in ram:
            if a < x.end and x.start < a + n:
                raise LoadBuildError(f"{w} ({a:#010x}+{n:#x}) overlaps dnfw's platform RAM: {x.what} "
                                     f"{x.start:#010x}..{x.end:#010x}")
    return {"edits": edits,
            "chunks": [(LOAD, image, "VOX's table loader"), (VT.CF_PACKED, packed, "VOX's tables, packed")],
            "ram": ram, "symbols": {k: linked.symbols[k] for k in ENTRIES}, "figures": figures}
