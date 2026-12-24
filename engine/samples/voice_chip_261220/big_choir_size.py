"""Big Choir with 20 or 14 singers a note, on chords of 4, 6 and 8 notes (owner's question, 2026-12-20).     python -B big_choir_size.py BANK_FOLDER
-> WAVs in engine/reference/renders/<time>_big_choir_14_or_20/, and how many singers each note gets and the estimated load. Our own code (AGPL-3.0-or-later). Voice data: VocalSet (CC BY 4.0)."""
import sys, pathlib, datetime, json
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; sys.path[:0] = [str(H)]
import numpy as np, vc_ref as R, load_count as L
from concurrent.futures import ProcessPoolExecutor
F = sys.argv[1]; _T = {}
C4 = [("AH", (48, 55, 60, 64)), ("OOH", (45, 52, 57, 60)), ("MAH", (41, 48, 57, 64)), ("AH", (43, 50, 59, 62))]
C6 = [("AH", (48, 55, 60, 64, 67, 72)), ("OOH", (45, 52, 57, 60, 64, 69)), ("MAH", (41, 48, 57, 60, 64, 69)), ("AH", (43, 50, 55, 59, 62, 67))]
C8 = [("AH", (36, 48, 55, 60, 64, 67, 71, 76)), ("OOH", (33, 45, 52, 57, 60, 64, 69, 72)), ("MAH", (29, 41, 48, 57, 60, 64, 69, 72)), ("AH", (31, 43, 50, 55, 59, 62, 67, 71))]
SH = (0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24, 26)
def sc(C, d=1.6): return [(.2 + d * i, "BIG", y, n, d - .05, {}) for i, (y, N) in enumerate(C) for n in N]
def run(a):
    C, c = a; T = _T.get(1) or _T.setdefault(1, R.Tables(F)); s = R.Synth(T, crews=(8, c)); y = s.run(R.play(sc(C), 6.8)); k = np.array(s.count); return y, int(k[:, 2].max()), int(k[:, 5].max())
if __name__ == "__main__":
    A = [(C, c) for C in (C4, C6, C8) for c in (20, 14)]; J = [(f"{len(C[0][1])} notes, {c} singers", sc(C, 1.), .5 + 4, dict(crews=(8, c)), F) for C, c in A]
    J = [(f"{len(C[0][1])} notes from 60, {c} singers", [(.02, "BIG", "AH", 60 + q, 1., {}) for q in SH[:len(C[0][1])]], 1., dict(crews=(8, c)), F) for C, c in A]
    with ProcessPoolExecutor(5) as ex: Y = list(ex.map(run, A)); W = list(ex.map(L.chord, J))
    z = json.loads((H / "load_prices.json").read_text()); k = np.array(z["core"]); K = json.loads((H / "load_factors.json").read_text())
    O = P / f"engine/reference/renders/{datetime.datetime.now():%y%m%d-%H%M%S}_big_choir_14_or_20"; O.mkdir()
    for i in range(0, 6, 2):
        a, b = Y[i][0] * .1 / np.sqrt(np.mean(Y[i][0] ** 2)), Y[i + 1][0] * .1 / np.sqrt(np.mean(Y[i + 1][0] ** 2)); m = min(1., .95 / max(np.abs(a).max(), np.abs(b).max()))
        n = len(A[i][0][0][1]); R.wav(O / f"{n}_notes_1_twenty.wav", a * m); R.wav(O / f"{n}_notes_2_fourteen.wav", b * m)
    print("| chord | singers a note | singing at most | load held | worst frame |\n|---|---|---|---|---|")
    for (C, c), (y, sg, pl), (nm, cn, g, gs, ms) in zip(A, Y, W):
        X = np.stack([cn[:, 4], cn[:, 2], cn[:, 0], g, gs], 1); Ld = 33.42 + 100 / 666667 * (K["core"] * (X @ k + L.NEW["note"] * cn[:, 4] + L.NEW["pulse"] * cn[:, 0] + L.NEW["start"] * cn[:, 3]) + K["cache"] * ms * 100); n = len(C[0][1])
        print(f"| {n} notes, Big Choir {c} | {min(c, 96 // n)} | {sg} | {Ld[300:700].mean():.1f} | {Ld[60:].max():.1f} |")
    print(O)
