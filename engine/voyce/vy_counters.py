"""Voyce stage 3 (2026-12-22): the load counters usbprobe reads, on Voyce's section 7. tools/vox_cf/vox_idle_check.py (ours, on dnfw's sharc_idle_load_check.py, angellinares/dn2_firmware_explore,
AGPL-3.0-or-later) run unchanged with Voyce's image in place of the first engine's.   python -B engine/voyce/vy_counters.py      -> engine/voyce/checks/idlechk_<time>/report.txt, exit 0 = PASS"""
import json, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools/vox_cf")]
import make_fw as M, vy_firmware as F, vox_idle_check as I, sharc_vox_engine as X      # noqa: E402,E401
spec = json.loads((M.newest() / "dsp.json").read_text(encoding="utf-8"))
spec.setdefault("state", M.E.STATE)
awake = (spec["layout"]["MISC"] + 12, b"\1\0\0\0")     # as if the first frame had been: it would wipe the header that is put in here beforehand (vy_link.py)
whole = M.section7(X.setup().m1.dn2_section7(X.STOCK), spec, F.blocks() + [awake], False)
I.HERE = HERE / "checks"
I.E.load_spec, I.E.section7 = (lambda *a: spec), (lambda *a, **k: whole)
raise SystemExit(I.main())
