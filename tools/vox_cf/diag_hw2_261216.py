"""Why VOX stayed silent on the unit (second hardware run, 2026-12-16): PC-side evidence, reading only.

    python -B tools\\vox_cf\\diag_hw2_261216.py [--eng tools\\vox_cf\\eng_261216-174352] [--frames 400]

Writes a NEW folder tools/vox_cf/diaghw2_<stamp>/ with report.txt. Nothing is built, nothing is sent anywhere.

What it does (each a lead of docs/vox_hw_diagnosis2_261216.md):

E1 real frames end to end. Stage 5.4's ColdFire emulator run (tools/vox_cf/emu_261215-213919/defaults/frames.bin: every
   frame the ColdFire sent with MACHINE SEL VOX and TRIG 1 held, big-endian words) is byte-swapped into DSP order (dnfw's
   swap16) and run through the firmware's own per-block routine sw 0x1c2712 with the flashed engine (emu variant: core
   copy for MDMA) and VOX's tables in DDR, exactly as sharc_vox_engine.py's step B does with the C's frames. Reports per
   block: voice 0's HEAD, the note count, voice 0's track buffer peak, the per-block instruction count. Gate B never used
   the ColdFire's own frames; this does.
E2 instruction counts of the loop's cases, for the load reading: (a) no 'VXT1', (b) 'VXT1' and no VOX row, (c) a VOX row
   idle (no note), (d) a VOX row sounding, per block, from the same runs.

Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): sharc_waverider_m5/m4's set-up, snapshot, block call
and swap16, imported unchanged; digikit (ElekLabs/digikit, AGPL-3.0-or-later): the emulator. See CREDITS.md. Our own code
(Digivoice, AGPL-3.0-or-later); the set-up is copied from tools/vox_cf/sharc_vox_engine.py.
"""
from __future__ import annotations

import argparse
import datetime
import math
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
CF_FRAMES = HERE / "emu_261215-213919" / "defaults" / "frames.bin"
FRAME = 2688

sys.dont_write_bytecode = True
os.environ.setdefault("DNFW_SHARC_NATIVE_LIB", str(NATIVE))
os.environ["DNFW_DIGIKIT_SHARC"] = str(DIGIKIT)
sys.path[:0] = [str(DNFW / "src"), str(DNFW / "scripts"), str(HERE)]
sys.path.append(str(PROJECT / "tools" / "pyvenv_digikit" / "Lib" / "site-packages"))

import vox_engine as E                            # noqa: E402
import vox_tables as VT                           # noqa: E402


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


def cf_frames(path: pathlib.Path):
    d = path.read_bytes()
    n = len(d) // (8 + FRAME)
    return [d[i * (8 + FRAME) + 8:(i + 1) * (8 + FRAME)] for i in range(n)]


def f32(x: int) -> float:
    return struct.unpack("<f", struct.pack("<I", x & 0xFFFFFFFF))[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=HERE / "eng_261216-174352")
    ap.add_argument("--frames", type=int, default=400, help="frames from 100 before the note-on")
    ap.add_argument("--rec-nop", action="store_true",
                    help="E3: also run a VOX image whose record copy returns at once and copies nothing (what VOX does "
                         "if MDMA moves no data on silicon but reports done or error quickly)")
    ap.add_argument("--only", default="", help="semicolon list of image names to run (default all)")
    a = ap.parse_args()
    g = setup()
    m2, m3, m4 = g.m2, g.m3, g.m4
    spec = E.load_spec(a.eng)
    lay, P = spec["layout"], spec["layout"]["P"]
    S = lambda k: lay["STATE"] + spec["state"][k]           # noqa: E731
    dk = g.m1.Digikit(DIGIKIT)
    g.fx.bind(str(DIGIKIT / "tools"))
    import sharc_native                            # noqa: PLC0415
    from dnfw import sharcemu                      # noqa: PLC0415
    stock = g.m1.dn2_section7(STOCK)
    data = VT.tables()
    tables = [(VT.AREA + VT.TABLES_OFFSET, data)]
    img_hdr = g.Image(dk, E.section7(stock, spec, "emu", extra_blocks=tables + [(VT.AREA, VT.header(data))],
                                     check_size=False))
    img_nohdr = g.Image(dk, E.section7(stock, spec, "emu", extra_blocks=tables, check_size=False))
    img_stock = g.Image(dk, stock)
    images = [("stock", img_stock), ("vox, no tables", img_nohdr), ("vox, tables", img_hdr)]
    if a.rec_nop:
        # E3: vx_rec (the REC object at the start of L2) made a bare RTS: no copy at all, no wait
        from dnfw.image import sharc_object   # noqa: PLC0415
        rts = sharc_object.load_bytes(bytes.fromhex("0a3e00000000"))
        spec_nop = dict(spec)
        l2 = bytearray(bytes.fromhex(spec["l2_emu"]))
        l2[0:6] = rts
        spec_nop["l2_emu"] = l2.hex()
        images.append(("vox, tables, record copy does nothing",
                       g.Image(dk, E.section7(stock, spec_nop, "emu",
                                              extra_blocks=tables + [(VT.AREA, VT.header(data))], check_size=False))))
    if a.only:
        keep = {s.strip() for s in a.only.split(";")}
        images = [(n, i) for n, i in images if n in keep]
    out = HERE / f"diaghw2_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    rows = [f"VOX second hardware run, PC-side evidence, {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"engine {pathlib.Path(spec['folder']).name} (emu variant: core copy in place of MDMA); "
            f"real ColdFire frames {CF_FRAMES.relative_to(PROJECT)}"]
    snap, m2mach = g.snapshot_path(dk, stock, out)
    t0 = time.time()

    def engine(image):
        init = g.init_on(snap, m2mach, image)
        return sharc_native.Engine(sharcemu.native_library(), image.memory, init)

    def block(eng, frame):
        tap = {}
        w = lambda a_: m2.word(eng.state, a_) or 0   # noqa: E731

        def at_dispatch(r):
            tap["ptr"] = [w(g.V.TRACK_BUFFERS + 4 * t) for t in range(16)]

        def at_loop(r):
            tap["n_loop0"] = True

        def at_resume(r):
            tap["after"] = [[w(tap["ptr"][t] + 4 * k) for k in range(32)] for t in range(16)]

        hooks = {m3.DISPATCH: at_dispatch, spec["loop_sw"]: at_loop, E.RESUME_SW: at_resume}
        eng.block_call(frame)
        res = eng.run(8_000_000, hooks, m4.UNPACK_RETURN)
        tap["ok"] = res[0] == "halt" and res[1].pc_sw == m4.UNPACK_RETURN
        tap["n"] = res[2]
        return tap

    frames_be = cf_frames(CF_FRAMES)
    on_at = next(i for i, f in enumerate(frames_be) if f[34] << 8 | f[35])
    first = max(0, on_at - 100)
    seq = [g.swap16(f) for f in frames_be[first:first + a.frames]]
    rows.append(f"ColdFire frames: {len(frames_be)} captured; note-on bit (voice 0) in frame {on_at}; "
                f"running {first}..{first + len(seq) - 1}, swapped to DSP order")
    v = 0
    hd = lay["HEAD"] + 12 * v

    # E1 + E2: the three images on the same real frames
    res = {}
    for name, image in images:
        eng = engine(image)
        per = []
        for k, fr in enumerate(seq):
            tap = block(eng, fr)
            if not tap["ok"]:
                per.append(None)
                rows.append(f"  {name}: block {first + k} did not return")
                break
            peak = max(abs(f32(x)) for x in tap["after"][v]) if "after" in tap else float("nan")
            head = [m2.word(eng.state, hd + 4 * i) for i in range(3)] if name != "stock" else None
            notes = m2.word(eng.state, P + 12) if name != "stock" else None
            per.append((tap["n"], peak, head, notes))
        res[name] = per

    def idx(k):
        return first + k

    for name, per in res.items():
        ok = [p for p in per if p]
        before = [p for k, p in enumerate(per) if p and idx(k) < on_at]
        after = [p for k, p in enumerate(per) if p and idx(k) > on_at + 2]
        mk = lambda L: (min(x[0] for x in L), max(x[0] for x in L)) if L else (0, 0)   # noqa: E731
        pk_after = max((x[1] for x in after), default=0.0)
        rows.append(f"E1/E2 {name}: {len(ok)} blocks returned; per-block routine instructions before the note-on "
                    f"{mk(before)[0]:,}-{mk(before)[1]:,}, after {mk(after)[0]:,}-{mk(after)[1]:,}; voice 0's track "
                    f"buffer peak after the note-on {pk_after:.4f}")
        if name != "stock":
            for k in (on_at - 1, on_at, on_at + 1, on_at + 2, on_at + 10, on_at + 100, first + len(per) - 1):
                kk = k - first
                if 0 <= kk < len(per) and per[kk]:
                    n_, pk, head, notes = per[kk]
                    rows.append(f"    frame {k}: HEAD (done, pend, pend_off) {head}, note count {notes}, voice 0 peak "
                                f"{pk:.4f}, {n_:,} instructions")

    # the loop's own cost per case: VOX image minus stock, same frames
    if not all(k in res for k in ("stock", "vox, no tables", "vox, tables")):
        rows.append(f"({time.time() - t0:.0f} s)")
        (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
        print("\n".join(rows))
        return 0
    st, nh, th = res["stock"], res["vox, no tables"], res["vox, tables"]
    def delta(A, B, sel):
        ds = [A[k][0] - B[k][0] for k in range(min(len(A), len(B))) if A[k] and B[k] and sel(idx(k))]
        return (min(ds), sorted(ds)[len(ds) // 2], max(ds)) if ds else (0, 0, 0)
    pre = lambda i: i < on_at        # noqa: E731  (machine word 5 already on voice 0? see below)
    post = lambda i: i > on_at + 2   # noqa: E731
    d_nh = delta(nh, st, lambda i: True)
    d_pre = delta(th, st, pre)
    d_post = delta(th, st, post)
    rows.append(f"E2 the VOX loop's own instructions a block (VOX image minus stock, same frames; min/median/max): "
                f"no tables {d_nh}; tables, before the note-on {d_pre}; tables, voice 0 sounding {d_post}")
    mach_pre = [seq[k][148] | seq[k][149] << 8 for k in range(len(seq)) if idx(k) < on_at]
    rows.append(f"    voice 0's frame machine word before the note-on: {sorted(set(mach_pre))} (5 = VOX row, idle)")
    unit = 6666.67
    rows.append(f"    as load points at 1 cycle an instruction (1 point = {unit:,.0f} cycles): no tables "
                f"{16 * 0 + d_nh[1] / unit:.2f}, a VOX row idle + 15 others {d_pre[1] / unit:.2f}, "
                f"one VOX voice sounding + 15 others {d_post[1] / unit:.2f}")
    rows.append(f"({time.time() - t0:.0f} s)")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
