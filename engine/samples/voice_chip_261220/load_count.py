"""How much work the chip-shaped synth gives the DSP, as a load estimate in percent.      python -B load_count.py fit            (once: prices; writes load_prices.json, about a minute)
                                                                                        python -B load_count.py BANK_FOLDER    (the chords)
Counted exactly by vc_ref: pulses, grain samples, singers, notes in every frame. Priced from vs_cycles.py's step-by-step count of the load test's real code, then scaled with load_fit2.py's two factors
(fitted to the owner's eleven readings). The new parts have no chip code yet; their prices are GUESSES (NEW below), shown apart. An estimate, not a measurement.   Our own code (AGPL-3.0-or-later)."""
import sys, pathlib, json
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; sys.path[:0] = [str(H), str(P / "tools/vox_cf"), str(P / "tools/vox_cf/fullsynth_plan_261220")]
import numpy as np
from concurrent.futures import ProcessPoolExecutor
NEW = dict(note=260, pulse=130, start=900)                            # instructions: a note a frame (clock, loudness line, closing, tone, pool), a pulse (join, movement, vibrato, level table), a singer's start
SCN = [((48,), 1), ((48,), 8), ((72,), 16), ((60,), 16), ((48, 55, 60, 64), 4), ((48, 55, 60, 64), 8), ((72, 76, 79, 84), 8), ((84,), 8), ((40, 47), 8)]
def scene(a):
    import vs_cycles as Y, vs_ref as V
    notes, n = a; spec, D = Y.load("v2"); rows = {i: dict(note=x, SRC=(n - 1) << 11) for i, x in enumerate(notes)}; r, m, _ = Y.scene(spec, D, Y.decode(spec), rows, frames=124, take=8); T = V.Tables(); L = [V.Voice(T, i) for i in rows]; c = np.zeros(3)
    for k in range(124):
        for q in L:
            b = (q.pulses, q.grains, q.grains_run); q.frame(V.word(V.make_frame(rows, on=sum(1 << i for i in rows) if k == 0 else 0)))
            if k >= 116: c += np.subtract((q.pulses, q.grains, q.grains_run), b)
    return [len(notes), len(notes) * n, *(c / 8)], sum(r.values()), m
def chord(a):
    import vc_ref as R
    nm, sc, sec, kw, F = a; s = R.Synth(R.Tables(F), **kw); s.frames = [s.frame(x) for x in R.play(sc, sec)]; n = len(s.count); g = np.zeros(n + 400); gs = np.zeros(n + 400)
    for at, left, *_ in s.G:
        k, i = at // 16, at % 16
        while left > 0 and k < n + 399: w = min(16 - i, left); g[k] += 1; gs[k] += w; left -= w; k += 1; i = 0
    import vs_cycles as Y                                             # the data cache, as vs_cycles.py models it, fed with the places every grain really reads
    ca, ms, W = Y.Cache(), np.zeros(n), [[] for _ in range(n)]
    for at, left, v, od, base, pos, step, *_ in s.G:
        k, i, d = at // 16, at % 16, 0
        while left > d and k < n: w = min(16 - i, left - d); W[k].append((v, od, base + int(pos + step * d), base + int(pos + step * (d + w)))); d += w; k += 1; i = 0
    for k, L in enumerate(W):
        b = ca.miss
        for _, _, a, e in sorted(L): [ca.read(x << 6) for x in range(a >> 4, (e >> 4) + 1)]
        ms[k] = ca.miss - b
    return nm, np.array(s.count), g[:n], gs[:n], ms
if __name__ == "__main__":
    if sys.argv[1] == "fit":
        with ProcessPoolExecutor(5) as ex: R = list(ex.map(scene, SCN))
        X = np.array([r[0] for r in R]); core = np.array([r[1] for r in R]); k, *_ = np.linalg.lstsq(X / core[:, None], np.ones(len(R)), rcond=None)
        print("cycles: a note %.0f, a singer %.0f, a pulse %.0f, a grain a frame %.0f, a grain sample %.1f" % tuple(k)); print("fit error, %:", np.round(100 * (X @ k / core - 1), 1)); (H / "load_prices.json").write_text(json.dumps(dict(core=list(k)))); sys.exit()
    F = sys.argv[1]; z = json.loads((H / "load_prices.json").read_text()); k = np.array(z["core"]); K = json.loads((H / "load_factors.json").read_text()); SH = (0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24, 26); up = lambda b, n: [b + q for q in SH[:n]]
    ch = lambda v, y, N, at=.02, ln=.6: [(at, v, y, n, ln, {}) for n in N]; J = [("12 notes from 72, Choir AH (8 each)", ch("CHOIR", "AH", up(72, 12)), .5, {}), ("16 notes from 60, Choir AH (6 each)", ch("CHOIR", "AH", up(60, 16)), .5, {}), ("16 notes from 60, Choir LA", ch("CHOIR", "LA", up(60, 16)), .5, {}), ("12 notes from 60, Choir LA (8 each)", ch("CHOIR", "LA", up(60, 12)), .5, {}), ("16 notes from 60, Choir WAH", ch("CHOIR", "WAH", up(60, 16)), .5, {}),
        ("16 notes from 60, Choir LA, full cross-fade", ch("CHOIR", "LA", up(60, 16)), .5, dict(rule="fade")), ("4 notes from 60, Big Choir AH (20 each)", ch("BIG", "AH", up(60, 4)), .5, {}), ("4 then 4 other notes, Big Choir MAH", ch("BIG", "MAH", (48, 55, 60, 64), ln=.4) + ch("BIG", "MAH", (45, 53, 57, 65), .42, .4), .9, {}),
        ("the same with 8 singers", ch("BIG", "MAH", (48, 55, 60, 64), ln=.4) + ch("BIG", "MAH", (45, 53, 57, 65), .42, .4), .9, dict(crews=(8, 8))), ("16 notes from 48, Scat DWAH", ch("SCAT", "DWAH", up(48, 16)), .5, {}), ("16 notes from 48, Scat BOP", ch("SCAT", "BOP", up(48, 16), ln=.25), .5, {}), ("16 notes from 36, Bass DOOM", ch("BASS", "DOOM", up(36, 16), ln=.3), .5, {})]
    with ProcessPoolExecutor(5) as ex: R = list(ex.map(chord, [(*j, F) for j in J]))
    print("| chord | singers at most | pool places at most | held, as the load test's code | with the new parts (guessed) | worst frame |\n|---|---|---|---|---|---|")
    for nm, c, g, gs, ms in R:
        X = np.stack([c[:, 4], c[:, 2], c[:, 0], g, gs], 1); core, cache = X @ k, ms * 100; L = lambda a: 33.42 + 100 / 666667 * (K["core"] * a + K["cache"] * cache); A = L(core); B = L(core + NEW["note"] * c[:, 4] + NEW["pulse"] * c[:, 0] + NEW["start"] * c[:, 3]); h = slice(len(c) - 450 if "then" not in nm and "same" not in nm else 300, len(c) - 225 if "then" not in nm and "same" not in nm else 520)
        if "BOP" in nm or "DOOM" in nm: h = slice(250, 400)
        print(f"| {nm} | {c[:, 2].max()} | {c[:, 5].max()} | {A[h].mean():.1f} | {B[h].mean():.1f} | {B.max():.1f} |")
