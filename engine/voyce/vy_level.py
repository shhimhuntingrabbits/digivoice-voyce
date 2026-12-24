"""Voyce (2026-12-22): do the AMP page's stock starting values suit it, and is Voyce as loud as a stock machine?   python -B engine/voyce/vy_level.py

Plays notes through the firmware's own per-frame routine with the main processor's own frame (vy_amp.py's way) and reads each voice before and after the amp stage:
the amp's rise in 1 ms steps on DAP (ATK 8 against 0), its sag on a held AH (SUS 96 against 127), and the level after the amp of single notes, beside FM Tone's fresh sound (dnfw's init_sound).
Own code, AGPL-3.0-or-later."""
import datetime, pathlib, struct, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import vy_amp as A                                     # noqa: E402
J = [("CHOIR", "AH", 60, 700, 1, {}), ("CHOIR", "AH", 60, 700, 1, dict(SUS=127)), ("SCAT", "DAP", 55, 330, 1, {}), ("SCAT", "DAP", 55, 330, 1, dict(ATK=0)),
     ("SCAT", "LA", 55, 330, 1, {}), ("BASS", "DOO", 43, 330, 1, {}), ("BIG", "AH", 60, 330, 1, {}), ("SCATF", "LA", 67, 330, 1, {}), ("FM TONE",) * 2 + (60, 330, 0, {})]


def fm(n):
    """a fresh FM Tone: the track buffer the mixer gets, note 60, velocity 100 as dnfw's init sound has it"""
    import tempfile
    r = A.W.Rig(pathlib.Path(tempfile.mkdtemp(dir=HERE / "work")))
    m4, X = r.g.m4, r.X
    sound, machines = m4.init_sound(X.STOCK)
    e, y = r.engine(None), []
    for i in range(n):
        q = r.block(e, bytes(m4.make_frame(sound, 0, trig=i == 0, machine_params=machines.get(0))))["final"]
        y.append(np.array(q[0], "<u4").view("<f4").astype(float))
    y = np.concatenate(y)
    return y


def job(a):
    if a[0] == "FM TONE":
        y = fm(a[3])
        return a, {}, y, y
    _, was, x, y, _ = A.one(a)
    return a, was, x, y


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    t0 = time.time()
    out = HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_level"
    out.mkdir()
    rms = lambda q, n: np.sqrt((q[:len(q) // n * n].reshape(-1, n) ** 2).mean(1))      # noqa: E731
    db = lambda q: 20 * np.log10(np.maximum(q, 1e-9))      # noqa: E731
    L = []
    with ProcessPoolExecutor(6) as ex:
        for i, (a, was, x, y) in enumerate(ex.map(job, J)):
            np.savez(out / f"{i}_{a[0]}_{a[1]}.npz", x=x, y=y)
            L.append(f"\n{a[0]} {a[1]}, note {a[2]}, {a[5] or 'as sent'}: {was}")
            s = y[:32 * a[3]]
            L.append(f"  after the amp: 60 to 200 ms {db(np.sqrt((s[2880:9600] ** 2).mean())):.1f} dB rms, peak {db(np.abs(s).max()):.1f} dB")
            if was:
                g1, g2 = (db(rms(y, n)) - db(rms(x, n)) for n in (48, 2400))
                L.append("  the amp, each ms from key down: " + " ".join(f"{v:.1f}" for v in g1[:16]) + "  | Voyce before it: " + " ".join(f"{v:.0f}" for v in db(rms(x, 48))[:16]))
                L.append("  the amp, each 50 ms: " + " ".join(f"{v:.1f}" for v in g2))
    L.append(f"{time.time() - t0:.0f} s")
    (out / "report.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L) + f"\n{out}")
