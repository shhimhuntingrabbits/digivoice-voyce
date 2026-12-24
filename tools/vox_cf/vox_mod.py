"""VOX as a dnfw mod: machine type 5 in Waverider's place (stage 5.4/5.5, 2026-12-15).

Not on the instrument. Applied by `tools/vox_cf/build_vox.py`, which registers this module in dnfw's
mod registry at run time (the clone in external/ is never edited) **in place of** dnfw's `waverider`
mod (dnfw's author agreed: VOX takes Waverider's slot, and the two are incompatible mods).

**Source.** dnfw's `src/dnfw/mods/waverider.py` (angellinares/dn2_firmware_explore, commit 3e0a73f931,
AGPL-3.0-or-later), copied and cut down: no +Drive chunk, no table loader queue. See CREDITS.md.

Sections written:
- **MAIN OS (3):** the edits in a `vox_code.json` written by `gen_vox_code.py` (every edit's stock
  bytes checked first), one platform CODE chunk in RAM (VOX's pages), and the hook bus's
  subscriptions and machine count, as Waverider's. Since stage 5.5 (2026-12-16) also the table loader's
  two CODE chunks (its code at 0x467F0000, the packed tables at 0x46C00000) when the json has them
  (`"load"`), and its RAM in `ram()`.
- **The DSP boot stream (7):** only when `configure(section7=...)` gives a builder (stage 5.5); without
  it section 7 stays stock (the ColdFire-only image the emulator checks in 5.4 use).
"""

from __future__ import annotations

import json
import pathlib
import sys

PROJECT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "external" / "dn2_firmware_explore" / "src"))

from dnfw.mods import RAM, Extent, ModError, Result, bus, platform   # noqa: E402
from dnfw.image import bootstream                                     # noqa: E402

ID = "vox"
NAME = "VOX, a vocal synthesis machine (in Waverider's place)"
SUMMARY = "VOX in MACHINE SEL: five pages of 40 knobs driving Digivoice's vocal engine on the DSP."
DEVICE = 0x15
MAIN_OS, DSP_STREAM = 3, 7
BASE = 0x40000400
DESTGROUP_SITE, DESTGROUP_DISPLACED = 0x400DBCE8, 10

SPEC: dict = {}
_SECTION7 = None            # callable(stock section 7) -> (new section 7, [(what, load, length)], inserted?)
NOT_RAM: tuple = ()


def configure(code_json: pathlib.Path, section7=None) -> None:
    global SPEC, _SECTION7
    SPEC.clear()
    SPEC.update(json.loads(pathlib.Path(code_json).read_text()))
    _SECTION7 = section7


def extents(firmware=None, area_length: int = 0, stream_length: int = 0) -> list[Extent]:
    out = [Extent(MAIN_OS, e["va"] - BASE, len(e["new"]) // 2, e["what"],
                  displaced=e["va"] == DESTGROUP_SITE) for e in SPEC["edits"]]
    out += platform.extents(area_length)
    if _SECTION7 is None:
        return out
    stream = None
    if firmware is not None:
        section = firmware.container.find(DSP_STREAM)
        stream = section.unpack() if section is not None else None
    if stream is None:
        out.append(Extent(DSP_STREAM, 0, 836_956, "the DSP boot stream, rebuilt"))
        return out
    _, sites, _ = _SECTION7(stream)
    for what, load, length in sites:
        out += [Extent(DSP_STREAM, at, n, f"section 7: {what}")
                for at, n in bootstream.spans(stream, load, length) if at is not None]
    walked = bootstream.walk(stream)
    final = walked.final.offset
    first = [x for x in walked.blocks if x.offset < final and x.code >> 8 & bootstream.FLAG_FIRST][-1]
    out.append(Extent(DSP_STREAM, first.offset, bootstream.HEADER,
                      "section 7: the second application's FIRST header, its ARGUMENT grown by VOX's blocks"))
    out.append(Extent(DSP_STREAM, final, max(stream_length, len(stream)) - final,
                      "section 7: VOX's blocks, inserted before the final block, and the final block after them"))
    return out


def ram() -> list[Extent]:
    chunk = SPEC["chunk"]
    out = [Extent(RAM, chunk["load"], len(bytes.fromhex(chunk["code"])),
                  "VOX's SYN pages: code, descriptors, labels, names"),
           Extent(RAM, SPEC["layout"]["set_ctx"], 4,
                  "the parameter setter's mark: the machine type of the track being set (MIDI)")]
    out += [Extent(RAM, r["at"], r["bytes"], r["what"]) for r in SPEC.get("load", {}).get("ram", [])]
    return out


def _main_os(original: bytes) -> bytes:
    if len(original) < SPEC["stock_length"]:
        raise ModError(f"MAIN OS is {len(original):,} B, shorter than {SPEC['stock_length']:,}: not DN2 1.11")
    for g in SPEC["guards"]:
        want = bytes.fromhex(g["bytes"])
        at = g["va"] - BASE
        if original[at:at + len(want)] != want:
            raise ModError(f"0x{g['va']:08x} ({g['what']}) is not stock")
    content = bytearray(original)
    for e in SPEC["edits"]:
        old, new = bytes.fromhex(e["stock"]), bytes.fromhex(e["new"])
        at = e["va"] - BASE
        if bytes(content[at:at + len(old)]) != old:
            raise ModError(f"0x{e['va']:08x} ({e['what']}) is not stock, or another mod already wrote there")
        content[at:at + len(new)] = new
    return bytes(content)


def apply(firmware) -> Result:
    cf = firmware.container.find(MAIN_OS)
    if cf is None:
        raise ModError("image has no MAIN OS")
    main_os = cf.unpack()
    if main_os is None:
        raise ModError("MAIN OS did not depack")
    main_os, others = platform.split(main_os)
    chunk = SPEC["chunk"]
    code = platform.area.CodeChunk(chunk["load"], bytes.fromhex(chunk["code"])).pack()
    layout = SPEC["layout"]
    content = platform.join(_main_os(main_os), others + [
        (platform.area.CODE, code),
        *((platform.area.CODE, platform.area.CodeChunk(c["load"], bytes.fromhex(c["code"])).pack())
          for c in SPEC.get("load", {}).get("chunks", [])),
        platform.displace(DESTGROUP_SITE, DESTGROUP_DISPLACED, layout["vx_group_displaced"]),
        bus.subscribe(b"PSLT", layout["vx_slot_id"]),
        bus.subscribe(b"PCCI", layout["vx_cc_id"]),
        bus.subscribe(b"PNRI", layout["vx_nrpn_id"]),
        bus.contribute(b"MACH", 1)])
    area_length = len(content) - platform.STOCK_LENGTH
    payloads = {MAIN_OS: content}
    notes = [f"MACHINE SEL offers {SPEC['names'][0]} after SWARMER (type {SPEC['new_type']}; VOX's five pages)",
             f"{len(SPEC['edits'])} edits in section 3, {1 + len(SPEC.get('load', {}).get('chunks', []))} CODE "
             "chunks in the platform's area"]
    stream_length = 0
    if _SECTION7 is not None:
        ds = firmware.container.find(DSP_STREAM)
        stream = ds.unpack() if ds is not None else None
        if stream is None:
            raise ModError("no DSP boot stream")
        section7, _, _ = _SECTION7(stream)
        payloads[DSP_STREAM] = section7
        stream_length = len(section7)
        notes.append(f"section 7 {len(stream):,} -> {len(section7):,} B (VOX's DSP blocks)")
    return Result(payloads=payloads, extents=extents(firmware, area_length, stream_length), notes=notes)
