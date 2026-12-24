"""Build a Digivoice image with VOX in Waverider's place, then run `dnfw check` against stock.

    python -B tools\\vox_cf\\build_vox.py [--code tools\\vox_cf\\code_<stamp>\\vox_code.json] [--dsp | --engine [--eng-build DIR]]

The base image's mods (scripts/build_base.ps1) with dnfw's `waverider` replaced by VOX (`vox_mod`,
registered into dnfw's mod registry at run time; nothing in external/ is edited). Without `--dsp`
section 7 stays stock (the ColdFire-only image of stage 5.4, for the emulator checks); with `--dsp`
VOX's table path goes in (stage 5.5 part 1, `vox_dsp.py`); with `--engine` the whole DSP half: the table path and
VOX's engine, chip variant (stage 5.5 part 2, `vox_engine.py`; build names `Digivoice_vox_...`).
With `--engine --variant emu` (2026-12-16, docs/vox_hw_diagnosis2_261216.md, fix plan step 1) the engine's "emu" variant:
the record copy is the core copy `engine/asm/vx_rec.asm` instead of MDMA, the code every emulator gate ran; everything
else is byte for byte the chip variant's (checked here before building). Build names `Digivoice_voxcore_...`: a
diagnostic build, to tell whether MDMA1 is why VOX was silent on the unit.
With `--engine --variant meas` (2026-12-17, step 2 of docs/vox_next_step_plan_261216.md) the "emu" build plus cycle
counters (tools/vox_cf/vox_meas.py): 22 calls and jumps of VOX's code go through counting stubs at 0x200E0000, and the
counts go out in reply word 6. Checked here before building: the record copy and every L1/L2 byte are the emu
variant's but the 22 retargeted instructions. Build names `Digivoice_voxmeas_...`: a diagnostic build.

Writes a NEW file in firmware/builds/ (never overwrites; never shared: house rule 3) and a NEW report
folder tools/vox_cf/build_<stamp>/ with the apply and check output. Exit 0 = built and `dnfw check`
has no FAIL.

Since 2026-12-16 it first runs two gates and builds nothing if either fails: `vox_ram_gate.py` (VOX's RAM against the
platform's, every included mod's, stock's and the stack's) and, with --engine, `vox_shift_gate.py` (trap D19 on the
linked engine's bytes).

Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): its `mods apply` and `check` commands.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import io
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(PROJECT / "external" / "dn2_firmware_explore" / "src"))
sys.path.insert(0, str(HERE))

from dnfw.cli import main as dnfw_main     # noqa: E402
from dnfw.cli import mods as cli_mods      # noqa: E402
import vox_mod                             # noqa: E402

STOCK = PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx"
MODS = ["lfolength", "degreetranspose", "arpscale", "arpplocks", "moddest", "fxmod", "vox", "usbprobe"]


def newest_code() -> pathlib.Path:
    found = sorted(HERE.glob("code_*/vox_code.json"))
    if not found:
        raise SystemExit("no tools/vox_cf/code_*/vox_code.json: run gen_vox_code.py first")
    return found[-1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--code", type=pathlib.Path, default=None)
    ap.add_argument("--dsp", action="store_true", help="put VOX's DSP blocks in section 7 (stage 5.5)")
    ap.add_argument("--dsp-build", type=pathlib.Path, default=None,
                    help="a tools/vox_cf/dsp_<stamp>/ folder from vox_dsp.py (default: the newest)")
    ap.add_argument("--engine", action="store_true", help="the table path and VOX's engine (stage 5.5 part 2)")
    ap.add_argument("--eng-build", type=pathlib.Path, default=None,
                    help="a tools/vox_cf/eng_<stamp>/ folder from vox_engine.py (default: the newest)")
    ap.add_argument("--variant", choices=["chip", "emu", "meas"], default="chip",
                    help="with --engine: chip (MDMA record copy, default), emu (core copy; diagnostic build voxcore) or "
                         "meas (emu + cycle counters; diagnostic build voxmeas)")
    a = ap.parse_args()
    if a.variant != "chip" and not a.engine:
        raise SystemExit("--variant needs --engine")
    code = a.code or newest_code()
    section7 = None
    if a.engine and a.dsp:
        raise SystemExit("--dsp or --engine, not both")
    if a.engine:
        import vox_engine                  # noqa: PLC0415
        section7 = vox_engine.section7_builder(a.eng_build, a.variant)
        if a.variant == "emu":
            # the emu variant must differ from the chip variant only in the record-copy slot (the first REC_SLOT bytes of
            # L2), so the chip variant's gates (D19 byte gate, stock-form audit, proofs) cover everything else
            sp = vox_engine.load_spec(a.eng_build)
            n = vox_engine.REC_SLOT
            l1c, l1e = bytes.fromhex(sp["l1_chip"]), bytes.fromhex(sp["l1_emu"])
            l2c, l2e = bytes.fromhex(sp["l2_chip"]), bytes.fromhex(sp["l2_emu"])
            if l1c != l1e or l2c[n:] != l2e[n:]:
                raise SystemExit("emu variant differs from chip outside the record-copy slot: nothing built")
            print(f"emu variant: L1 identical to chip ({len(l1e):,} B), L2 identical after the {n} B record-copy slot")
        if a.variant == "meas":
            # meas = emu but for the 22 retargeted sites, plus the counters' code beyond emu's L2 (vox_meas.py)
            import vox_meas                # noqa: PLC0415
            sp = vox_engine.load_spec(a.eng_build)
            l1e, l1m = bytes.fromhex(sp["l1_emu"]), bytes.fromhex(sp["l1_meas"])
            l2e, l2m = bytes.fromhex(sp["l2_emu"]), bytes.fromhex(sp["l2_meas"])
            sites = sp["meas"]["site_sw"]
            if len(sites) != len(vox_meas.SITES) or len(l1e) != len(l1m) or len(l2m) <= len(l2e):
                raise SystemExit("meas variant does not have the emu variant's shape: nothing built")
            def blank(blob: bytes, base: int) -> bytes:      # the 6 bytes of every site inside BLOB set to 0
                b = bytearray(blob)
                for sw in sites.values():
                    if 0 <= 2 * (sw - base) < len(b):
                        b[2 * (sw - base):2 * (sw - base) + 6] = bytes(6)
                return bytes(b)
            changed = sum(1 for sw in sites.values() for base, e_, m_ in
                          ((sp["bases"]["L1"], l1e, l1m), (sp["bases"]["REC"], l2e, l2m))
                          if 0 <= 2 * (sw - base) < len(e_) and e_[2 * (sw - base):2 * (sw - base) + 6]
                          != m_[2 * (sw - base):2 * (sw - base) + 6])
            if blank(l1e, sp["bases"]["L1"]) != blank(l1m, sp["bases"]["L1"]) \
                    or blank(l2e, sp["bases"]["REC"]) != blank(l2m[:len(l2e)], sp["bases"]["REC"]) or changed != len(sites):
                raise SystemExit("meas variant differs from emu outside its sites (or a site kept its bytes): nothing built")
            diff = list(sites)
            if any(l2m[len(l2e):sp["meas"]["ms_l2"] - sp["l2_range"][0]]):
                raise SystemExit("meas variant has bytes between emu's L2 code and the counters: nothing built")
            print(f"meas variant: L1/L2 = emu's but {len(diff)} changed 48-bit words, all at the {len(sites)} sites; "
                  f"counters {sp['meas']['ms_bytes']:,} B at {sp['meas']['ms_l2']:#x}")
    elif a.dsp:
        import vox_dsp                     # noqa: PLC0415
        section7 = vox_dsp.section7_builder(a.dsp_build)
    # 2026-12-16 (docs/vox_hw_diagnosis_261216.md): two gates before anything is built. VOX's RAM against the platform's,
    # every included mod's, stock's and the stack's (the V04 at 0x46E00060); the engine's shift bytes (trap D19)
    import vox_ram_gate                    # noqa: PLC0415
    ram_ok, ram_rows = vox_ram_gate.gate(pathlib.Path(code).resolve())
    if not ram_ok:
        print("\n".join(ram_rows))
        raise SystemExit("VOX's RAM gate fails: nothing built (tools/vox_cf/vox_ram_gate.py)")
    if a.engine:
        import vox_shift_gate              # noqa: PLC0415
        eng_dir = pathlib.Path(a.eng_build or vox_engine.newest()).resolve()
        found, _ = vox_shift_gate.shifts(eng_dir, a.variant)
        bad = vox_shift_gate.judge(found) + [s for s in found if s[6]]
        if bad:
            raise SystemExit(f"D19 byte gate fails on {eng_dir.name}: {bad}: nothing built (tools/vox_cf/vox_shift_gate.py)")
    vox_mod.configure(code, section7)
    cli_mods.REGISTRY[vox_mod.ID] = vox_mod
    if "waverider" in MODS:
        raise SystemExit("VOX replaces waverider")

    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    kind = {"chip": "vox", "emu": "voxcore", "meas": "voxmeas"}[a.variant] if a.engine else \
        (vox_dsp.KIND if a.dsp else "voxcf")   # voxtbl: table path only; vox: engine too
    out = PROJECT / "firmware" / "builds" / f"Digivoice_{kind}_1.11_{stamp}.syx"
    if out.exists():
        raise SystemExit(f"{out} exists")
    rep = HERE / f"build_{stamp}"
    rep.mkdir()
    argv = ["mods", "apply", str(STOCK)] + [x for m in MODS for x in ("--mod", m)] + ["-o", str(out)]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = dnfw_main.main(argv)
    eng = pathlib.Path(a.eng_build or vox_engine.newest()).resolve() if a.engine else None
    log = [f"code {code.relative_to(PROJECT)}",
           f"dsp {f'engine ({a.variant} variant) from ' + str(pathlib.Path(eng).relative_to(PROJECT)) if a.engine else ('table path' if a.dsp else 'no (stock section 7)')}",
           "$ dnfw " + " ".join(argv), buf.getvalue(), f"exit {rc}"]
    if rc == 0:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc2 = dnfw_main.main(["check", str(out), "--stock", str(STOCK)])
        text = buf.getvalue()
        log += [f"$ dnfw check {out.name} --stock {STOCK.name}", text, f"exit {rc2}"]
        fails = [ln for ln in text.splitlines() if ln.strip().startswith(("FAIL", "✗"))]
        rc = rc2 if rc2 else (1 if fails else 0)
        print(text)
    (rep / "report.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    print(f"{'built ' + str(out.relative_to(PROJECT)) if out.exists() else 'NOT built'}; report {rep.relative_to(PROJECT)}"
          f"/report.txt; exit {rc}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
