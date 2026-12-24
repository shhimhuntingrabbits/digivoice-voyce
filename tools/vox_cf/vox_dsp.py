"""VOX's DSP half in section 7 (stage 5.5, 2026-12-16): assemble it ahead of time, and the section 7 builder.

    python -B tools\\vox_cf\\vox_dsp.py        # assemble, check, write a NEW tools/vox_cf/dsp_<stamp>/ (vox_dsp.json, report)

`section7_builder(folder)` (used by build_vox.py --dsp) reads a `dsp_<stamp>/vox_dsp.json` and returns the callable
vox_mod expects: stock section 7 -> (new section 7, [(what, load address, length)] of stock bytes it rewrote, True).

**What goes in today: the table path only** (owner, 2026-12-16: VOX's tables load at start-up over the frame link):
1. `engine/asm/vx_load.asm` (command 4, adapted from dnfw's load.asm) at `VX_LOAD_DM`, the first bytes of
   Waverider's L1 region (VOX takes Waverider's place);
2. the per-frame handler's command table, moved to `VX_CMD_TABLE` with eight entries (stock 0..3, `vx_load` at 4,
   5..7 case 0's code, where stock sends any command of 4 or more) and its two scratch words, zeroed;
3. the handler's two one-field patches, as dnfw's Waverider makes them: `i4 = 0x268a68` -> `i4 = VX_CMD_TABLE` and
   `r1 = lshift r2 by -2` -> `by -3` (both checked as stock first; the new `i4` is selas's own encoding, and the
   method is checked by assembling dnfw's own value and comparing with dnfw's committed bytes);
4. zeros over the header at DDR `AREA` (0x200 bytes), so no table is announced until the ColdFire sends one.

**Not yet** (needs the owner's decision on where VOX's 84 KB of code and ~25 KB of L1 data go: Waverider's L1 region
is 43.5 KB): the VOX engine itself (vx_frame and its kernels, the 16-voice loop, the entry jump at sw 0x1c9448, the
machine lookup's type 5), and dnfw's load-measuring stubs (block_count, idle_load). Until then a VOX track still
plays as stock's type-5 fallback (FM Tone), as in stage 5.4's image.

Adapted from dnfw's `src/dnfw/waverider/dsp.py` (angellinares/dn2_firmware_explore, commit 3e0a73f931,
AGPL-3.0-or-later): the stock-byte checks, the free-space check, `stream_blocks`, the moved command table and its
two patches, the upload-size limit; read from dnfw's module where it is a constant. See CREDITS.md.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
sys.dont_write_bytecode = True
sys.path.insert(0, str(DNFW / "src"))
sys.path.insert(0, str(HERE))

from dnfw.image import bootstream                 # noqa: E402
from dnfw.waverider import dsp as WD              # noqa: E402  (constants and stock checks only)
import vox_tables as VT                           # noqa: E402

# VOX's L1: Waverider's region (dnfw dsp.REGION) plus the 16 KB above it, up to the DM data cache; the table path
# takes its first 0x600 bytes.
# Owner, 2026-12-16 (late evening): VOX may use the extra 16 KB. dnfw ends its region at 0x2E8000 to clear a 32 KB DM
# cache as well; stock's start-up (sw 0xB8B93A, SHL1C_CFG |= 0x414141, size code 0) sets a 16 KB DM cache, which owns
# 0x2EC000..0x2EFFFF, and no later write enlarges it (dnfw docs/waverider-dsp-compare.md "The caches, from the primary
# source"; docs/waverider-dsp-silence.md "The startup cache configuration, decoded"). None of the seven other included
# mods writes DSP memory (they are ColdFire-only). Old version: vox_dsp_before_l1plus16k_261216.py.
DM_CACHE_16K = 0x2EC000                           # the lowest byte the 16 KB DM cache the start-up sets owns
VX_REGION = (WD.REGION[0], DM_CACHE_16K)          # (0x2DD600, 0x2EC000): 59,904 B
assert WD.REGION == (0x2DD600, 0x2E8000) and WD.REGION[1] <= VX_REGION[1] <= DM_CACHE_16K
VX_LOAD_DM = 0x2DD600                             # vx_load.asm (<= 0x400 bytes)
VX_LOAD_SW = VX_LOAD_DM // 2                      # 0x16eb00: the command table's entry 4
VX_CMD_TABLE = 0x2DDA00                           # 8 words
VX_SCRATCH = 0x2DDA20                             # vx_load.asm's sequence and checksum (written in its source)
VX_PLUMB_END = 0x2DDC00                           # the rest of the region is the engine's (not placed yet)
LOAD_SPAN = VX_CMD_TABLE - VX_LOAD_DM
KIND = "voxtbl"                                   # build names: the table path only, no engine yet (not for the instrument)
ASM = PROJECT / "engine" / "asm"


class VoxDspError(ValueError):
    pass


def command_table() -> bytes:
    c = WD.CMD_STOCK
    return struct.pack("<8I", *c, VX_LOAD_SW, c[0], c[0], c[0])


def _assembler():
    sys.path[:0] = [str(PROJECT / "scripts")]
    import vox_asm_check as H                     # noqa: PLC0415  (selas 2b26d3b through dnfw's wrapper)
    return H


def assemble(work: pathlib.Path) -> dict:
    """-> vx_load's code and the new `i4 =` instruction, both from selas; checks run on both."""
    H = _assembler()
    code, offs = H.assemble("vx_load", work)
    ok, rows = H.static_checks(code, offs, "vx_load")
    if not ok:
        raise VoxDspError("vx_load static checks: " + "; ".join(rows))
    if len(code) > LOAD_SPAN:
        raise VoxDspError(f"vx_load is {len(code)} bytes, past its {LOAD_SPAN}-byte span")
    # the moved table's base: selas's encoding of `I4 = <address>;`, its method checked on dnfw's own value
    import sharc_waverider_m3 as m3               # noqa: PLC0415
    from dnfw.image import sharc_object           # noqa: PLC0415
    H.CUR["work"] = work
    dnfw_i4 = sharc_object.load_bytes(m3._selas_line(f"I4 = {WD.CMD_TABLE_DM:#x};", work)[0])
    if dnfw_i4 != WD.TABLE_SITE_NEW:
        raise VoxDspError(f"selas gives {dnfw_i4.hex()} for dnfw's i4 = {WD.CMD_TABLE_DM:#x}, "
                          f"dnfw committed {WD.TABLE_SITE_NEW.hex()}")
    i4 = sharc_object.load_bytes(m3._selas_line(f"I4 = {VX_CMD_TABLE:#x};", work)[0])
    if len(i4) != 6 or i4[:2] != WD.TABLE_SITE_STOCK[:2]:
        raise VoxDspError(f"`I4 = {VX_CMD_TABLE:#x}` assembled as {i4.hex()}, not the stock instruction's form")
    # dnfw's own load.asm through the same wrapper: the instructions that differ from ours must be the ones we
    # changed (constants and jumps), every other instruction byte for byte the same
    dn_src = DNFW / "csrc" / "waverider" / "sharc" / "load.asm"
    dn_be, dn_offs = m3._selas(dn_src, work)
    dn_code = sharc_object.load_bytes(dn_be)
    return {"code": code, "offs": offs, "i4": i4, "rows": rows, "dnfw_load": dn_code, "dnfw_offs": dn_offs}


def compare_with_dnfw(ours: bytes, offs: list[int], theirs: bytes, toffs: list[int]) -> list[int]:
    """-> the instruction indexes whose bytes differ (same instruction count required)."""
    if len(offs) != len(toffs):
        raise VoxDspError(f"vx_load has {len(offs)} instructions, dnfw's load.asm {len(toffs)}")
    ends, tends = offs[1:] + [len(ours)], toffs[1:] + [len(theirs)]
    return [k for k in range(len(offs)) if ours[offs[k]:ends[k]] != theirs[toffs[k]:tends[k]]]


def spans(spec: dict) -> list[tuple[str, int, bytes]]:
    code = bytes.fromhex(spec["vx_load"])
    return [("vx_load.asm (command 4)", WD.dm_to_load(VX_LOAD_DM), code + bytes(LOAD_SPAN - len(code))),
            ("the moved command table and vx_load's scratch", WD.dm_to_load(VX_CMD_TABLE),
             command_table() + bytes(VX_PLUMB_END - VX_CMD_TABLE - 32)),
            ("the tables' header, zeros (no tables until the ColdFire sends them)", VT.AREA, bytes(VT.HEADER_ZEROS))]


def _check_free(stock: bytes, span_list) -> None:
    blocks = [b for b in bootstream.walk(stock).blocks if b.count]
    lo_l1, hi_l1 = WD.dm_to_load(VX_REGION[0]), WD.dm_to_load(VX_REGION[1])
    for what, at, payload in span_list:
        lo, hi = at, at + len(payload)
        if not (lo_l1 <= lo and hi <= hi_l1) and not (WD.DDR_REGION[0] <= lo and hi <= WD.DDR_REGION[1]):
            raise VoxDspError(f"{what} at {lo:#x} leaves VOX's L1 region {VX_REGION} and the DDR region {WD.DDR_REGION}")
        for b in blocks:
            if b.target < hi and lo < b.target + b.count:
                raise VoxDspError(f"{what} at {lo:#x}+{len(payload):#x} overlaps the stock block at "
                                  f"{b.target:#x}+{b.count:#x}")
    ordered = sorted((at, at + len(p), w) for w, at, p in span_list)
    for (a0, a1, w0), (b0, b1, w1) in zip(ordered, ordered[1:]):
        if b0 < a1:
            raise VoxDspError(f"{w0} and {w1} overlap")
    if VT.STORE < VT.AREA + VT.AREA_BYTES:
        raise VoxDspError("the voices' stores lie inside the load area")


def site_loads(spec: dict) -> list[tuple[str, int, int]]:
    return [("the command table's base", WD.sw_to_load(WD.TABLE_SITE_SW), 6),
            ("the command bound", WD.sw_to_load(WD.BOUND_SITE_SW), 6)]


def section7(stock: bytes, spec: dict) -> bytes:
    WD._check_stock(stock)
    if bootstream.read_span(stock, WD.sw_to_load(WD.TABLE_SITE_SW), 6) != WD.TABLE_SITE_STOCK:
        raise VoxDspError("sw 0x1c9d9f is not the stock `i4 = 0x268a68`")
    if bootstream.read_span(stock, WD.sw_to_load(WD.BOUND_SITE_SW), 6) != WD.BOUND_SITE_STOCK:
        raise VoxDspError("sw 0x1c9daa is not the stock `r1 = lshift r2 by -2`")
    if struct.unpack("<4I", bootstream.read_span(stock, WD.dm_to_load(0x268A68), 16)) != WD.CMD_STOCK:
        raise VoxDspError("the command table at 0x268a68 is not stock")
    added = spans(spec)
    _check_free(stock, added)
    out = bytearray(bootstream.insert_before_final(
        stock, b"".join(WD.stream_blocks(at, payload) for _, at, payload in added)))
    bootstream.write_span(out, WD.sw_to_load(WD.TABLE_SITE_SW), bytes.fromhex(spec["i4"]))
    bootstream.write_span(out, WD.sw_to_load(WD.BOUND_SITE_SW), WD.BOUND_SITE_NEW)
    result = bytes(out)
    walked = bootstream.walk(result)
    if not walked.complete or walked.stopped_at != len(result):
        raise VoxDspError(f"the result does not walk as a boot stream ({walked.reason})")
    WD.check_upload_size(result)
    return result


def newest() -> pathlib.Path:
    found = sorted(HERE.glob("dsp_*/vox_dsp.json"))
    if not found:
        raise SystemExit("no tools/vox_cf/dsp_*/vox_dsp.json: run vox_dsp.py first")
    return found[-1].parent


def load_spec(folder: pathlib.Path | None) -> dict:
    folder = folder or newest()
    spec = json.loads((folder / "vox_dsp.json").read_text(encoding="utf-8"))
    src = (ASM / "vx_load.asm").read_bytes()
    if hashlib.sha256(src).hexdigest() != spec["vx_load_sha256"]:
        raise SystemExit(f"engine/asm/vx_load.asm changed since {folder.name}: run vox_dsp.py again")
    return spec


def section7_builder(folder: pathlib.Path | None = None):
    spec = load_spec(folder)

    def build(stock: bytes):
        return section7(stock, spec), site_loads(spec), True
    return build


def main() -> int:
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    out = HERE / f"dsp_{stamp}"
    out.mkdir()
    work = out / "work"
    work.mkdir()
    a = assemble(work)
    differ = compare_with_dnfw(a["code"], a["offs"], a["dnfw_load"], a["dnfw_offs"])
    src_lines = [ln.split("//", 1)[0].strip() for ln in (ASM / "vx_load.asm").read_text(encoding="utf-8").splitlines()]
    instr = [t for t in src_lines if t and not t.startswith(".") and not t.endswith(":")]
    spec = {"what": "VOX's DSP half, the table path (stage 5.5)",
            "vx_load": a["code"].hex(), "vx_load_dm": VX_LOAD_DM, "vx_load_sw": VX_LOAD_SW,
            "vx_load_sha256": hashlib.sha256((ASM / "vx_load.asm").read_bytes()).hexdigest(),
            "cmd_table_dm": VX_CMD_TABLE, "scratch_dm": VX_SCRATCH, "i4": a["i4"].hex(),
            "area": VT.AREA, "area_bytes": VT.AREA_BYTES, "tables_offset": VT.TABLES_OFFSET, "store": VT.STORE}
    (out / "vox_dsp.json").write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    from dnfw.cli.files import read_image         # noqa: PLC0415
    from dnfw.firmware.load import load           # noqa: PLC0415
    stock = load(read_image(PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx")).container.find(7).unpack()
    s7 = section7(stock, spec)
    rows = [f"VOX DSP half (table path), {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"vx_load.asm: {len(a['code'])} bytes, {len(a['offs'])} instructions at DM {VX_LOAD_DM:#x} (sw {VX_LOAD_SW:#x}); "
            "static checks: pass",
            *("  " + r for r in a["rows"]),
            f"against dnfw's load.asm through the same wrapper: {len(a['offs'])} instructions each, "
            f"{len(differ)} differ, all where vx_load changes a constant or a jump:",
            *(f"  #{k}: {instr[k]}" for k in differ),
            f"moved command table at DM {VX_CMD_TABLE:#x}: " + " ".join(f"{w:#x}" for w in struct.unpack('<8I', command_table())),
            f"i4 patch: {WD.TABLE_SITE_STOCK.hex()} -> {a['i4'].hex()} (selas; its method gives dnfw's {WD.TABLE_SITE_NEW.hex()} "
            f"for {WD.CMD_TABLE_DM:#x}); bound patch {WD.BOUND_SITE_STOCK.hex()} -> {WD.BOUND_SITE_NEW.hex()}",
            f"header zeros at DDR {VT.AREA:#x}+{VT.HEADER_ZEROS:#x}; load area {VT.AREA:#x}..{VT.AREA + VT.AREA_BYTES:#x}",
            f"section 7 on stock: {len(stock):,} -> {len(s7):,} B (limit {WD.STREAM_LIMIT:,}); walks complete",
            f"vox_dsp.json sha256 {hashlib.sha256((out / 'vox_dsp.json').read_bytes()).hexdigest()}"]
    expected = {"R0 = 0x180000;", "R0 = 0x80600000;", "DM(0x2dda20) = R10;", "DM(0x2dda24) = R10;",
                "R2 = DM(0x2dda24);", "R2 = DM(0x2dda20);"}
    odd = [k for k in differ if instr[k] not in expected and "JUMP vx_load" not in instr[k]]
    if odd:
        rows.append("UNEXPECTED differences: " + ", ".join(f"#{k} {instr[k]}" for k in odd))
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    return 1 if odd else 0


if __name__ == "__main__":
    raise SystemExit(main())
