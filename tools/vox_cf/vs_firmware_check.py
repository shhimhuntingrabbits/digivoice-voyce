"""The load test singers inside the firmware (2026-12-20): whole section 7, the firmware's own per-block routine, in digikit's SHARC engine.

    python -B tools\\vox_cf\\vs_firmware_check.py [A|B1|B2|C]        # a NEW tools/vox_cf/singtest/dspeng_<stamp>/report.txt, exit 0 = PASS

A  sound data not loaded: the singers' tracks are silent, other tracks untouched, every block returns.
B  data loaded, against vs_ref.py bit for bit on all 16 track buffers: (1) four tracks at once, up to 16 singers; (2) the ColdFire's own frames (recorded 2026-12-16 by
   scripts/vox_sound_check.py cf: a VOX track, default knobs, knob turns, five presses on the panel), the singers knob (slot 37) set to 4 in some of them.
C  stock FM Tone on track 1 gives the same 16 track buffers on stock's section 7 and on this one.
The method and set-up are sharc_vox_engine.py's (ours, from dnfw's gates, AGPL-3.0-or-later; digikit, ElekLabs, AGPL-3.0-or-later)."""
from __future__ import annotations
import datetime, pathlib, struct, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vs_build as VB, vs_ref as R                # noqa: E402,E401
VB.patch()
import sharc_vox_engine as X                      # noqa: E402
E, VT, S = X.E, X.VT, VB.S
CF = HERE / "cfsound_261216-203722" / "run" / "frames.bin"


def main() -> int:
    g = X.setup()
    g = g[0] if isinstance(g, tuple) else g
    m2, m3, m4 = g.m2, g.m3, g.m4
    spec = S.load_spec()
    lay, dk = spec["layout"], g.m1.Digikit(X.DIGIKIT)
    g.fx.bind(str(X.DIGIKIT / "tools"))
    import sharc_native                           # noqa: PLC0415
    from dnfw import sharcemu                     # noqa: PLC0415
    stock, data = g.m1.dn2_section7(X.STOCK), VT.tables()
    tabs = [(VT.AREA + VT.TABLES_OFFSET, data)]
    img = {"no data": g.Image(dk, E.section7(stock, spec, extra_blocks=tabs, check_size=False)),
           "data": g.Image(dk, E.section7(stock, spec, extra_blocks=tabs + [(VT.AREA, VT.header(data))], check_size=False)), "stock": g.Image(dk, stock)}
    part = sys.argv[1] if len(sys.argv) > 1 else ""       # one part only, so the four can run side by side
    do = lambda k: part in ("", k)                # noqa: E731
    out = VB.OUT / f"dspeng{'_' + part if part else ''}_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    rows, res, t0 = [f"The singers inside the firmware's per-block routine, {datetime.datetime.now():%Y-%m-%d %H:%M}", f"engine {pathlib.Path(spec['folder']).name}"], {}, time.time()
    snap, mach = g.snapshot_path(dk, stock, out)

    def engine(k):
        return sharc_native.Engine(sharcemu.native_library(), img[k].memory, g.init_on(snap, mach, img[k]))

    def block(eng, frame):
        tap = {"loops": 0}
        w = lambda a: m2.word(eng.state, a) or 0  # noqa: E731
        bufs = lambda: [[w(p + 4 * k) for k in range(32)] for p in tap["ptr"]]     # noqa: E731

        def disp(r):
            tap["ptr"] = [w(g.V.TRACK_BUFFERS + 4 * t) for t in range(16)]

        def loop(r):
            tap["loops"] += 1
            tap["before"] = bufs()

        def resume(r):
            tap["after"] = bufs()
        eng.block_call(frame)
        z = eng.run(12_000_000, {m3.DISPATCH: disp, spec["loop_sw"]: loop, E.RESUME_SW: resume}, m4.UNPACK_RETURN)
        tap["ok"], tap["n"] = z[0] == "halt" and z[1].pc_sw == m4.UNPACK_RETURN, z[2]
        tap["final"] = bufs() if tap["ok"] else None
        return tap

    def play(k, frames, sing):
        eng, T = engine(k), R.Tables()
        V = [R.Voice(T, v) for v in range(16)]
        bad, steps, peak, notes = [], [], 0., 0
        for i, f in enumerate(frames):
            t, w = block(eng, f), R.word(f)
            if not t["ok"] or t["loops"] != 1:
                bad.append(f"block {i} stopped")
                break
            steps.append(t["n"])
            notes += bin(w(34)).count("1")
            for v in range(16):
                y = V[v].frame(w)
                want = list(struct.unpack("<32I", y.astype("<f4").tobytes())) if w(148 + 2 * v) == 5 and sing else [0] * 32 if w(148 + 2 * v) == 5 else t["before"][v]
                peak = max(peak, float(np.abs(y).max()) if sing else 0)
                if t["after"][v] != want:
                    bad.append(f"block {i} track {v}")
        return bad, steps, peak, notes
    on = lambda k, p: 0x8421 if k % p == 0 else 0  # noqa: E731
    syn = [R.make_frame({0: dict(note=48, SRC=0x7F00), 5: dict(note=55, SRC=0x3800), 10: dict(note=64, SYL=0x200), 15: dict(note=67 + .5 * np.sin(k / 9), SRC=0x1800), **{v: dict(note=60, machine=0) for v in (1, 2, 3, 4, 6, 7, 8, 9, 11, 12, 13, 14)}},
                        on=on(k, 60), off=0x8421 if k == 100 else 0) for k in range(140)]
    if do("A"):
        b, st, _, n = play("no data", syn[:30], False)
        res["A"] = not b
        rows.append(f"A no data: 30 blocks, {n} notes: {'silent, other tracks untouched' if not b else b[:3]}")
    if do("B1"):
        b, st, pk, n = play("data", syn, True)
        res["B1"] = not b and pk > .05
        rows.append(f"B1 four tracks: {len(st)} blocks, {n} notes, {len(b)} track buffers differ {b[:3]}; peak {pk:.2f}; {min(st):,}-{max(st):,} instructions a block")
    if do("B2"):
        sys.path.insert(0, str(HERE.parents[1] / "scripts"))
        import vox_sound_check as SC                  # noqa: PLC0415
        F = SC.cf_frames(CF.parents[1])
        ons = [i for i, f in enumerate(F) if struct.unpack_from("<H", f, 34)[0]]
        pick = []
        for j, i in enumerate(ons[:5]):
            for k in range(i - 3, i + 110):
                f = bytearray(F[k])
                v = next(v for v in range(16) if struct.unpack_from("<H", F[i], 34)[0] >> v & 1)
                if j % 2:
                    struct.pack_into("<H", f, 146 * v + 218 + 2 * 12, 0x1800)
                pick.append(bytes(f))
        b, st, pk, n = play("data", pick, True)
        res["B2"] = not b and pk > .05 and n >= 5
        rows.append(f"B2 the ColdFire's own frames: {len(ons)} presses in the recording, {len(st)} blocks around {min(5, len(ons))} of them, {n} note starts, {len(b)} track buffers differ {b[:3]}; peak {pk:.2f}")
    if do("C"):
        sound, machines = m4.init_sound(X.STOCK)
        mk = lambda trig: bytes(m4.make_frame(sound, 0, trig=trig, machine_params=machines.get(0)))     # noqa: E731
        fin = {}
        for k in ("stock", "data"):
            eng = engine(k)
            fin[k] = [block(eng, f)["final"] for f in [mk(True)] + [mk(False)] * 5]
        loud = max(abs(struct.unpack("<f", struct.pack("<I", x))[0]) for bl in fin["stock"] for x in bl[0])
        res["C"] = fin["stock"] == fin["data"] and None not in fin["stock"] and loud > 1e-4
        rows.append(f"C stock FM Tone: 6 blocks, all 16 track buffers the same on stock's and on this section 7: {fin['stock'] == fin['data']}; peak {loud:.4f}")
    ok = all(res.values())
    rows.append(f"{'PASS' if ok else 'FAIL'} {sum(res.values())}/{len(res)} ({time.time() - t0:.0f} s)")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows) + f"\n{out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
