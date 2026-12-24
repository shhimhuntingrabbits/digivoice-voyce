"""The listening files of Voyce's page 3 and of the wider SCOP and DRFT, played through the real knobs of vc_ref.py.      python -B demo_knobs.py BANK_FOLDER
-> engine/reference/renders/<time>_voyce_page3/. Our own little tunes. Voice data: VocalSet (CC BY 4.0). Our own code (Digivoice, AGPL-3.0-or-later)."""
import sys, pathlib, datetime
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; sys.path[:0] = [str(H)]
import numpy as np, vc_ref as R
from concurrent.futures import ProcessPoolExecutor
_T = {}
def tab(F): return _T.get(F) or _T.setdefault(F, R.Tables(F))
def seq(v, L, gap, ln, at=.1): return [(at + gap * i, v, y, n, ln, {}) for i, (y, n) in enumerate(L)]
def jobs():
    """name -> (notes, seconds, the knob settings played one after the other)"""
    A = "AH"; V = [(.1, "SCAT", A, 57, 2.3, {})]; M = [("AH", 57), ("DOO", 60), ("HEY", 62), ("LA", 55)]
    return dict(
        RAND=(seq("SCAT", [("DOO", n) for n in (55, 57, 60, 62, 60, 57, 55, 52)], .32, .2), 2.8, [dict(RAND=a) for a in (0, 19, 127)]),
        RATE=(seq("SCAT", [("LA", 55), ("NO", 57), ("BOP", 60), ("DAY", 57)], .62, .36), 2.8, [dict(RATE=a) for a in (0, 64, 127)]),
        VRAT=(V, 2.7, [dict(VIB=90, VDLY=20, VRAT=a) for a in (0, 64, 127)]),
        VDLY=(V, 2.7, [dict(VIB=90, VDLY=a) for a in (0, 36, 96)]),
        STRK=([(.1 + .55 * i, "SCAT", "DOO" if i % 2 else A, n, .42, {}) for i, n in enumerate((43, 48, 55, 62, 67))], 3., [dict(STRK=a) for a in (0, 127)]),
        OPEN=([(.1, "CHOIR", A, n, 1.7, {}) for n in (48, 55, 60, 64)], 2.2, [dict(OPEN=a) for a in (0, 50, 127)]),
        GRWL=(seq("SCAT", [("BA", 50), ("AH", 53), ("DOO", 55), ("HEY", 57)], .6, .48), 2.7, [dict(GRWL=a) for a in (0, 64, 127)]),
        ROBO=(seq("SCAT", [("DOO", 50), ("AH", 53), ("DAY", 55), ("WOW", 48)], .62, .5), 2.8, [dict(ROBO=a) for a in (0, 127)]),
        SCOP=(seq("SCAT", M, .62, .5), 2.8, [dict(SCOP=a) for a in (0, 64, 96, 127)]),
        DRFT=([(.1, "SCAT", A, 57, 3.4, {})], 3.8, [dict(DRFT=a) for a in (0, 64, 127)]))
def play(a):
    F, sc, sec, K = a; s = R.Synth(tab(F)); y = s.run(R.play([(*q[:5], dict(K, **q[5])) for q in sc], sec)); return y, s.skipped
if __name__ == "__main__":
    F = sys.argv[1]; J = jobs(); L = [(F, sc, sec, K) for sc, sec, X in J.values() for K in X]
    with ProcessPoolExecutor(5) as ex: Y = iter(list(ex.map(play, L)))
    O = P / f"engine/reference/renders/{datetime.datetime.now():%y%m%d-%H%M%S}_voyce_page3"; O.mkdir()
    for n, (_, _, X) in J.items():
        z = [next(Y) for _ in X]; y = np.concatenate([np.append(q[0], np.zeros(14400)) for q in z]); y = y * min(.1 / np.sqrt(np.mean(y ** 2)), .95 / np.abs(y).max()); R.wav(O / f"{n}.wav", y)
        e = [20 * np.log10(np.sqrt(np.mean(q[0] ** 2))) for q in z]; print(f"{n}: {len(y) / 48000:.1f} s, peak {np.abs(y).max():.2f}, level against the first, dB {np.round(np.array(e) - e[0], 1).tolist()}, pieces left out {[q[1] for q in z]}")
    print(O)
