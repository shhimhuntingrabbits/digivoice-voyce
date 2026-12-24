"""The things the recognisers cannot judge: singers coming and going, joins, breath, low Bass, clicks while knobs and notes move.   python -B check_moves.py BANK_FOLDER [part ...]
Parts: pool clicks joins air bass count. Our own code (Digivoice, AGPL-3.0-or-later)."""
import sys, pathlib
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(H), str(H.parents[2] / "tools/vox_cf/fullsynth_plan_261220")]
import numpy as np, vc_ref as R
from concurrent.futures import ProcessPoolExecutor
F = sys.argv[1]; SR = 48000; _c = {}; db = lambda x: 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)                                              # noqa: E731
T = lambda: _c.get("T") or _c.setdefault("T", R.Tables(F))                                                                                        # noqa: E731
def env(x, w=.05): n = int(w * SR); return np.array([db(x[i:i + n]) for i in range(0, len(x) - n, n)])
def high(x, a=1500, b=3000): X = np.fft.rfft(x); y = np.fft.irfft(X * (np.fft.rfftfreq(len(x), 1 / SR) > 13000), len(x)); e = np.sqrt(np.convolve(y ** 2, np.ones(96) / 96, "same"))[a:-b]; return 20 * np.log10(e.max() / np.sqrt(np.mean(x ** 2))), (a + int(e.argmax())) / SR
def pool():
    import demos as D
    out = []
    for nm, sc, sec in (("chords that change", D.chords("BIG", D.MOVE, 1.15, 1.12), 8.8), ("2, 4, 8, 4, 2 notes", D.GROW, 8.)):
        for c in (20, 8):
            s = R.Synth(T(), crews=(8, c)); y = s.run(R.play([(a, v, q, n, l, {}) for a, v, q, n, l in sc], sec)); k = np.array(s.count); e = env(y); e = e[8:int((sec - 1) / .05)]; d = np.abs(np.diff(e)); t = k[:, 5]
            out.append(f"{nm}, {c} singers: at most {k[:, 2].max()} singing, {t.max()} places used, {k[:, 3].max()} started in a frame; level of 50 ms pieces {e.min():.1f} to {e.max():.1f} dB, largest step {d.max():.1f} dB, usual step {np.median(d):.1f}; loudest click {high(y)[0]:.0f} dB at {high(y)[1]:.2f} s; pieces left out {s.skipped}")
    return out
def clicks():
    out = []; fr = lambda on=0, off=0, **a: R.make_frame({3: a}, on=8 * on, off=8 * off)                                                         # noqa: E731
    X = {"held choir": lambda k: fr(k == 0, note=55, VOICE=4), "SIZE turned": lambda k: fr(k == 0, note=72, VOICE=4, SIZE=64 + 48 * np.sin(k / 40)), "pitch bent": lambda k: fr(k == 0, note=72 + 4 * np.sin(k / 40), VOICE=4), "note over note, choir MAH": lambda k: fr(k % 160 == 0, note=[50, 57, 62][k // 160 % 3], VOICE=4, SYL=5),
         "note over note, scat BOP": lambda k: fr(k % 200 == 0, note=[50, 57, 62][k // 200 % 3], SYL=2), "scat released and struck again": lambda k: fr(k % 300 == 0, k % 300 == 240, note=57, SYL=8), "TONE turned": lambda k: fr(k == 0, note=57, TONE=64 + 60 * np.sin(k / 50)), "AIR turned": lambda k: fr(k == 0, note=57, AIR=60 + 60 * np.sin(k / 90)), "VOWL turned": lambda k: fr(k == 0, note=57, VOWL=64 + 60 * np.sin(k / 90)),
         "very high note": lambda k: fr(k == 0, note=96, VOICE=4), "bass note 24": lambda k: fr(k == 0, note=24, VOICE=3, SYL=8)}
    for nm, g in X.items(): s = R.Synth(T()); x = s.run([g(k) for k in range(1200)]); out.append(f"{nm:34s} loudest moment above 13 kHz {high(x)[0]:.0f} dB against the voice; peak {np.abs(x).max():.2f}; pieces left out {s.skipped}")
    return out
def joins():
    out = []
    for y in ("LA", "MOH", "NO", "DOO", "WAH", "LOO", "MEE"):
        r = []
        for rule in ("fade", "one"):
            E = []
            for sd in (1, 2, 3): s = R.Synth(T(), rule=rule, seed=sd); import check_sound as C; x = s.run(R.play([(0, "CHOIR", y, n, .6, {}) for n in (48, 55, 60, 64)], .9)); E.append(env(x, .02)[:40])
            e = np.mean(E, 0); g = sum(c[1] for c in s.count[:400]); r.append((e, g))
        out.append(f"CHOIR {y}: 20 ms levels, one piece against the cross-fade: middle {np.median(r[1][0] - r[0][0]):+.1f} dB, widest {np.abs(r[1][0] - r[0][0])[3:38].max():.1f}; sound read in the first 0.27 s {r[1][1] / r[0][1]:.2f} of the cross-fade's")
    return out
def air():
    out = []
    for v, y, n in (("SCAT", "AH", 55), ("SCATF", "AH", 67), ("BASS", "OH", 43), ("SCAT", "OOH", 55), ("CHOIR", "AH", 55)):
        r = []
        for a in (0, 32, 64, 96, 127):
            s = R.Synth(T()); x = s.run(R.play([(0, v, y, n, .9, dict(AIR=a))], 1.))[int(.3 * SR):int(.8 * SR)]; f0 = 440 * 2 ** ((n - 69) / 12); X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2; q = np.fft.rfftfreq(len(x), 1 / SR); h = np.abs(q / f0 - np.round(q / f0)) * f0 < (12 if v != "CHOIR" else 20); k = (q > 80) & (q < 5000); bw = h[k].mean(); no = X[k & ~h].sum() / (1 - bw); r.append(f"AIR {a}: {db(x):.1f} dB, breath {10 * np.log10(no / X[k].sum()):+.0f}")
        out.append(f"{v} {y} {n}: " + "; ".join(r))
    return out
def bass():
    import bass_low as B
    out = []
    for m in (False, True):
        r = []
        for n in (31, 33, 35, 36, 38, 40, 43): e = [B.dip(R.Synth(T(), mouth=m).run(R.play([(0, "BASS", y, n, 1.2, dict(DRFT=0, SCOP=0))], 1.2))[int(.4 * SR):int(1.1 * SR)], n) for y in ("OH", "OOH", "BA")]; r.append(f"{n}: {np.median(e):.0f}")
        out.append(f"hole inside a period, dB, {'bigger mouth' if m else 'mouth as now'}:  " + "  ".join(r))
    return out
def run(p): return globals()[p]()
if __name__ == "__main__":
    W = sys.argv[2:] or ["pool", "clicks", "joins", "air", "bass"]
    with ProcessPoolExecutor(min(5, len(W))) as ex:
        for p, L in zip(W, ex.map(run, W)): print(f"## {p}\n" + "\n".join("- " + x for x in L), flush=True)
