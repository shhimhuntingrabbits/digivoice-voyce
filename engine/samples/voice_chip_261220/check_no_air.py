"""AIR removed (owner, 2026-12-20): with AIR at 0 the old version (history/vc_ref_v3_261220.py) and the new one give the same samples.   python -B check_no_air.py BANK_FOLDER   Our own code (AGPL-3.0-or-later)."""
import sys, pathlib, types
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(H)]
import numpy as np, vc_ref as R
from concurrent.futures import ProcessPoolExecutor
F = sys.argv[1]
def one(k):
    m = types.ModuleType("vc_ref_v3"); m.__file__ = str(H / "vc_ref.py"); exec(compile((H / "history/vc_ref_v3_261220.py").read_text(encoding="utf8"), "vc_ref_v3", "exec"), m.__dict__)
    T = R.Tables(F); Y = T.Y; g = np.random.default_rng(50 + k); sc = []
    for i in range(14):
        v = Y.VOICES[(i + k) % 6]; K = {q: int(g.integers(0, 128)) for q in R.KNOB if q not in ("VOICE", "SYL", "ATK", "RATE")} | dict(vel=int(g.integers(1, 128)))
        sc.append((.15 * i, v, Y.LISTS[v][int(g.integers(len(Y.LISTS[v])))], int(g.integers(36, 80)), .4, K))
    a, b = R.Synth(T).run(R.play(sc, 3.)), m.Synth(T).run(m.play(sc, 3.)); return len(a), int((a != b).sum())
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: r = list(ex.map(one, range(8)))
    print(f"AIR at 0 in the old version against no AIR: {len(r)} scenes, every other knob but RATE anywhere (RATE now also stretches the 60 ms limit), {sum(a for a, _ in r):,} samples, {sum(b for _, b in r)} differ")
