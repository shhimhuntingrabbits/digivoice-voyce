"""VOX's engine inside the firmware, in digikit's SHARC runner (stage 5.5 part 2, 2026-12-16): section 7 with the engine,
the firmware's own per-block routine, the build's entry jump and VOX's 16-voice loop.

    python -B tools\\vox_cf\\sharc_vox_engine.py [--eng tools\\vox_cf\\eng_<stamp>] [--frames N] [--scen a,b]

From the engine-init snapshot (dnfw's Milestone 2 post-init snapshot, cached in tools/sharc_emu/out/ since stage 3),
re-pointed at a test section 7: `vox_engine.section7(stock, variant="emu")` (the core copy: digikit has no MDMA) plus
vox_data.bin at DDR AREA + 0x1000 and, where said, its header at AREA (what the ColdFire's load leaves; the load itself
is sharc_vox_load.py's gate). Each block is one call of the per-block routine sw 0x1c2712 on a frame (dnfw's
`sharc_waverider_m5.run_blocks` method, digikit's native engine with dnfw's host fix-ups), to its final RETURN.
Writes a NEW folder tools/vox_cf/dspeng_<stamp>/ with report.txt. Exit 0 = PASS.

| step | must hold |
|---|---|
| A no tables | header absent, a VOX row playing notes (the presets scenario): the loop is entered every block (entry jump, vx_count), no kernel runs (the 'nomagic' count = blocks), the VOX row's track buffer is 32 zeros after the loop, its HEAD stays (1, 0, 0), its store untouched, every non-VOX row's buffer unchanged by the loop |
| B frames | header present, the first N frames of each of stage 5.3's five scenarios through the firmware: after the loop (sw 0x1c944c) the VOX row's track buffer = the C's 32 outputs, bit for bit; the budget and note count in P and the voice's HEAD as the C's; the whole record in the store after every frame the voice sounded in (the C's, but the assembly's own words); non-VOX rows' buffers unchanged by the loop; every block returns |
| C stock rows | a frame with no VOX row (the firmware's init sound as FM Tone on track 0, triggered; the other rows MIDI) for 6 blocks on stock's section 7 and on VOX's: all 16 track buffers at the end of every block identical (the loop leaves the stock engines' work alone) |

The note-start budget of a frame comes from the loop's state word 'budget' (4 in the image); the scenarios' frames carry
the budget the C's 16-voice driver had left at this voice, so this gate writes it there before each block.

Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): sharc_waverider_m5/m4's set-up, snapshot and
block call, imported unchanged (output folder pointed at our tree, as sharc_vox_load.py does); digikit (ElekLabs/
digikit, AGPL-3.0-or-later): the emulator. See CREDITS.md.
"""
from __future__ import annotations

import argparse
import datetime
import os
import pathlib
import struct
import sys
import time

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
    return g


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=None)
    ap.add_argument("--frames", type=int, default=120, help="frames of each scenario in step B")
    ap.add_argument("--scen", default=",".join(H.FRAME_SCEN))
    ap.add_argument("--variant", choices=["emu", "meas"], default="emu",
                    help="emu (core copy, default) or meas (emu + the cycle counters, 2026-12-17)")
    a = ap.parse_args()
    g = setup()
    m2, m3, m4 = g.m2, g.m3, g.m4
    spec = E.load_spec(a.eng)
    lay, P = spec["layout"], spec["layout"]["P"]
    S = lambda k: lay["STATE"] + spec["state"][k]           # noqa: E731
    dk = g.m1.Digikit(DIGIKIT)
    g.fx.bind(str(DIGIKIT / "tools"))
    import sharc_native                            # noqa: PLC0415  (after fx.bind)
    from dnfw import sharcemu                      # noqa: PLC0415
    stock = g.m1.dn2_section7(STOCK)
    data = VT.tables()
    tables = [(VT.AREA + VT.TABLES_OFFSET, data)]
    img_hdr = g.Image(dk, E.section7(stock, spec, a.variant, extra_blocks=tables + [(VT.AREA, VT.header(data))],
                                     check_size=False))
    img_nohdr = g.Image(dk, E.section7(stock, spec, a.variant, extra_blocks=tables, check_size=False))
    img_stock = g.Image(dk, stock)
    out = HERE / f"dspeng_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    rows = [f"VOX engine inside the firmware's per-block routine, {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"engine {pathlib.Path(spec['folder']).name} (variant {a.variant}); recordings {H.FRAMES_DIR.name}"]
    snap, m2mach = g.snapshot_path(dk, stock, out)
    offs, slot_words = H.record_slot_offsets()
    skip = {offs["scan_tab"]}
    for rg in H.asm_word_ranges():
        skip |= set(rg)
    results = {}
    t0 = time.time()

    def engine(image):
        init = g.init_on(snap, m2mach, image)
        return sharc_native.Engine(sharcemu.native_library(), image.memory, init)

    def block(eng, frame, tap):
        """One block; TAP collects the track buffers at the dispatch, at the loop's entry and at the resume."""
        w = lambda a: m2.word(eng.state, a) or 0   # noqa: E731

        def at_dispatch(r):
            tap["ptr"] = [w(g.V.TRACK_BUFFERS + 4 * t) for t in range(16)]

        def bufs():
            return [[w(tap["ptr"][t] + 4 * k) for k in range(32)] for t in range(16)]

        def at_loop(r):
            tap["loops"] = tap.get("loops", 0) + 1
            tap["before"] = bufs()

        def at_resume(r):
            tap["after"] = bufs()
            tap["p"] = [w(P + 4 * k) for k in range(30)]

        hooks = {m3.DISPATCH: at_dispatch, spec["loop_sw"]: at_loop, E.RESUME_SW: at_resume}
        eng.block_call(frame)
        res = eng.run(8_000_000, hooks, m4.UNPACK_RETURN)
        tap["ok"] = res[0] == "halt" and res[1].pc_sw == m4.UNPACK_RETURN
        tap["why"] = "" if tap["ok"] else f"{res[1].reason if res[0] == 'halt' else res[0]}"
        tap["n"] = res[2]
        tap["final"] = bufs() if tap["ok"] else None
        return tap

    # A: no tables
    vi, frames = H.frames_input(H.FRAMES_DIR / "presets.vxf")
    eng = engine(img_nohdr)
    nblk = 30
    ret_bad, loud_bad, changed_bad = [], [], []
    store0 = spec["store"] + spec["store_stride"] * vi
    for f in range(nblk):
        tap = block(eng, frames[f][1], {})
        if not tap["ok"] or tap.get("loops") != 1:
            ret_bad.append(f"block {f}: {tap['why'] or 'loop entered ' + str(tap.get('loops'))}")
            break
        if any(tap["after"][vi]):
            loud_bad.append(f)
        if [tap["before"][t] for t in range(16) if t != vi] != [tap["after"][t] for t in range(16) if t != vi]:
            changed_bad.append(f)
    hd = [m2.word(eng.state, lay["HEAD"] + 12 * vi + 4 * k) for k in range(3)]
    nm = m2.word(eng.state, S("nomagic"))
    st = [m2.word(eng.state, store0 + 4 * k) for k in range(8)]
    checks = {"loop entered once every block, all return": not ret_bad, "VOX row silent": not loud_bad,
              "non-VOX rows untouched": not changed_bad, f"nomagic count = {nblk}": nm == nblk,
              "HEAD stays (1, 0, 0)": hd == [1, 0, 0], "store untouched": not any(st)}
    rows.append(f"A no tables, presets frames 0..{nblk - 1} (voice {vi}, notes on): "
                + ", ".join(f"{k} {'ok' if v else 'FAIL'}" for k, v in checks.items())
                + (f" ({'; '.join(ret_bad)})" if ret_bad else ""))
    results["A"] = all(checks.values())

    # B: frames with the tables
    allb = True
    for scen in [s for s in a.scen.split(",") if s]:
        vi, frames = H.frames_input(H.FRAMES_DIR / f"{scen}.vxf")
        cres = H.frames_c(H.FRAMES_DIR / f"{scen}_frames_c.bin")
        eng = engine(img_hdr)
        n = min(a.frames, len(frames))
        nbad, first, steps, starts, sounded, tb = 0, None, [], 0, 0, time.time()
        store = spec["store"] + spec["store_stride"] * vi
        hdv = lay["HEAD"] + 12 * vi
        for f in range(n):
            budget, fr = frames[f]
            eng.poke(S("budget"), budget)
            tap = block(eng, fr, {})
            head_c, outs_c, rec_c = cres[f]
            bad = []
            if not tap["ok"] or tap.get("loops") != 1:
                bad.append(f"block: {tap['why'] or 'loop entered ' + str(tap.get('loops'))}")
            else:
                steps.append(tap["n"])
                if tap["after"][vi] != list(outs_c):
                    k = next(i for i in range(32) if tap["after"][vi][i] != outs_c[i])
                    bad.append(f"output {k}: {tap['after'][vi][k]:#010x} vs {outs_c[k]:#010x}")
                if [tap["before"][t] for t in range(16) if t != vi] != [tap["after"][t] for t in range(16) if t != vi]:
                    bad.append("a non-VOX row's buffer changed in the loop")
                w = lambda a_: m2.word(eng.state, a_)   # noqa: E731
                got = (tap["p"][2], tap["p"][3], w(hdv + 4), w(hdv + 8))
                want = (head_c[3], head_c[5], head_c[8], head_c[9])
                if got != want:
                    bad.append(f"budget/notes/pend/pend_off {got} vs {want}")
                starts += bool(head_c[10])
                sounded += bool(head_c[11])
                if head_c[10] or head_c[11]:
                    if w(hdv) != rec_c[offs["done"]]:
                        bad.append(f"HEAD done {w(hdv)} vs {rec_c[offs['done']]}")
                    for k in range(slot_words):
                        if k not in skip and w(store + 4 * k) != rec_c[k]:
                            bad.append(f"store word {k}: {w(store + 4 * k):#010x} vs {rec_c[k]:#010x}")
                            break
            if bad:
                nbad += 1
                if first is None:
                    first = (f, bad[:3])
                if not tap["ok"]:
                    break
        rows.append(f"B {scen} (voice {vi}): frames 0..{n - 1} through the firmware, {nbad} differ"
                    + (f" (first: frame {first[0]}: {'; '.join(first[1])})" if first else "")
                    + f"; {starts} note starts, {sounded} sounding frames; per-block routine "
                    f"{min(steps) if steps else 0:,}-{max(steps) if steps else 0:,} instructions a block "
                    f"({time.time() - tb:.0f} s)")
        allb &= nbad == 0 and n > 0
    results["B"] = allb

    # C: stock rows alone, stock's section 7 against VOX's
    sound, machines = m4.init_sound(STOCK)
    live = bytes(m4.make_frame(sound, 0, trig=True, machine_params=machines.get(0)))
    quiet = bytes(m4.make_frame(sound, 0, trig=False, machine_params=machines.get(0)))
    seq = [live] + [quiet] * 5
    finals = {}
    for name, image in (("stock", img_stock), ("vox", img_hdr)):
        eng = engine(image)
        finals[name] = []
        for fr in seq:
            tap = block(eng, fr, {})
            finals[name].append(tap["final"] if tap["ok"] else None)
    loud = max((abs(struct.unpack("<f", struct.pack("<I", x))[0]) for blk in finals["stock"] if blk for x in blk[0]),
               default=0.0)
    same = finals["stock"] == finals["vox"] and None not in finals["stock"]
    rows.append(f"C stock rows (FM Tone on track 0, triggered, 6 blocks): all 16 track buffers identical on stock's and "
                f"VOX's section 7 at the end of every block: {same}; track 0's peak {loud:.4f} (not silence: "
                f"{loud > 1e-4})")
    results["C"] = same and loud > 1e-4

    passed = all(results.values())
    rows.append(f"{'PASS' if passed else 'FAIL'} {sum(results.values())}/{len(results)} ({time.time() - t0:.0f} s)")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
