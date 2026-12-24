"""Does load_count.py's way of estimating give the loads the owner MEASURED on the unit?      python -B check_load.py
The load test's own recordings and singers are put into vc_ref (as check_held.py does), the measured chords are played, and load_count.py's counting and prices are applied. Also prints, for one chord,
where the new bank's extra work comes from.   Our own code (AGPL-3.0-or-later)."""
import sys, pathlib, json
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; sys.path[:0] = [str(H), str(P / "tools/vox_cf"), str(P / "tools/vox_cf/fullsynth_plan_261220")]
import numpy as np
from concurrent.futures import ProcessPoolExecutor
def work(S, n):
    """grains, grain samples and cache misses a frame, and samples of sound read a frame, from the pieces laid down by the synths S"""
    import vs_cycles as Y
    g, gs, ms, rd, W = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n), [[] for _ in range(n)]
    for vi, s in enumerate(S):
        for at, left, v, od, base, pos, step, *_ in s.G:
            k, i, d = at // 16, at % 16, 0
            while left > d and k < n: w = min(16 - i, left - d); g[k] += 1; gs[k] += w; rd[k] += abs(step) * w; W[k].append((vi, v, od, base + int(pos + step * d), base + int(pos + step * (d + w)))); d += w; k += 1; i = 0
    ca = Y.Cache()
    for k, L in enumerate(W):
        b = ca.miss
        for *_, a, e in sorted(L): [ca.read(x << 6) for x in range(a >> 4, (e >> 4) + 1)]
        ms[k] = ca.miss - b
    return g, gs, ms, rd
def one(a):
    import check_held as C, vc_ref as R
    nm, notes, n, y = a; N = 300; S = []
    for v, nt in enumerate(notes):
        s = C.Held(C.tables(nt, 1), crews=(n, n)); s.legacy = True; s.count = []; [s.frame(R.make_frame({v: dict(note=nt, SIZE=64, VOICE=0, DRFT=0)}, on=1 << v if k == 0 else 0)) for k in range(N)]; S.append(s)
    c = np.sum([np.array(s.count)[:, :6] for s in S], 0); h = slice(100, N)
    return nm, n, y, len(notes), c[h, 2].mean(), c[h, 0].mean(), *(x[h].mean() for x in work(S, N))
def new(a):
    import vc_ref as R, load_fit as L
    nm, b, n, F = a; s = R.Synth(R.Tables(F)); N = 750; [s.frame(x) for x in R.play([(.02, "CHOIR", "AH", q, .6, {}) for q in L.up(b, n)], .5)] ; c = np.array(s.count); m = len(c); h = slice(m - 450, m - 225); return nm, 96 // n, 0., n, c[h, 2].mean(), c[h, 0].mean(), *(x[h].mean() for x in work([s], m))
if __name__ == "__main__":
    import load_fit as LF
    M = LF.MEAS + [("16 from 72", LF.up(72, 16), 8, 69.91), ("6 from 72", LF.up(72, 6), 16, 60.72)]; k = np.array(json.loads((H / "load_prices.json").read_text())["core"]); K = json.loads((H / "load_factors.json").read_text())
    with ProcessPoolExecutor(5) as ex: A = ex.map(one, M); B = ex.map(new, [("NEW BANK 12 from 72", 72, 12, sys.argv[1]), ("NEW BANK 16 from 60", 60, 16, sys.argv[1])]); R = list(A) + list(B)
    print("| chord | singers a note | measured | this method | core part | cache part | pulses | grains a frame | grain samples | samples read | cache misses |\n|" + "---|" * 11)
    for nm, n, y, no, si, pu, g, gs, ms, rd in R:
        a = 100 / 666667 * K["core"] * (np.array([no, si, pu, g, gs]) @ k); b = 100 / 666667 * K["cache"] * ms * 100
        print(f"| {nm} | {n} | {y or '':} | {33.42 + a + b:.1f} | {a:.1f} | {b:.1f} | {pu:.1f} | {g:.0f} | {gs:.0f} | {rd:.0f} | {ms:.1f} |")
