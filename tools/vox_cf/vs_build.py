"""The one-singer load test ("singtest", 2026-12-19): its ColdFire code, its build, and VOX's own gates run on it.

    python -B tools\\vox_cf\\vs_build.py gen                       # singtest/code_<stamp>/ (VOX's pages unchanged, csrc/vs_load.c, the recordings)
    python -B tools\\vox_cf\\vs_build.py build                     # gates, then firmware/builds/Digivoice_singtest_1.11_<stamp>.syx and `dnfw check`
    python -B tools\\vox_cf\\vs_build.py run <script.py> [args]    # one of VOX's gate scripts with this test's sound data and DSP half in VOX's place

Every output goes into tools/vox_cf/singtest/, so VOX's own "newest" folders are untouched. No VOX file is edited: the three modules that differ (tables, loader
source, DSP half) are swapped in memory here. A measuring build, not a finished engine; never shared (house rule 3), flashed only by the owner with the test sheet.
Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later) as build_vox.py does. See CREDITS.md."""
from __future__ import annotations
import contextlib, datetime, hashlib, importlib, io, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "singtest"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vs_engine as S                             # noqa: E402
import vs_data as D                               # noqa: E402
import vox_tables as VT                           # noqa: E402
PROJECT = HERE.parents[1]


def patch() -> None:
    import vox_load_build as VLB                  # noqa: PLC0415
    E = S.E

    def cf_chunk():
        img, f = D.chunk()
        return img, {**f, "sha256": hashlib.sha256(D.tables()).hexdigest()}
    VT.tables, VT.cf_chunk = D.tables, cf_chunk
    stock_defines = VLB.defines
    VLB.SOURCE = HERE / "csrc" / "vs_load.c"
    VLB.defines = lambda: {**stock_defines(), "VS_NS": f"{D.NS}u"}
    inner = E.section7

    def section7(stock, spec, variant="", extra_blocks=(), check_size=True):
        keep, E.spans = E.spans, S.spans
        try:
            return inner(stock, spec, "", extra_blocks, check_size)
        finally:
            E.spans = keep
    E.section7, E.load_spec, E.newest = section7, S.load_spec, S.newest


def newest_code() -> pathlib.Path:
    return sorted(OUT.glob("code_*/vox_code.json"))[-1]


def build() -> int:
    import build_vox as B, vox_mod, vox_ram_gate, vox_shift_gate    # noqa: PLC0415,E401
    code, eng = newest_code(), S.newest()
    spec = S.load_spec(eng)
    ok, rows = vox_ram_gate.gate(code)
    if not ok:
        raise SystemExit("\n".join(rows) + "\nRAM gate fails: nothing built")
    found, n = vox_shift_gate.shifts(eng, "chip")
    if not n or vox_shift_gate.judge(found) or any(s[6] for s in found):
        raise SystemExit("D19 byte gate fails: nothing built")
    print(f"RAM gate PASS; D19 byte gate PASS ({n} instructions walked, {len(found)} shifts)")
    stock7 = lambda stock: (S.E.section7(stock, spec), S.E.site_loads(), True)     # noqa: E731
    vox_mod.configure(code, stock7)
    B.cli_mods.REGISTRY[vox_mod.ID] = vox_mod
    stamp = f"{datetime.datetime.now():%y%m%d-%H%M%S}"
    syx = PROJECT / "firmware" / "builds" / f"Digivoice_singtest_1.11_{stamp}.syx"
    rep = OUT / f"build_{stamp}"
    rep.mkdir()
    log, rc = [f"code {code.relative_to(PROJECT)}", f"dsp {eng.relative_to(PROJECT)}"], 0
    for argv in (["mods", "apply", str(B.STOCK)] + [x for m in B.MODS for x in ("--mod", m)] + ["-o", str(syx)], ["check", str(syx), "--stock", str(B.STOCK)]):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = B.dnfw_main.main(argv)
        log += ["$ dnfw " + " ".join(argv), buf.getvalue(), f"exit {rc}"]
        print(buf.getvalue()[-6000:])
        if rc:
            break
    if syx.exists():
        log.append(f"{syx.name} {syx.stat().st_size:,} B sha256 {hashlib.sha256(syx.read_bytes()).hexdigest()}")
        print(log[-1])
    (rep / "report.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    print(f"report {rep.relative_to(PROJECT)}/report.txt; exit {rc}")
    return rc


def main() -> int:
    OUT.mkdir(exist_ok=True)
    patch()
    what = sys.argv[1]
    if what == "build":
        return build()
    m = importlib.import_module("gen_vox_code" if what == "gen" else pathlib.Path(sys.argv[2]).stem)
    sys.argv = [sys.argv[0]] + (sys.argv[3:] if what == "run" else [])
    m.HERE = OUT                                  # where it writes
    return m.main()


if __name__ == "__main__":
    raise SystemExit(main())
