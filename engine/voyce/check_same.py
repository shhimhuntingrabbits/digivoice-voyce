"""Voyce stage 3 (2026-12-22): what the chip rules of vy_ref.py do to the approved sound of vc_ref.py.   python -B engine/voyce/check_same.py
With the knobs at rest and SING at 127: every sample the same? Our own code (Digivoice, AGPL-3.0-or-later)."""
import pathlib, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]


def one(a):
    import vy_ref, vy_check as CK, vc_ref as R, vy_tables as V
    nm, sc = a
    T = one.T = getattr(one, "T", None) or R.Tables(V.BANK)
    F = R.play([(*q[:5], {k: z for k, z in q[5].items() if k != "SING"}) for q in sc[0]], *sc[1:])
    x, y = R.Synth(T), vy_ref.Synth(T, limit=96)      # 90 against 96 is the one change that is meant to be heard; the rules alone are judged here
    x.run([f[:52] + bytes(b for v in range(16) for b in (f[53 + 2 * v], 0)) + f[84:] for f in F])      # vc_ref's velocity stands unshifted (vy_ref.py, rule 5)
    y.run(F)
    d = x.voices != y.voices
    return nm, d.size, int(d.sum()), float(np.abs(x.voices - y.voices).max())


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    import vy_check as CK
    n = 0
    rows = []
    with ProcessPoolExecutor(6) as ex:
        for nm, a, b, m in ex.map(one, [j for j in CK.scenes().items() if not j[0].startswith("SING")]):
            n += a
            if b:
                rows.append(f"{nm}: {b} samples differ, by {m:.3f} at most")
    print(f"{n:,} samples", *rows, sep="\n")
