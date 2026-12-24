"""The load counters usbprobe reads, on VOX's section 7: the idle stub (vx_idle) and the block counter (vx_count).

    python -B tools\\vox_cf\\vox_idle_check.py [--eng tools\\vox_cf\\eng_<stamp>] [--instructions 240000]

Why: the stage 7 hardware sheet reads VOX's DSP load with dnfw's `tools/dn2sharc_load.py --idle` and `--peak`.
Those read reply words 1-4 (idle cycles, block count, overruns, longest stretch), which only the idle stub and the
block counter write. VOX's build generates its own copies of them (`vox_engine.py`, idle_source / count_source),
so this checks that they do what dnfw's do, before the owner relies on the numbers.

Part 1 is dnfw's `scripts/sharc_idle_load_check.py` (angellinares/dn2_firmware_explore, AGPL-3.0-or-later, commit
3e0a73f931) run on VOX's section 7: its clock feed, its model of the stub and its checks are imported unchanged; only
the addresses differ (VOX's state words, VOX's vx_idle entry and the instruction after its `R8 = EMUCLK`).
Part 2 runs 6 firmware blocks with VOX's section 7 (tables loaded) and checks reply word 2 of both reply pages holds
the block count, halves swapped, after every block. digikit (ElekLabs, AGPL-3.0-or-later) is the emulator.
Writes a new tools/vox_cf/idlechk_<stamp>/report.txt.
"""
from __future__ import annotations

import argparse
import datetime
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
DIGIKIT = PROJECT / "external" / "digikit"
STOCK = PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx"
EMU_OUT = PROJECT / "tools" / "sharc_emu" / "out"
NATIVE = PROJECT / "tools" / "sharc_native" / "shared-core" / "target" / "release" / "sharc_native.dll"

sys.dont_write_bytecode = True
os.environ.setdefault("DNFW_SHARC_NATIVE_LIB", str(NATIVE))
os.environ["DNFW_DIGIKIT_SHARC"] = str(DIGIKIT)
sys.path[:0] = [str(DNFW / "src"), str(DNFW / "scripts"), str(HERE)]
sys.path.append(str(PROJECT / "tools" / "pyvenv_digikit" / "Lib" / "site-packages"))

import vox_engine as E                            # noqa: E402
import vox_tables as VT                           # noqa: E402

H = E._H()
EMUCLK_INDEX = 8          # idle_source: 4 saves, 4 pass-count instructions, then `R8 = EMUCLK;` (all 48-bit, .NOCOMPRESS)


def setup():
    import importlib
    for name in ("sharc_waverider_render", "sharc_waverider_voice", "sharc_waverider_m3", "sharc_waverider_m4",
                 "sharc_waverider_m5"):
        mod = importlib.import_module(name)
        if hasattr(mod, "OUT"):
            mod.OUT = EMU_OUT
        if hasattr(mod, "IMAGE"):
            mod.IMAGE = STOCK
    import sharc_waverider_m5 as g
    import sharc_idle_load_check as ic
    return g, ic


def sw16(v: int) -> int:
    return ((v << 16) | (v >> 16)) & 0xFFFFFFFF


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=None)
    ap.add_argument("--instructions", type=int, default=240_000)
    a = ap.parse_args()
    g, ic = setup()
    m2 = g.m2
    spec = E.load_spec(a.eng)
    lay = spec["layout"]
    S = lambda k: lay["STATE"] + spec["state"][k]           # noqa: E731
    reply1 = tuple(r + 4 for r in E.REPLY)
    reply2 = tuple(r + 8 for r in E.REPLY)
    reply3 = tuple(r + 12 for r in E.REPLY)
    reply4 = tuple(r + 16 for r in E.REPLY)
    idle_sw = spec["idle_sw"]
    at_clock = idle_sw + 3 * (EMUCLK_INDEX + 1)

    dk = g.m1.Digikit(DIGIKIT)
    g.fx.bind(str(DIGIKIT / "tools"))
    stock = g.m1.dn2_section7(STOCK)
    data = VT.tables()
    sec = E.section7(stock, spec, "chip", extra_blocks=[(VT.AREA + VT.TABLES_OFFSET, data), (VT.AREA, VT.header(data))],
                     check_size=False)
    image = g.Image(dk, sec)
    out = HERE / f"idlechk_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    rows = [f"VOX's load counters (usbprobe's reply words 1-4), {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"engine {pathlib.Path(spec['folder']).name} (chip variant, the one in the build); vx_idle sw {idle_sw:#x}, "
            f"after EMUCLK sw {at_clock:#x}; vx_count sw {spec['count_sw']:#x}"]
    checks: dict[str, bool] = {}

    # Part 1: the idle stub, dnfw's method
    tops, pcs, fed = [], set(), []
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        snap, m2mach = g.snapshot_path(dk, stock, pathlib.Path(tmp))
        init = g.init_on(snap, m2mach, image)
        i7 = m2.word_reg(init, "I7")
        r = init.fresh_call(ic.dsp.IDLE_RETURN_SW,
                            regs={"I5": 0x2D0608, "R15": 1, "I6": i7, "I7": i7 - 16, **ic.SENTINELS},
                            return_address=ic.dsp.IDLE_RETURN_SW)

        def at_top(runner):
            tops.append({k: m2.word_reg(runner, k) for k in ic.SENTINELS})

        def feed(runner):
            now = ic.clock(len(fed), fed[-1] if fed else 0)
            fed.append(now)
            runner.state.uregs[g.fx.UREG_CODES["R8"]] = g.fx.Const(now)

        f = g.fixups({ic.dsp.IDLE_RETURN_SW: at_top, idle_sw: lambda runner: pcs.add("stub"), at_clock: feed})
        used, res = 0, None
        while used < a.instructions:
            res = g.fx.run(r, ic.PASS_LIMIT, f, stop_at={ic.dsp.IDLE_RETURN_SW})
            used += res[2]
            if res[0] != "stop":
                break
        st = r.state
        wd = lambda adr: m2.word(st, adr) or 0               # noqa: E731
        passes, total = wd(S("i_pass")), wd(S("i_idle"))
        overruns, longest, count = wd(S("i_over")), wd(S("i_max")), wd(S("i_win"))
        w1, w3, w4 = [wd(x) for x in reply1], [wd(x) for x in reply3], [wd(x) for x in reply4]
    want = sum(d for d in ((b - x) & 0xFFFFFFFF for x, b in zip(fed, fed[1:])) if d < ic.THRESHOLD) & 0xFFFFFFFF
    m = ic.model(fed[:passes])
    lengths = [ic.START] + [ic.stretch(n // 2) for n in range(2, passes, 2)]
    frames = sum(1 for d in lengths if d >= ic.FRAME)
    closed = len(lengths) // ic.WINDOW
    rows.append(f"part 1: run {res[0] if res else None} after {used} instructions; loop tops {len(tops)}, passes {passes}, "
                f"idle total {total} (want {want}); overruns {overruns} longest {longest} stretches {count} "
                f"(model {m['overruns']} / {m['longest']} / {m['count']}, windows closed {m['windows']})")
    rows.append(f"  reply word 1 {w1[0]:#010x}/{w1[1]:#010x}  word 3 {w3[0]:#010x}/{w3[1]:#010x}  "
                f"word 4 {w4[0]:#010x}/{w4[1]:#010x}")
    checks.update({
        "idle loop goes round and the run stops at its top": len(tops) >= 10 and res is not None and res[0] == "stop",
        "vx_idle ran and counts every pass": "stub" in pcs and abs(passes - (len(tops) - 1)) <= 1,
        "R8-R11 unchanged at every return to the top": bool(tops) and all(t == ic.SENTINELS for t in tops),
        "idle total = sum of the short steps (wrap handled)": total == want > 0,
        "reply word 1 of both pages = idle total, halves swapped": w1[0] == w1[1] == sw16(total) != 0,
        "overruns, longest, count as dnfw's model": (overruns, longest, count) == (m["overruns"], m["longest"], m["count"]),
        "overruns counted (frame-long stretches)": overruns == frames >= 2,
        "reply word 3 of both pages = overruns, halves swapped": w3[0] == w3[1] == sw16(overruns) != 0,
        "reply word 4 of both pages = closed window's longest, halves swapped":
            closed >= 1 and m["word4"] is not None and w4[0] == w4[1] == sw16(m["word4"]),
    })

    # Part 2: the block counter, through the firmware's per-block routine
    import sharc_native                            # noqa: PLC0415
    from dnfw import sharcemu                      # noqa: PLC0415
    m3, m4 = g.m3, g.m4
    vi, frames_in = H.frames_input(H.FRAMES_DIR / "presets.vxf")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        snap, m2mach = g.snapshot_path(dk, stock, pathlib.Path(tmp))
        init = g.init_on(snap, m2mach, image)
        eng = sharc_native.Engine(sharcemu.native_library(), image.memory, init)
        ok_blocks, seen = True, []
        for k in range(6):
            eng.block_call(frames_in[k][1])
            res2 = eng.run(8_000_000, {}, m4.UNPACK_RETURN)
            ret = res2[0] == "halt" and res2[1].pc_sw == m4.UNPACK_RETURN
            blocks = m2.word(eng.state, S("blocks")) or 0
            w2 = [m2.word(eng.state, x) or 0 for x in reply2]
            seen.append((ret, blocks, w2))
            ok_blocks &= ret and blocks == k + 1 and w2[0] == w2[1] == sw16(k + 1)
    rows.append("part 2: per block (returned, block count, reply word 2 both pages): "
                + "; ".join(f"{int(x)} {b} {w[0]:#010x}/{w[1]:#010x}" for x, b, w in seen))
    checks["reply word 2 of both pages = block count (1 per block), halves swapped, every block returns"] = ok_blocks

    rows += [f"  {'ok  ' if v else 'FAIL'} {k}" for k, v in checks.items()]
    verdict = "PASS" if all(checks.values()) else "FAIL"
    rows.append(f"{verdict} {sum(checks.values())}/{len(checks)}")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
