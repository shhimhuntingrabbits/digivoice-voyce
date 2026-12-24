"""Classic and Scat F, today's PC synth against the version for the chip (the owner has not judged them yet).    python -B demo_classic.py BANK_FOLDER  -> engine/reference/renders/<time>_classic_and_scat_f/
Our own little tunes. Voice data: VocalSet (CC BY 4.0). Our own code (Digivoice, AGPL-3.0-or-later)."""
import sys, pathlib, datetime
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; sys.path[:0] = [str(H)]
import numpy as np, demos as D
from concurrent.futures import ProcessPoolExecutor
CL = [("AH", 50), ("OOH", 52), ("WAH", 53), ("MEE", 55), ("LA", 57), ("NO", 55), ("WOW", 52, .7), ("DOO", 50), ("YAH", 48), ("BA", 50)]
def run(a): k, sc, sec = a; return D.old(sc, sec) if k == "old" else D.new(sc, sec)
if __name__ == "__main__":
    s = D.seq("CLASSIC", CL, .72, .45); J = [("old", s, 8.), ("new", s, 8.)]
    with ProcessPoolExecutor(2) as ex: Y = list(ex.map(run, J))
    import vc_ref as R
    O = P / f"engine/reference/renders/{datetime.datetime.now():%y%m%d-%H%M%S}_classic"; O.mkdir(); Y = [y * .1 / np.sqrt(np.mean(y ** 2)) for y in Y]; g = min(1., .95 / max(np.abs(y).max() for y in Y))
    for n, y in zip(("classic_1_today", "classic_2_cut_8bit_chip"), Y): R.wav(O / f"{n}.wav", y * g)
    print(O)
