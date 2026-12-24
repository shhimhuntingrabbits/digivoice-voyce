"""Voyce stage 2: the +Drive store builds (Digivoice, session 37, 2026-12-20). The singer load test plus Voyce's store and one part of the sound bank.

    python -B tools\\vox_cf\\vy_build.py gen   --part N      # tools/vox_cf/voyce_store/code_<stamp>_pN/ (N = 0: the read-only look, 1..4: a part)
    python -B tools\\vox_cf\\vy_build.py build --part N      # gates, then firmware/builds/Digivoice_voycelook_1.11_<stamp>.syx (N = 0)
                                                           #   or Digivoice_voycepart<N>_1.11_<stamp>.syx, and `dnfw check`
    python -B tools\\vox_cf\\vy_build.py all                 # gen and build all five, one after the other

What each build is: the load test build 261220-093611 that is on the unit now (its DSP half vseng_261220-093528, pinned; VOX's pages; the eight mods), with
- the sound cut to two singers (vy_data.py: KEEP), so the part fits;
- csrc/vy_load.c (vs_load.c plus one call) and csrc/vy_store.c linked together in the loader's chunk at 0x467F0000;
- the part file (data/voice_packs/voice_chip_bank_261220-120445/partN.vsb, padded with zeros to whole sectors) as one more platform CODE chunk at VY_PART;
- RAM for the store: the part, a 192 KB read buffer, the header copies.
The read-only look (N = 0) carries no part, and its image has no call to the stock write routine at all (vy_store_gate.py checks that).

Every output goes into tools/vox_cf/voyce_store/. Nothing of the load test's or VOX's own files is edited: the modules that differ are swapped in memory, as
vs_build.py does. Never shared (house rule 3); flashed only by the owner with docs/test_sheets/voyce_store_test_261220_instructions.md.
Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later) as build_vox.py does. See CREDITS.md."""
from __future__ import annotations
import argparse, contextlib, datetime, hashlib, io, json, pathlib, struct, sys, zlib
HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "voyce_store"
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vs_engine as S                             # noqa: E402
import vs_data as D                               # noqa: E402
import vy_data as Y                               # noqa: E402
import vox_tables as VT                           # noqa: E402

BANK = PROJECT / "data" / "voice_packs" / "voice_chip_bank_261220-120445"
DSP = HERE / "vseng_261220-093528"                # the DSP half of build 261220-093611, the one on the unit
SOURCES = [HERE / "csrc" / "vy_load.c", HERE / "csrc" / "vy_store.c"]
VY_PART = 0x46D00000                              # the part file, a platform CODE chunk (up to 0x46D30000)
VY_PART_ROOM = 0x30000
VY_BUF = 0x46D40000                               # the store's read buffer, 192 KB
VY_BUF_BYTES = 0x30000
VY_HDR = 0x46D70000                               # the two header copies read, then the current one: 1,536 B
VY_HDR_BYTES = 0x600
REGION, REGION_SECTORS = 0x700000, 0x2000


def part_file(n: int) -> bytes:
    """part N's file, checked as FORMAT.md says: 'VSB1', N, its length, its CRC-32"""
    b = (BANK / f"part{n}.vsb").read_bytes()
    magic, num, _, length, crc, version = struct.unpack_from(">4sHHIII", b, 0)
    if magic != b"VSB1" or num != n or length != len(b) or crc != zlib.crc32(b[28:]) or version < 1:
        raise SystemExit(f"part{n}.vsb does not check out")
    if len(b) > VY_PART_ROOM:
        raise SystemExit(f"part{n}.vsb is {len(b):,} B, more than the {VY_PART_ROOM:,} B of room")
    return b


def patch(n: int) -> None:
    import vox_load_build as VLB                  # noqa: PLC0415
    from dnfw.patch import cbuild                 # noqa: PLC0415
    E = S.E
    VT.tables, VT.cf_chunk = Y.tables, lambda: (lambda img, f: (img, {**f, "sha256": hashlib.sha256(Y.tables()).hexdigest()}))(*Y.chunk())
    stock_defines = VLB.defines
    part = part_file(n) if n else b""

    def defines():
        return {**stock_defines(), "VS_NS": f"{D.NS}u", "VY_PART_NO": str(n), "VY_PART": f"{VY_PART:#x}u" if n else "0x10u",
                "VY_PART_BYTES": f"{len(part)}u" if n else "28u", "VY_BUF": f"{VY_BUF:#x}u", "VY_HDR": f"{VY_HDR:#x}u"}

    def build(stock: bytes, base_va: int) -> dict:
        """vox_load_build.build, with two sources, the store's entries, the part chunk and the store's RAM"""
        entries = VLB.ENTRIES + ["vy_store", "vy_store_poll"]
        linked = cbuild.build(SOURCES, base=VLB.LOAD, entries=entries, defines=defines())
        if linked.bss:
            raise VLB.LoadBuildError(f"the loader and store have {linked.bss} bytes of BSS; nothing zeroes it")
        image = linked.image + bytes(-len(linked.image) % 4)
        if VLB.LOAD + len(image) > VLB.LIMIT:
            raise VLB.LoadBuildError(f"the loader ends at {VLB.LOAD + len(image):#x}, past {VLB.LIMIT:#x}")
        packed, figures = VT.cf_chunk()
        edits = []
        for va, want, sym, op, what in (
                (VLB.FRAME_SITE, VLB.FRAME_STOCK, "vx_frame_hook", "4ef9",
                 "the audio ISR, before the stock send: the frame or a sound chunk (vx_frame_hook, dnfw's wr_frame_hook), then on at 0x40025eb2"),
                (VLB.POLL_SITE, VLB.POLL_STOCK, "vx_poll", "4eb9",
                 "the UI loop's redraw test: Voyce's +Drive store (vy_store_poll), the sound loader, then isDirty as stock")):
            got = stock[va - base_va:va - base_va + len(want)]
            if got != want:
                raise VLB.LoadBuildError(f"{va:#010x} is {got.hex()}, not stock {want.hex()}")
            new = bytes.fromhex(op) + linked.symbols[sym].to_bytes(4, "big")
            edits.append((va, want, new, what))
        chunks = [(VLB.LOAD, image, "the load test's sound loader and Voyce's +Drive store"), (VT.CF_PACKED, packed, "the load test's sound, packed (two singers)")]
        ram = [(VLB.LOAD, len(image), "the sound loader and Voyce's store (csrc/vy_load.c, csrc/vy_store.c): code and .data"),
               (VT.CF_PACKED, len(packed), "the load test's sound, packed (vy_data.chunk)"),
               (VT.CF_QUEUE, VLB.QUEUE_BYTES, "the sound loader's 16 chunks of 2,688 B"),
               (VT.CF_TABLES, figures["tables"], "the load test's sound, unpacked at start-up"),
               (VY_BUF, VY_BUF_BYTES, "Voyce's store: its read buffer"),
               (VY_HDR, VY_HDR_BYTES, "Voyce's store: the header copies")]
        if n:
            padded = part + bytes(-len(part) % 512)
            chunks.append((VY_PART, padded, f"Voyce's sound bank, part {n} (part{n}.vsb, padded to whole sectors)"))
            ram.append((VY_PART, len(padded), f"Voyce's sound bank, part {n}, as the store writes it"))
        spans = sorted((a, a + k, w) for a, k, w in ram)
        for (a0, a1, w0), (b0, b1, w1) in zip(spans, spans[1:]):
            if b0 < a1:
                raise VLB.LoadBuildError(f"{w0} and {w1} overlap")
        if spans[0][0] < 0x466B74D0 or spans[-1][1] > 0x47000000:
            raise VLB.LoadBuildError("the RAM leaves 0x466b74d0..0x47000000")
        from dnfw.mods import platform as _platform                      # noqa: PLC0415
        for x in _platform.ram():
            for a, k, w in ram:
                if a < x.end and x.start < a + k:
                    raise VLB.LoadBuildError(f"{w} overlaps dnfw's platform RAM: {x.what}")
        figures = {**figures, "part": n, "part_bytes": len(part), "part_sha256": hashlib.sha256(part).hexdigest() if n else "",
                   "all_symbols": {k: [v, linked.kinds.get(k, "?")] for k, v in sorted(linked.symbols.items())}}
        return {"edits": edits, "chunks": chunks, "ram": ram, "symbols": {k: linked.symbols[k] for k in entries}, "figures": figures}

    VLB.build, VLB.SOURCE = build, SOURCES[1]
    inner = E.section7

    def section7(stock, spec, variant="", extra_blocks=(), check_size=True):
        keep, E.spans = E.spans, S.spans
        try:
            return inner(stock, spec, "", extra_blocks, check_size)
        finally:
            E.spans = keep
    E.section7, E.load_spec, E.newest = section7, S.load_spec, lambda: DSP


def gen(n: int) -> pathlib.Path:
    import gen_vox_code as G                      # noqa: PLC0415
    G.HERE = OUT
    before = set(OUT.glob("code_*"))
    rc = G.main()
    if rc:
        raise SystemExit(f"gen_vox_code exit {rc}")
    new = sorted(set(OUT.glob("code_*")) - before)[-1]
    named = new.with_name(f"{new.name}_p{n}")
    new.rename(named)                             # a name of its own: the part it carries
    return named


def build(n: int, code_dir: pathlib.Path) -> tuple[int, pathlib.Path]:
    import build_vox as B, vox_mod, vox_ram_gate, vox_shift_gate, vy_store_gate    # noqa: PLC0415,E401
    code = code_dir / "vox_code.json"
    spec = S.load_spec(DSP)
    ok, rows = vox_ram_gate.gate(code)
    if not ok:
        raise SystemExit("\n".join(rows) + "\nRAM gate fails: nothing built")
    found, k = vox_shift_gate.shifts(DSP, "chip")
    if not k or vox_shift_gate.judge(found) or any(s[6] for s in found):
        raise SystemExit("D19 byte gate fails: nothing built")
    store_rows, store_ok = vy_store_gate.gate(code, n)
    if not store_ok:
        raise SystemExit("\n".join(store_rows) + "\nstore gate fails: nothing built")
    print(f"RAM gate PASS; D19 byte gate PASS ({k} instructions walked); store gate PASS")
    stock7 = lambda stock: (S.E.section7(stock, spec), S.E.site_loads(), True)     # noqa: E731
    vox_mod.configure(code, stock7)
    B.cli_mods.REGISTRY[vox_mod.ID] = vox_mod
    stamp = f"{datetime.datetime.now():%y%m%d-%H%M%S}"
    name = "voycelook" if n == 0 else f"voycepart{n}"
    syx = PROJECT / "firmware" / "builds" / f"Digivoice_{name}_1.11_{stamp}.syx"
    if syx.exists():
        raise SystemExit(f"{syx} exists")
    rep = OUT / f"build_{stamp}_p{n}"
    rep.mkdir()
    log, rc = [f"code {code.relative_to(PROJECT)}", f"dsp {DSP.relative_to(PROJECT)}", f"part {n}", *rows, *store_rows], 0
    for argv in (["mods", "apply", str(B.STOCK)] + [x for m in B.MODS for x in ("--mod", m)] + ["-o", str(syx)], ["check", str(syx), "--stock", str(B.STOCK)]):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = B.dnfw_main.main(argv)
        log += ["$ dnfw " + " ".join(argv), buf.getvalue(), f"exit {rc}"]
        print(buf.getvalue()[-3000:])
        if rc:
            break
    if syx.exists():
        log.append(f"{syx.name} {syx.stat().st_size:,} B sha256 {hashlib.sha256(syx.read_bytes()).hexdigest()}")
        print(log[-1])
        meta = json.loads(code.read_text())
        (rep / "build.json").write_text(json.dumps({"syx": str(syx.relative_to(PROJECT)), "part": n, "code": str(code.relative_to(PROJECT)),
                                                    "symbols": meta["load"]["symbols"], "tables": meta["load"]["tables"],
                                                    "sha256": hashlib.sha256(syx.read_bytes()).hexdigest()}, indent=1) + "\n")
    (rep / "report.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    print(f"report {rep.relative_to(PROJECT)}/report.txt; exit {rc}")
    return rc, syx


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["gen", "build", "all"])
    ap.add_argument("--part", type=int, choices=range(5), default=None)
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    parts = range(5) if a.what == "all" else [a.part]
    if None in parts:
        raise SystemExit("--part 0..4")
    rc = 0
    if a.what == "all":
        import subprocess                         # noqa: PLC0415
        for n in parts:
            for step in ("gen", "build"):
                rc = rc or subprocess.run([sys.executable, "-B", __file__, step, "--part", str(n)]).returncode
        return rc
    for n in parts:
        patch(n)
        if a.what in ("gen", "all"):
            code_dir = gen(n)
        else:
            code_dir = sorted(OUT.glob(f"code_*_p{n}/vox_code.json"))[-1].parent
        if a.what in ("build", "all"):
            r, _ = build(n, code_dir)
            rc = rc or r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
