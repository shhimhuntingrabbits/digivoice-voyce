"""The one-singer load test's DSP half ("singtest", 2026-12-19): the singers (engine/asm/vs_frame.asm) in VOX's place, with VOX's own loop and counters.

    python -B tools\\vox_cf\\vs_engine.py          # a NEW tools/vox_cf/vseng_<stamp>/ (vs_engine.json, report.txt)

From vox_engine.py (our own), kept: the table path in section 7 (vx_load.asm, the moved command table), the 16-voice loop, dnfw's block counter and idle timer
(reply words 1-4, read by dnfw's tools/dn2sharc_load.py), the entry and idle jumps, every stock-byte check. Left out: every VOX kernel, all of L2, MDMA. The singers' code
and all their state sit in the L1 region VOX uses (0x2DDC00..0x2EC000); the sound is read straight from DDR (stock's 16 KB data cache in between: what the test measures).
Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later) and selache's selas (GPL-3.0, tool only), as vox_engine.py does. See CREDITS.md."""
from __future__ import annotations
import datetime, hashlib, json, pathlib, struct, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vox_engine as E                            # noqa: E402
import vs_data as D                               # noqa: E402
import vs_gen as G                                # noqa: E402
WD, VD, VT = E.WD, E.VD, E.VT
ASM = E.ASM / "vs_frame.asm"
ITEMS = [("STATE", 0x100), ("HEAD", 192), ("P", 640), ("MIX", 4 * G.MIXW), ("OUTZ", 128), ("VS", 64 * G.VW)]


def layout(end_dm: int) -> dict:
    at, out = (end_dm + E.NOP_TAIL + 63) & ~63, {}
    for n, size in ITEMS:
        out[n] = at
        at = (at + size + E.GAP + 63) & ~63
    out["END"] = at
    return out


def text(lay: dict) -> str:
    return "\n".join([ASM.read_text(encoding="utf-8"), E.loop_source(lay), E.count_source(lay), E.idle_source(lay)])


def p_words(lay: dict) -> dict[int, int]:
    return {0: E.FRAME_COPY, 5: lay["VS"], 7: lay["MIX"], 14: D.BASE}


def link(H, work) -> dict:
    code, _ = E.assemble_text(H, text(layout(E.L1_CODE_DM + 0x2000)), "vs_pass1", work)
    lay = layout(E.L1_CODE_DM + len(code))
    t = text(lay)
    code, offs = E.assemble_text(H, t, "vs_l1", work)
    labels, _, _ = E.scan(t)
    sym = {lab: E.L1_CODE_SW + offs[k] // 2 for lab, k in labels.items() if k < len(offs)}
    return {"objs": {"L1": {"text": t, "code": code, "offs": offs, "labels": labels, "far": [], "base": E.L1_CODE_SW}}, "layout": lay, "symtab": sym}


def spans(spec: dict, variant: str = "") -> list:
    lay = spec["layout"]
    out = VD.spans({"vx_load": spec["vx_load"]})
    code = bytes.fromhex(spec["l1"])
    out.append(("the load test's L1 code", WD.dm_to_load(E.L1_CODE_DM), code + bytes(lay["STATE"] - E.L1_CODE_DM - len(code))))
    image = bytearray(E.L1_REGION[1] - lay["STATE"])
    put = lambda dm, w: struct.pack_into("<I", image, dm - lay["STATE"], w)     # noqa: E731
    put(lay["STATE"] + E.STATE["budget"], E.BUDGET)
    for v in range(16):
        put(lay["HEAD"] + 12 * v, 1)
    for k, w in p_words(lay).items():
        put(lay["P"] + 4 * k, w)
    out.append(("the load test's L1 data (zeros but for P and HEAD)", WD.dm_to_load(lay["STATE"]), bytes(image)))
    return out


def section7(stock: bytes, spec: dict, extra_blocks=(), check_size: bool = True) -> bytes:
    """vox_engine.section7 with this test's spans"""
    keep, E.spans = E.spans, spans
    try:
        return E.section7(stock, spec, "", extra_blocks, check_size)
    finally:
        E.spans = keep


def newest() -> pathlib.Path:
    found = sorted(HERE.glob("vseng_*/vs_engine.json"))
    if not found:
        raise SystemExit("no tools/vox_cf/vseng_*/: run vs_engine.py first")
    return found[-1].parent


def sources() -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ASM, E.ASM / "vx_load.asm", HERE / "vs_gen.py", HERE / "vs_const.py", HERE / "vs_data.py", HERE / "vox_engine.py", D.BANK)}


def load_spec(folder=None) -> dict:
    folder = pathlib.Path(folder or newest())
    spec = json.loads((folder / "vs_engine.json").read_text(encoding="utf-8"))
    if spec["sources"] != sources():
        raise SystemExit(f"a source changed since {folder.name}: run vs_engine.py again")
    spec["folder"] = str(folder)
    return spec


def section7_builder(folder=None):
    spec = load_spec(folder)
    return lambda stock: (section7(stock, spec), E.site_loads(), True)


def stock7() -> bytes:
    from dnfw.cli.files import read_image         # noqa: PLC0415
    from dnfw.firmware.load import load           # noqa: PLC0415
    return load(read_image(E.PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx")).container.find(7).unpack()


def main() -> int:
    H = E._H()
    out = HERE / f"vseng_{datetime.datetime.now():%y%m%d-%H%M%S}"
    (out / "work").mkdir(parents=True)
    work = out / "work"
    if ASM.read_text(encoding="utf-8") != G.source():
        raise SystemExit("engine/asm/vs_frame.asm is not what vs_gen.py writes: run vs_gen.py")
    a = VD.assemble(work)
    L = link(H, work)
    o, lay, sym = L["objs"]["L1"], L["layout"], L["symtab"]
    rows = [f"Load test singers (singtest), {datetime.datetime.now():%Y-%m-%d %H:%M}", f"L1 code {len(o['code']):,} B at {E.L1_CODE_DM:#x}; data {lay['STATE']:#x}..{lay['END']:#x} "
            f"({64 * G.VW:,} B of it the voices); L1 region ends {E.L1_REGION[1]:#x}: {E.L1_REGION[1] - lay['END']:,} B spare; L2: nothing", "  " + ", ".join(f"{k} {v:#x}" for k, v in lay.items())]
    ok = lay["END"] <= E.L1_REGION[1]
    for f_ok, r in (E.branch_check(H, L["objs"]), H.static_checks(o["code"], o["offs"], None), E.text_rows(H, "the whole L1 source", o["text"])):
        ok &= f_ok
        rows += r
    E.check_jump_encoding()
    spec = {"what": "the load test singers' DSP half", "sources": sources(), "vx_load": a["code"].hex(), "i4": a["i4"].hex(), "l1": o["code"].hex(), "layout": lay, "state": E.STATE,
            "count_sw": sym["vx_count."], "idle_sw": sym["vx_idle."], "loop_sw": sym["vx_loop."], "frame_sw": sym["vx_frame."], "grain_loop_sw": sym.get("vs_loop"), "symbols": sym}
    (out / "vs_engine.json").write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    (out / "vs_l1.asm").write_text(o["text"], encoding="utf-8")
    # the same bytes under the names vox_shift_gate.py reads (no L2 code here)
    (out / "vox_engine.json").write_text(json.dumps({"vx_load": a["code"].hex(), "bases": {"L1": E.L1_CODE_SW, "REC": 0x200D0000 // 2}, "l1_chip": o["code"].hex(), "l2_chip": ""}) + "\n", encoding="utf-8")
    stock = stock7()
    s7 = section7(stock, spec)
    rows += [f"section 7: {len(stock):,} -> {len(s7):,} B (limit {WD.STREAM_LIMIT:,}); walks complete", "PASS" if ok else "FAIL"]
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows) + f"\n{out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
