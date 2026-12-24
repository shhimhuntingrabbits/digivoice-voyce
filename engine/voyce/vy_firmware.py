"""Voyce stage 3 (2026-12-22): the built image's sound chip half, whole: the firmware's own per-frame routine in digikit's SHARC engine.

    python -B engine/voyce/vy_firmware.py [part ...]      -> engine/voyce/checks/<time>_firmware/report.txt, exit 0 = PASS
    (vy_cf_emu.py's newest `turns`, `defaults` and `notes` runs must be there: their frames are played here)

quiet     no sound data yet: Voyce's tracks are silent, every other track untouched
stale     sounds and header left in the big memory by an earlier start: wiped in the first frame, silence until the main processor sends them again
voices    six voices, chords, and a mix with other machines: all 16 track buffers against the PC build, bit for bit
panel     the frames the ColdFire half itself sent in vy_cf_emu.py (a held note while the knobs turn), against the PC build, bit for bit
missing   parts 2 and 4 of the sound are zeros (as the loader leaves them): still the PC build's sound, no stop
late      the sound arrives while frames run: silence, then the PC build's sound from its first frame
stock     FM Tone on track 1: the same 16 track buffers on stock's section 7 and on this one
load      the load command through the firmware's frame handler: good, wrong sum, past the area (now 0xB00000), wrapped, a play frame, another command; then a choice of the ~3,960 real
          chunks (the first 60, both sides of every part's edge, 120 at random, the last 40, the header) land where they should
The set-up is tools/vox_cf/vs_firmware_check.py's and sharc_vox_load.py's (ours, from dnfw's gates, angellinares/dn2_firmware_explore, AGPL-3.0-or-later; emulator: digikit, ElekLabs/digikit,
AGPL-3.0-or-later). See CREDITS.md."""
from __future__ import annotations
import datetime, json, pathlib, struct, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools/vox_cf")]
import make_fw as M, vy_sound as SND, vy_pc as PC, vy_check as CK      # noqa: E402,E401
E, VT = M.E, SND.VT
AREA = E.VT.AREA
PARTS = "quiet stale voices panel missing late stock load".split()
swap = lambda be: np.frombuffer(be, ">u2").astype("<u2").tobytes()      # noqa: E731


def blocks(good=(1, 2, 3, 4), header=True):
    s = SND.stream(good).astype("<u4").tobytes()
    return [(AREA + SND.OFFSET, s)] + ([(AREA, SND.header(good).astype("<u4").tobytes())] if header else [])


class Rig:
    def __init__(s, out):
        import sharc_vox_engine as X                  # noqa: PLC0415
        s.X, g = X, X.setup()
        s.g, s.out = g, out
        s.spec = json.loads((M.newest() / "dsp.json").read_text(encoding="utf-8"))
        s.dk = g.m1.Digikit(X.DIGIKIT)
        g.fx.bind(str(X.DIGIKIT / "tools"))
        s.stock = g.m1.dn2_section7(X.STOCK)
        s.snap, s.mach = g.snapshot_path(s.dk, s.stock, out)

    def engine(s, extra=None):
        import sharc_native                           # noqa: PLC0415
        from dnfw import sharcemu                     # noqa: PLC0415
        img = s.g.Image(s.dk, s.stock if extra is None else M.section7(s.stock, s.spec, extra, False))
        return sharc_native.Engine(sharcemu.native_library(), img.memory, s.g.init_on(s.snap, s.mach, img))

    def block(s, eng, frame):
        g, tap = s.g, {"loops": 0}
        w = lambda a: g.m2.word(eng.state, a) or 0    # noqa: E731
        bufs = lambda: [[w(p + 4 * k) for k in range(32)] for p in tap["ptr"]]      # noqa: E731

        def disp(r):
            tap["ptr"] = [w(g.V.TRACK_BUFFERS + 4 * t) for t in range(16)]

        def loop(r):
            tap["loops"] += 1
            tap["before"] = bufs()

        def resume(r):
            tap["after"] = bufs()
        eng.block_call(frame)
        z = eng.run(12_000_000, {g.m3.DISPATCH: disp, s.spec["loop_sw"]: loop, E.RESUME_SW: resume}, g.m4.UNPACK_RETURN)
        tap["ok"], tap["n"] = z[0] == "halt" and z[1].pc_sw == g.m4.UNPACK_RETURN, z[2]
        tap["final"] = bufs() if tap["ok"] and "ptr" in tap else None
        return tap

    def play(s, frames, extra, sing=True, good=None, late=None):
        """-> frames that differ, most instructions, peak, notes. LATE: the frame before which the header is poked"""
        eng, pc = s.engine(extra), PC.Engine()
        if good is not None:
            x = np.ascontiguousarray(SND.stream(good)[len(SND.tables().words):], "<u4")
            import ctypes                             # noqa: PLC0415
            pc.d.setup(ctypes.c_uint32(pc.T.xbase), x.ctypes.data_as(ctypes.POINTER(ctypes.c_uint32)), ctypes.c_uint32(len(x)))
            pc.reset()
        ref = np.ascontiguousarray(pc.run(frames[late or 0:], True)).view("<u4").reshape(16, -1, 32)
        bad, most, notes = [], 0, 0
        still = bytearray(frames[0])                  # one frame before the first, nothing played: the engine wipes whatever header an earlier start left
        for at in range(34, 42, 2):
            struct.pack_into("<H", still, at, 0)
        t = s.block(eng, bytes(still))
        if not t["ok"] or eng_word(s.g, eng, AREA) or any(any(t["after"][v]) for v in range(16) if struct.unpack_from("<H", still, 148 + 2 * v)[0] == 5):
            return ["the frame before the first"], 0, 0., 0

        def header():
            for k, x in enumerate(SND.header(good or (1, 2, 3, 4))):
                eng.poke(AREA + 4 * k, int(x))
        if sing and late is None:
            header()
        for i, f in enumerate(frames):
            if late is not None and i == late:
                header()
            t = s.block(eng, f)
            if not t["ok"] or t["loops"] != 1:
                return [f"frame {i} stopped"], most, 0., notes
            most, notes = max(most, t["n"]), notes + bin(struct.unpack_from("<H", f, 34)[0]).count("1")
            for v in range(16):
                own = struct.unpack_from("<H", f, 148 + 2 * v)[0] == 5
                on = sing and i >= (late or 0)
                want = t["before"][v] if not own else ref[v, i - (late or 0)].tolist() if on else [0] * 32
                if t["after"][v] != want:
                    bad.append(f"frame {i} track {v + 1}")
        return bad, most, float(np.abs(ref.view("<f4")).max()) if sing else 0., notes


def eng_word(g, eng, a):
    return g.m2.word(eng.state, a) or 0


def panel_frames():
    """[(what, frames)] from the newest emulator runs: around note starts and knob turns, plus a steady stretch"""
    out = []
    for kind, most in (("defaults", 150), ("turns", 130), ("notes", 130)):
        f = sorted((HERE / "checks").glob(f"*_cf*/{kind}/frames.bin"))[-1]
        d, n = np.memmap(f, np.uint8, "r"), 2696
        F = d[:len(d) // n * n].reshape(-1, n)[:, 8:]
        w = F.reshape(-1, 1344, 2)
        w = w[:, :, 0].astype(np.uint16) << 8 | w[:, :, 1]
        play = np.nonzero(w[:, 0] == 3)[0]
        on = [k for k in play if w[k, 17]]
        ch = [k for k in play[1:] if (w[k, 74:82] == 5).any() and (w[k, 109:1344] != w[k - 1, 109:1344]).any()]
        first = int(on[0]) if on else int(ch[0])
        pick = sorted({k for a in ([first] + ch[:: max(1, len(ch) // 30)]) for k in range(max(a - 2, first - 2), min(a + 1, len(F)))} | set(range(first, min(first + (150 if kind == "defaults" else 40), len(F)))))[:most]
        if kind == "notes":                           # every note's start, one after another
            pick = [k for a in on for k in range(int(a) - 1, int(a) + 30)][:most + 20]
        out.append((f"{kind} ({f.parent.parent.name})", [swap(F[k].tobytes()) for k in pick]))
    return out


def voices():
    """short and dense: a frame takes the emulator about half a second here, and the engine itself is checked at length by vy_chip.py"""
    import vy_ref, vc_ref as R, vc_sylls as Y         # noqa: PLC0415,E401,F401    vy_ref first: SING, and velocity as the instrument sends it
    L = [(.004 * i, Y.VOICES[i % 6], Y.LISTS[Y.VOICES[i % 6]][i % 13], 45 + 2 * i, .04, {}) for i in range(16)]
    C = [(.002 + .001 * q, "CHOIR", "LA", 60 + q, .05, {}) for q in (0, 4, 7, 12, 16, 19, 24, 28)] + [(.004, "BIG", "WAH", 48 + q, .05, dict(SING=90)) for q in (0, 7)]
    K = [(.003 * i, Y.VOICES[i % 6], Y.LISTS[Y.VOICES[i % 6]][3 + i % 9], 40 + 3 * i, .03, dict(GRWL=60, OPEN=70, VOWL=100, ROBO=90 * (i % 2), VIB=90, SIZE=40 + 5 * i)) for i in range(12)]
    return [("six voices", R.play(L, .08, {})), ("chords", R.play(C, .06, {})), ("knobs", R.play(K, .07, {})), ("rough", CK.rough(120, 1))]


def work(a):
    part, name, frames, out = a
    d = out / f"{part}_{name.split()[0].strip(',')}"
    d.mkdir()
    t0, r = time.time(), Rig(d)
    if part == "stock":
        m4, X = r.g.m4, r.X
        sound, machines = m4.init_sound(X.STOCK)
        mk = lambda trig: bytes(m4.make_frame(sound, 0, trig=trig, machine_params=machines.get(0)))      # noqa: E731
        fin = []
        for extra in (None, blocks()):
            eng = r.engine(extra)
            fin.append([r.block(eng, f)["final"] for f in [mk(True)] + [mk(False)] * 9])
        loud = max(abs(struct.unpack("<f", struct.pack("<I", x))[0]) for bl in fin[0] for x in bl[0])
        ok = fin[0] == fin[1] and None not in fin[0] and loud > 1e-4
        return ok, f"stock     FM Tone, 10 frames, 16 track buffers the same on both: {fin[0] == fin[1]}; peak {loud:.4f}  ({time.time() - t0:.0f} s)"
    kw = dict(quiet=dict(extra=blocks(header=False), sing=False), stale=dict(extra=blocks(), sing=False), missing=dict(extra=blocks((1, 3)), good=(1, 3)), late=dict(extra=blocks(header=False), late=30)).get(part, dict(extra=blocks()))
    bad, most, peak, notes = r.play(frames, **kw)
    ok = not bad and notes > 0 and (part in ("quiet", "stale") or peak > .01)
    return ok, f"{part:9} {name}: {len(frames)} frames, {notes} notes, peak {peak:.2f}, most {most:,} instructions a frame; {len(bad)} track buffers differ {bad[:3]}  ({time.time() - t0:.0f} s)"


def load_part(out) -> list:
    """sharc_vox_load.py's gate, with this image, this area and a choice of this loader's chunks"""
    import contextlib, io                             # noqa: PLC0415,E401
    import sharc_vox_load as SL, vox_engine as VE, vy_cf_emu as CE      # noqa: PLC0415,E401
    f = CE.frames((1, 2, 3, 4))
    s, dest = SND.stream(), [struct.unpack_from("<I", x, 4)[0] for x in f]
    ends, at = [], len(SND.tables().words)
    for _, w, _ in SND.parts()[0]:
        at += w
        ends.append(SND.OFFSET + 4 * at)
    k = set(range(60)) | set(range(len(f) - 41, len(f))) | {i for i, d in enumerate(dest) if any(-6000 < d - e < 6000 for e in ends)} | set(np.random.default_rng(3).integers(0, len(f), 120).tolist())
    pick = [f[i] for i in sorted(k)]
    spec = json.loads((M.newest() / "dsp.json").read_text(encoding="utf-8"))
    SL.VT.AREA_BYTES, SL.VT.STORE = 0xB00000, AREA + 0xB00000
    SL.VT.load_frames, SL.HERE = (lambda *a: pick), out
    where = [(struct.unpack_from("<I", x, 4)[0], struct.unpack_from("<I", x, 0)[0] >> 16) for x in pick]
    # what must be in memory after those chunks, the rest zero: the gate reads from AREA + TABLES_OFFSET on; asked chunk by chunk below instead
    SL.VT.tables = lambda *a: SND.tables().words[:100].tobytes()
    SL.VT.header = lambda *a: SND.header().astype("<u4").tobytes()
    import sharc_vox_engine as X                      # noqa: PLC0415
    whole = M.section7(X.setup().m1.dn2_section7(X.STOCK), spec, (), False)
    VE.load_spec, VE.section7 = (lambda *a: spec), (lambda *a, **kw: whole)
    keep, last = SL.chained_handler, {}

    def handler(LC, prev, frame, i7, seen):
        r, res = keep(LC, prev, frame, i7, seen)
        last["r"], last["LC"] = r, LC
        return r, res
    SL.chained_handler = handler
    argv, sys.argv, buf = sys.argv, ["x", "--engine"], io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = SL.main()
    sys.argv = argv
    bad = 0
    for d, n in where:
        src = SND.header() if d == 0 else s[(d - SND.OFFSET) // 4:][:n]
        bad += any(last["LC"].word_at(last["r"], AREA + d + 4 * i) != int(src[i]) for i in range(n if d else 8))
    rows = [("load      " + x) for x in buf.getvalue().splitlines() if x[:2] in ("1 ", "2 ", "3 ") or x.startswith(("PASS", "FAIL"))]
    return rc == 0 and not bad, "\n".join(rows + [f"load      read back: {len(pick)} of {len(f):,} chunks, up to {max(d + 4 * n for d, n in where):#x} of 0xb00000; {bad} not as sent"])


def job(a):
    return load_part(a[3]) if a[0] == "load" else work(a)


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    want = sys.argv[1:] or PARTS
    fw = M.newest()
    PC.build()
    out = HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_firmware_{(sys.argv[1:] or ["all"])[0]}"
    out.mkdir(parents=True)
    J, V = [], voices() if {"quiet", "stale", "voices", "missing", "late"} & set(want) else []
    pick = {n.split()[0]: (n, f) for n, f in V}
    if "voices" in want:
        J += [("voices", n, f, out) for n, f in V]
    J += [(p, "six voices", pick["six"][1][:40], out) for p in ("quiet", "stale") if p in want]
    if "missing" in want:
        J += [("missing", "six voices", pick["six"][1], out), ("missing", "chords", pick["chords"][1], out)]
    if "late" in want:
        J.append(("late", "six voices", pick["six"][1][:30] + pick["six"][1], out))
    if "panel" in want:
        J += [("panel", n, f, out) for n, f in panel_frames()]
    J += [(p, p, None, out) for p in ("stock", "load") if p in want]
    J.sort(key=lambda j: j[0] != "load")
    t0, ok, rows = time.time(), 0, [f"the sound chip half of fw/{fw.name}, whole, {datetime.datetime.now():%Y-%m-%d %H:%M}"]
    with ProcessPoolExecutor(6, max_tasks_per_child=1) as ex:      # a process each: the load gate swaps the image in its own (2026-12-22: the next job there then ran without any sound data)
        for good, row in ex.map(job, J):
            ok += good
            rows.append(("ok    " if good else "FAIL  ") + row)
            print(rows[-1], flush=True)
    rows.append(f"{'PASS' if ok == len(J) else 'FAIL'} {ok}/{len(J)} ({time.time() - t0:.0f} s)")
    print(rows[-1], out)
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    raise SystemExit(ok != len(J))
