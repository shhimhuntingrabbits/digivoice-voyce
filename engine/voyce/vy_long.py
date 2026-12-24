"""Voyce stage 3, final check (2026-12-22): what a player can do that no other check does, on the PC build with every memory access checked (vy_check.py and vy_chip.py show that the chip does the same).

    python -B engine/voyce/vy_long.py            -> engine/voyce/checks/<time>_long.txt, exit 0 = PASS

held      one note a voice held for four minutes, then as if held for 3 and for 30 hours: level and pitch at the end against the first seconds
corners   every knob at one of its ends or its middle, all 24 at once, 16 voices, notes over notes, key velocities 0, 1 and 127: every sample a number, no louder than so much, silence when all is over
Our own code (Digivoice, AGPL-3.0-or-later)."""
import datetime, pathlib, struct, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import vy_pc as PC, vy_check as CK                     # noqa: E402,E401


def pitch(x):
    """the period by autocorrelation, in Hz"""
    x = x - x.mean()
    n = 1 << 16
    a = np.fft.irfft(np.abs(np.fft.rfft(x[:n], 2 * n)) ** 2)[:1400]
    k = 40 + int(np.argmax(a[40:]))
    k = next((j for j in range(40, k + 1) if a[j] > .9 * a[k] and a[j] >= a[j - 1] and a[j] >= a[j + 1]), k)
    return 48000 / k


def held(a):
    import vy_ref, vc_ref as R, vc_sylls as Y         # noqa: F401
    v, syl, note, kn = a
    e, rows = PC.Engine(checked=True), {0: dict(note=note, VOICE=Y.VOICES.index(v), SYL=Y.LISTS[v].index(syl), vel=100, **kn)}
    on, still, up = (R.make_frame(rows, a, b) for a, b in ((1, 0), (0, 0), (0, 1)))
    run = lambda fr, n: e.run([fr] * n)[0]             # noqa: E731
    g = e.u.recs["Note"].at
    N = e.u.places["NOTES"]
    at = {k: N + 4 * g[k][0] for k in ("t", "u")}
    L, ok, first = [], True, None
    fl = lambda k: struct.unpack("<f", struct.pack("<I", e.d.peek(at[k])))[0]      # noqa: E731
    x = run(on, 1)
    x = run(still, 4500)                              # 3 s
    say = lambda x: (float(np.sqrt((x.astype(float) ** 2).mean())), pitch(x))      # noqa: E731
    first = say(x[48000:])
    for what, skip in (("4 minutes", None), ("3 hours", 3 * 3600 * 48000.), ("30 hours", 30 * 3600 * 48000.)):
        if skip:
            for k in at:
                e.d.poke(at[k], struct.unpack("<I", struct.pack("<f", skip))[0])
            x = run(still, 4500)
        else:
            for _ in range(80):
                x = run(still, 4500)
                ok &= bool(np.isfinite(x).all())
        lv, hz = say(x[-96000:])
        d, c = 20 * np.log10(max(lv, 1e-9) / first[0]), 1200 * np.log2(hz / first[1])
        good = abs(d) < 3 and abs(c) < 60 and np.isfinite(x).all()
        ok &= bool(good)
        L.append(f"{what}: {d:+.1f} dB, {c:+.0f} cents")
    x = run(up, 1)
    x = run(still, 3000)
    ok &= float(np.abs(x[-4800:]).max()) == 0.
    return ok, f"held {v} {syl} {kn or ''}: " + "; ".join(L) + f"; {'silent' if np.abs(x[-4800:]).max() == 0 else 'STILL SOUNDING'} 2 s after the key went up"


def corners(a):
    import vy_ref, vc_ref as R, vc_sylls as Y         # noqa: F401
    seed, n = a
    r, e = np.random.default_rng(seed), PC.Engine(checked=True)
    most, loud, bad, at = 0., None, 0, 0
    for _ in range(n):
        rows = {}
        for v in range(16):
            V = int(r.integers(0, 6))
            rows[v] = dict(note=int(r.choice([0, 1, 12, 24, 36, 48, 60, 72, 84, 96, 108, 126, 127])), VOICE=V, SYL=int(r.integers(0, len(Y.LISTS[Y.VOICES[V]]))), vel=int(r.choice([0, 1, 127])),
                           **{k: int(r.choice([0, 64, 127])) for k in CK.KN})
        mask = int(r.integers(1, 1 << 16)) if r.random() < .7 else 0xFFFF
        F = [R.make_frame(rows, mask, 0)] + [R.make_frame(rows)] * int(r.integers(1, 400))
        if r.random() < .5:                            # both ends in one frame; then over it
            F += [R.make_frame(rows, mask, mask)] + [R.make_frame(rows)] * int(r.integers(1, 60))
        if r.random() < .8:
            F += [R.make_frame(rows, 0, 0xFFFF)] + [R.make_frame(rows)] * int(r.integers(1, 300))
        x = e.run(F)
        bad += int((~np.isfinite(x)).sum())
        p = np.abs(x).max(1)
        if p.max() > most:
            most, loud = float(p.max()), {k: z for k, z in rows[int(p.argmax())].items()}
        at += len(F)
    x = e.run([R.make_frame(rows, 0, 0xFFFF)] + [R.make_frame(rows)] * 6000)
    end = float(np.abs(x[:, -4800:]).max())
    return bad == 0 and end == 0. and most < 32, f"corners {seed}: {at / 1500:.0f} s, {bad} samples not a number, loudest voice {most:.2f} ({loud}), silent at the end: {end == 0.}"


def job(a):
    return held(a[1]) if a[0] == "held" else corners(a[1])


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    PC.build(True)
    t0 = time.time()
    J = [("held", x) for x in (("CLASSIC", "AH", 50, {}), ("SCAT", "BA", 55, {}), ("SCATF", "DOO", 67, {}), ("BASS", "DOO", 43, {}), ("CHOIR", "AH", 60, {}), ("BIG", "LA", 52, {}), ("CHOIR", "OOH", 72, dict(VIB=90, DRFT=127, VOWL=100, SPRD=127)))]
    J += [("corners", (s, int(sys.argv[1]) if len(sys.argv) > 1 else 60)) for s in range(12)]
    rows, ok = [f"Voyce, long notes and extreme knobs on the PC build, {datetime.datetime.now():%Y-%m-%d %H:%M}"], True
    with ProcessPoolExecutor(5) as ex:
        for good, row in ex.map(job, J):
            ok &= good
            rows.append(("ok    " if good else "FAIL  ") + row)
            print(rows[-1], flush=True)
    rows.append(f"{'PASS' if ok else 'FAIL'} ({time.time() - t0:.0f} s)")
    print(rows[-1])
    (HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_long.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    raise SystemExit(not ok)
