"""Voyce (2026-12-22): which REL and TAIL a fresh Voyce sound should start with.   python -B engine/voyce/vy_fade.py [frames after the key goes up]

The stock amp's fall for five REL values, measured on the firmware's own per-frame routine (vy_amp.py's way) under a vowel with TAIL at 127, then laid over the PC synth's own endings:
how much of a closing T, P, M is lost, and how long an open vowel takes to fall by 20 and by 40 dB, for each TAIL. Own code, AGPL-3.0-or-later."""
import datetime, pathlib, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import vy_amp as A                                     # noqa: E402
RELS, HELD = (24, 64, 80, 100, 110), 60


def job(a):
    rel, after = a
    f = A.real_frame

    def longer():                                      # the same frame with TAIL (place 32) at 127
        n, fr, v = f()
        b = bytearray(fr); b[146 * v + 218 + 14:146 * v + 218 + 16] = (127 << 8).to_bytes(2, "little")
        return n, bytes(b), v
    A.real_frame = longer
    _, was, x, y, raw = A.one(("CHOIR", "AH", 60, HELD, after, dict(REL=rel)))
    return rel, was, x, y


def fall(x, y, n=480):
    """the amp's gain every 10 ms from key up, in dB (rms after over rms before)"""
    r = lambda q: np.sqrt((q[:len(q) // n * n].reshape(-1, n) ** 2).mean(1))      # noqa: E731
    a, b = r(x[32 * HELD:]), r(y[32 * HELD:])
    return 20 * np.log10(np.maximum(b, 1e-9) / np.maximum(a, 1e-9))


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    after = int(sys.argv[1]) if len(sys.argv) > 1 else 900
    t0 = time.time()
    out = HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_fade"
    out.mkdir()
    G, L = {}, [f"frames from {A.real_frame()[0].parent}", "", "the amp's fall after key up, dB, at " + ", ".join(f"{t} ms" for t in (50, 100, 150, 200, 300, 400, 500, 590) if t < after / 1.5)]
    with ProcessPoolExecutor(5) as ex:
        for rel, was, x, y in ex.map(job, [(r, after) for r in RELS]):
            G[rel] = fall(x, y)
            L.append(f"  REL {rel:3}: " + "  ".join(f"{G[rel][t // 10]:6.1f}" for t in (50, 100, 150, 200, 300, 400, 500, 590) if t // 10 < len(G[rel])))
    np.savez(out / "gain.npz", **{str(k): v for k, v in G.items()})
    L += ["", "an open vowel after key up (the synth's own fade, (1 - t / T)^2 with T = 70 ms x 2^((TAIL - 64) / 12), and the amp on top): ms to -20 dB / to -40 dB"]
    for tail in (64, 70, 76, 82, 88):
        T = 70 * 2 ** ((tail - 64) / 12)
        row = []
        for rel in RELS:
            t = np.arange(len(G[rel])) * 10 + 5.
            own = 40 * np.log10(np.maximum(1 - t / T, 1e-6)) + G[rel]
            at = lambda d: t[np.nonzero(own <= d)[0][0]] if (own <= d).any() else np.inf      # noqa: E731
            row.append(f"REL {rel}: {at(-20):3.0f} / {at(-40):3.0f}")
        L.append(f"  TAIL {tail} ({T:3.0f} ms)  " + "   ".join(row))
    L.append(f"{time.time() - t0:.0f} s")
    (out / "report.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L) + f"\n{out}")
