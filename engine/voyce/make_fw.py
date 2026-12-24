"""Voyce stage 3 (2026-12-22): the whole firmware image. The chip engine (vy_link.py), the sound loader and the read-only +Drive store (cf/vy_sound.c, tools/vox_cf/csrc/vy_store.c), the pages
(vy_pages.py, vy_panel.py), and the seven community mods, put together with dnfw.

    python -B engine/voyce/make_fw.py gen       # engine/voyce/fw/<time>/ : vox_code.json (every edit with the stock bytes it replaces), dsp.json, report.txt
    python -B engine/voyce/make_fw.py build     # the gates that need no emulator, then firmware/builds/Digivoice_voyce_1.11_<time>.syx and `dnfw check`

The gates: the RAM gate (nothing over dnfw's bus, a mod or stock), the shift bytes (D19), the store gate (no way to write the +Drive in this image). The rest: vy_firmware.py (sound chip),
vy_cf_emu.py (ColdFire), scripts/boot_check.ps1. Nothing here is for sharing (house rule 3); the owner flashes, with a test sheet.
A rewrite of tools/vox_cf's gen_vox_code.py, vox_load_build.py, vy_build.py and vs_engine.py (ours, from dnfw's Waverider scripts, angellinares/dn2_firmware_explore, commit 3e0a73f931,
AGPL-3.0-or-later). See CREDITS.md."""
from __future__ import annotations
import contextlib, datetime, hashlib, io, json, pathlib, struct, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
VC = PROJECT / "tools/vox_cf"
DNFW = PROJECT / "external/dn2_firmware_explore"
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(VC), str(DNFW / "src")]
import vy_link as L, vy_sound as SND, vy_pages as VP, vy_panel as PN                      # noqa: E402,E401
from dnfw.cli.files import read_image                 # noqa: E402
from dnfw.firmware.load import load                   # noqa: E402
from dnfw.patch import cbuild                         # noqa: E402
from dnfw.patch.assemble import assemble              # noqa: E402
from dnfw.waverider import coldfire as WCF, drive as WDR      # noqa: E402
E = L.E
FW = HERE / "fw"
STOCK = PROJECT / "firmware/stock/Digitone_II_OS1.11.syx"
STOCK_SHA256 = "2af43e65e3d8390b41c9f66222620f8cce027d73ed87db00c80b440f628472e0"
SOURCES = [HERE / "cf/vy_sound.c", VC / "csrc/vy_store.c"]
ENTRIES = ["vx_frame_hook", "vx_poll", "vy_sound", "vy_sound_poll", "vy_store", "vy_store_poll"]
QUEUE_BYTES = 16 * 2688


# -- the sound chip ----------------------------------------------------------------------------------------------------------------
def spans(spec: dict, variant: str = "") -> list:
    lay = spec["layout"]
    l1, l2 = bytes.fromhex(spec["l1"]), bytes.fromhex(spec["l2"])
    return E.VD.spans({"vx_load": spec["vx_load"]}) + [
        ("Voyce's L1 code", E.WD.dm_to_load(E.L1_CODE_DM), l1 + bytes(lay["STATE"] - E.L1_CODE_DM - len(l1))),
        ("Voyce's L1 data (zeros)", E.WD.dm_to_load(lay["STATE"]), bytes(E.L1_REGION[1] - lay["STATE"])),
        ("Voyce's L2 code, and room (zeros)", E.L2_RANGE[0], l2 + bytes(E.L2_RANGE[1] - E.L2_RANGE[0] - len(l2)))]


def section7(stock: bytes, spec: dict, extra_blocks=(), check_size: bool = True) -> bytes:
    keep, E.spans = E.spans, spans
    try:
        return E.section7(stock, spec, "", extra_blocks, check_size)
    finally:
        E.spans = keep


def dsp_spec(work) -> dict:
    s = L.load_spec()
    c = SND.load_command(E._H(), work)
    y = s["symbols"]
    return dict(s, vx_load=c["code"].hex(), i4=c["i4"].hex(), count_sw=y["vx_count."], idle_sw=y["vx_idle."], loop_sw=y["vx_loop."], rows=c["rows"], folder=pathlib.Path(s["folder"]).name)


# -- the ColdFire ------------------------------------------------------------------------------------------------------------------
def with_header(name: str, text: str, sources, **kw):
    with tempfile.TemporaryDirectory(prefix="vy_gen_", dir=HERE / "work") as t:
        (pathlib.Path(t) / name).write_text(text, encoding="ascii")
        return cbuild.build(sources, include=[pathlib.Path(t), DNFW / "csrc"], **kw)


def compile_page(header: str, *, base: int):
    k = with_header("vy_page_gen.h", header, [VP.C_SOURCE], base=base, entries=list(VP.C_ENTRIES))
    return k.image, k.symbols, k.bss


def loader(stock: bytes) -> dict:
    k = with_header("vy_gen.h", SND.c_header(), SOURCES, base=WDR.LOAD, entries=ENTRIES, defines=SND.defines())
    image = k.image + bytes(-len(k.image) % 4)
    packed = SND.packed()
    assert not k.bss and WDR.LOAD + len(image) <= WDR.LIMIT, (k.bss, len(image))
    edits = []
    for va, want, sym, op, what in ((WDR.FRAME_SITE, WDR.FRAME_STOCK, "vx_frame_hook", "4ef9", "the audio ISR, before the stock send: the frame or a sound chunk (dnfw's wr_frame_hook), then on at 0x40025eb2"),
                                    (WCF.POLL_SITE, WCF.POLL_STOCK, "vx_poll", "4eb9", "the UI loop's redraw test: the +Drive store's look, the sound loader, then isDirty as stock")):
        at = va - PN.BASE
        assert stock[at:at + len(want)] == want, hex(va)
        edits.append(dict(va=va, stock=want.hex(), new=(bytes.fromhex(op) + k.symbols[sym].to_bytes(4, "big")).hex(), what=what))
    ram = [(WDR.LOAD, len(image), "the sound loader and the read-only +Drive store: code and .data"), (SND.CF_PACKED, len(packed), "Voyce's tables, packed"),
           (SND.CF_QUEUE, QUEUE_BYTES, "the sound loader's 16 chunks of 2,688 B"), (SND.CF_TABLES, 4 * len(SND.tables().words), "Voyce's tables, unpacked; then one piece of sound at a time"),
           (SND.CF_BUF, SND.BUF_BYTES, "a part of the sounds as read from the +Drive"), (SND.CF_HDR, SND.HDR_BYTES, "the store's header copies")]
    return dict(edits=edits, chunks=[dict(load=WDR.LOAD, code=image.hex(), what="the sound loader and the read-only +Drive store"), dict(load=SND.CF_PACKED, code=packed.hex(), what="Voyce's tables, packed")],
                ram=[dict(at=a, bytes=n, what=w) for a, n, w in ram], symbols={n: k.symbols[n] for n in ENTRIES},
                tables=dict(packed=len(packed), tables=4 * len(SND.tables().words), all_symbols={n: [v, k.kinds.get(n, "?")] for n, v in sorted(k.symbols.items())}))


def sources() -> dict:
    F = [HERE / n for n in ("vy_sound.py", "vy_pages.py", "vy_panel.py", "vy_load.asm", "make_fw.py", "vy_tables.py")] + [VP.C_SOURCE, *SOURCES]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in F}


def gen() -> pathlib.Path:
    assert hashlib.sha256(STOCK.read_bytes()).hexdigest() == STOCK_SHA256, "not the owner's stock file"
    bad = VP.check()
    if bad:
        raise SystemExit("; ".join(bad))
    stock = load(read_image(STOCK)).container.find(3).unpack()
    b = PN.compose(stock, assemble, compile_page)
    ld = loader(stock)
    edits = sorted([e.to_json() for e in b["edits"]] + ld.pop("edits"), key=lambda e: e["va"])
    again = bytearray(stock)
    for i, e in enumerate(edits):
        old, new, at = bytes.fromhex(e["stock"]), bytes.fromhex(e["new"]), e["va"] - PN.BASE
        assert again[at:at + len(old)] == old, hex(e["va"])
        assert not i or edits[i - 1]["va"] + len(edits[i - 1]["new"]) // 2 <= e["va"], "two edits overlap"
        again[at:at + len(new)] = new
    want = bytearray(b["content"])
    for e in edits:
        if e["va"] in (WDR.FRAME_SITE, WCF.POLL_SITE):
            want[e["va"] - PN.BASE:e["va"] - PN.BASE + len(e["new"]) // 2] = bytes.fromhex(e["new"])
    assert again == want, "the edits do not give the composed image"
    code = dict(os="Digitone II 1.11", stock_length=len(stock), new_type=PN.NEW_TYPE, clone=PN.CLONE, names=[PN.LONG_NAME, PN.SHORT_NAME], edits=edits,
                guards=[dict(va=va, bytes=w, what=why) for va, w, why in PN.CF.GUARDS], layout=dict(sorted(b["layout"].items())), chunk=dict(load=b["chunk"]["load"], code=b["chunk"]["code"].hex()),
                load=ld, midi=dict(rows=[list(r) for r in VP.midi_rows()]),
                slots={str(s): dict(knob=k, record=VP.SLOT_RECORD[s], range=list(VP.RANGES[VP.SLOT_RECORD[s]]), default=VP.DEFAULTS[s]) for s, k in VP.SLOT_KNOB.items()},
                pages=[list(p) for p in VP.PAGE_KNOBS], sources=sources())
    out = FW / f"{datetime.datetime.now():%y%m%d-%H%M%S}"
    (out / "work").mkdir(parents=True)
    spec = dsp_spec(out / "work")
    (out / "vox_code.json").write_text(json.dumps(code, indent=1) + "\n", encoding="utf-8")
    (out / "dsp.json").write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    # the same bytes under the names tools/vox_cf/vox_shift_gate.py reads
    (out / "vox_engine.json").write_text(json.dumps(dict(vx_load=spec["vx_load"], bases=dict(L1=E.L1_CODE_SW, REC=0x200D0000 // 2), l1_chip=spec["l1"], l2_chip=spec["l2"])) + "\n", encoding="utf-8")
    R = [f"Voyce's firmware, {datetime.datetime.now():%Y-%m-%d %H:%M}", f"{len(edits)} edits in the main program, {sum(len(e['new']) // 2 for e in edits)} B; {len(code['guards'])} guards",
         f"pages at {VP.LOAD:#x}: {len(b['chunk']['code']):,} B, room to {VP.CHUNK_END:#x}", f"loader at {WDR.LOAD:#x}: {len(ld['chunks'][0]['code']) // 2:,} B; tables packed {ld['tables']['packed']:,} of {ld['tables']['tables']:,} B",
         f"chip engine {spec['folder']}", *spec["rows"], "", "place  knob  record  range  rest"]
    R += [f"{s:4}   {k:5} {VP.SLOT_RECORD[s]:5}   {VP.RANGES[VP.SLOT_RECORD[s]][0] >> 8}..{VP.RANGES[VP.SLOT_RECORD[s]][1] >> 8}  {VP.DEFAULTS[s] >> 8}" for s, k in VP.SLOT_KNOB.items()]
    R += ["", "edits:"] + [f"  {e['va']:#010x} {len(e['new']) // 2:4} B  {e['what']}" for e in edits]
    (out / "report.txt").write_text("\n".join(R) + "\n", encoding="utf-8")
    print("\n".join(R[:9]) + f"\n{out}")
    return out


def newest() -> pathlib.Path:
    f = sorted(FW.glob("*/vox_code.json"))[-1].parent
    if json.loads((f / "vox_code.json").read_text(encoding="utf-8"))["sources"] != sources() or json.loads((f / "dsp.json").read_text(encoding="utf-8"))["sources"] != L.sources():
        raise SystemExit(f"a source changed since fw/{f.name}: run vy_link.py and make_fw.py gen again")
    return f


def store_gate(G, code) -> tuple[list, bool]:
    """vy_store_gate's checks for an image that cannot write. One differs here, on purpose: its rule "the stock read only in vy_read" was for images whose only reader is the store; Voyce's loader reads
    too, in read_part and nowhere else. Every other row must pass as it is."""
    rows, _ = G.gate(code, 0)
    k = [i for i, r in enumerate(rows) if "(stock +Drive read)" in r]
    ch = json.loads(code.read_text(encoding="utf-8"))["load"]
    img, sy = bytes.fromhex(ch["chunks"][0]["code"]), ch["tables"]["all_symbols"]
    fn = sorted((v[0], n) for n, v in sy.items() if v[1] in "tT" and G.LOAD <= v[0] < G.LOAD + len(img))
    at = [G.LOAD + i for i in range(len(img) - 3) if img[i:i + 4] == G.READ.to_bytes(4, "big")]
    who = sorted(G.owner(a, fn) for a in at)
    good = len(k) == 1 and who == ["read_part", "vy_read"]
    rows[k[0]] = f"{'PASS' if good else 'FAIL'}  {G.READ:#x} (stock +Drive read) found {len(at)}x, in {who}; want once in the store's vy_read and once in the loader's read_part"
    return rows, all(r.startswith("PASS") for r in rows)


def build() -> int:
    import build_vox as B, vox_mod, vox_ram_gate, vox_shift_gate, vy_store_gate           # noqa: E401
    f = newest()
    code, spec = f / "vox_code.json", json.loads((f / "dsp.json").read_text(encoding="utf-8"))
    ok, rows = vox_ram_gate.gate(code)
    found, n = vox_shift_gate.shifts(f, "chip")
    size = sum(len(bytes.fromhex(spec[k])) for k in ("vx_load", "l1", "l2"))
    d19 = n > 5000 and not vox_shift_gate.judge(found) and not any(s[6] for s in found)
    srows, sok = store_gate(vy_store_gate, code)
    rows += [f"D19: {n:,} instructions walked in {size:,} B, {len(found)} shifts by a constant: {'PASS' if d19 else 'FAIL'}", *srows]
    if not (ok and d19 and sok):
        raise SystemExit("\n".join(rows) + "\na gate fails: nothing built")
    print("\n".join(rows[-6:]))
    vox_mod.ID, vox_mod.NAME, vox_mod.SUMMARY = "voyce", "Voyce, a voice machine (in Waverider's place)", "Voyce in MACHINE SEL: three pages of 24 knobs; its sounds come from the +Drive."
    vox_mod.configure(code, lambda stock: (section7(stock, spec), E.site_loads(), True))
    mods = ["voyce" if m == "vox" else m for m in B.MODS]
    B.cli_mods.REGISTRY["voyce"] = vox_mod
    stamp = f"{datetime.datetime.now():%y%m%d-%H%M%S}"
    syx = PROJECT / "firmware/builds" / f"Digivoice_voyce_1.11_{stamp}.syx"
    assert not syx.exists()
    log, rc = [f"code engine/voyce/fw/{f.name}", *rows], 0
    for argv in (["mods", "apply", str(STOCK)] + [x for m in mods for x in ("--mod", m)] + ["-o", str(syx)], ["check", str(syx), "--stock", str(STOCK)]):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = B.dnfw_main.main(argv)
        log += ["$ dnfw " + " ".join(argv), buf.getvalue(), f"exit {rc}"]
        print(buf.getvalue()[-3500:])
        if rc:
            break
    if syx.exists():
        h = hashlib.sha256(syx.read_bytes()).hexdigest()
        log.append(f"{syx.name} {syx.stat().st_size:,} B sha256 {h}")
        print(log[-1])
        (f / f"build_{stamp}.json").write_text(json.dumps(dict(syx=str(syx.relative_to(PROJECT)), sha256=h, exit=rc), indent=1) + "\n", encoding="utf-8")
    (f / f"build_{stamp}.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    print(f"exit {rc}; {f / f'build_{stamp}.txt'}")
    return rc


if __name__ == "__main__":
    raise SystemExit(build() if sys.argv[1:] == ["build"] else 0 if gen() else 1)
