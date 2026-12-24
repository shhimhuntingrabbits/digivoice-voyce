"""Voyce stage 3 (2026-12-22): the engine on the PC against the reference, sample for sample.   python -B engine/voyce/vy_check.py            -> engine/voyce/checks/<time>_pc.txt, exit 0 = the same
Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import datetime, pathlib, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
SH = (0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24, 26)
KN = ["SIZE", "TONE", "CONS", "VELO", "PTCH", "ATK", "GLID", "TAIL", "SCOP", "VIB", "DRFT", "SPRD", "VOWL", "RAND", "RATE", "VRAT", "VDLY", "STRK", "OPEN", "GRWL", "ROBO", "SING"]


def scenes():
    """name -> (score, seconds, knobs)"""
    import vy_ref, vc_sylls as Y                      # vy_ref: so that frames carry SING
    X, r = {}, np.random.default_rng(5)
    base = dict(CLASSIC=50, SCAT=55, SCATF=67, BASS=43)
    for v, n in base.items():
        L = Y.LISTS[v]
        for a in range(0, len(L), 7):
            X[f"{v} {L[a]}.."] = ([(.02 + .55 * i, v, y, n + int(r.integers(-7, 8)), float(r.choice([.06, .2, .4])), {}) for i, y in enumerate(L[a:a + 7])], 4.2, {})
    for v, ln in (("CHOIR", 8), ("BIG", 4)):
        for a in range(0, 16, 4):
            X[f"{v} {a}"] = ([(.02 + .7 * i, v, y, 48 + SH[(i + a) % 9] + q, .5, {}) for i, y in enumerate(Y.LISTS[v][a:a + 4]) for q in (0, 7, 12, 16)[:ln]], 3.2, {})
    for i in range(24):                                   # every knob at random
        v = Y.VOICES[i % 6]
        X[f"knobs {i} {v}"] = ([(.02 + .3 * j, v, Y.LISTS[v][int(r.integers(0, len(Y.LISTS[v])))], int(r.integers(30, 84)), float(r.choice([.1, .3, .5])), dict({k: int(r.integers(0, 128)) for k in KN if r.random() < .45}, vel=int(r.integers(1, 128)))) for j in range(9)], 3.4, {})
    X["12 high notes, Choir"] = ([(.02, "CHOIR", "AH", 72 + s, .6, {}) for s in SH[:12]], 1.2, {})
    X["16 notes, Choir LA"] = ([(.02, "CHOIR", "LA", 60 + s, .6, {}) for s in SH], 1.2, {})
    X["16 notes, Big Choir"] = ([(.02 + .01 * i, "BIG", "WAH", 48 + s, .6, {}) for i, s in enumerate(SH)], 1.2, {})
    for v in ("CHOIR", "BIG"):
        X[f"SING, {v}"] = ([(.02 + .5 * i, v, y, 52 + q, .4, dict(SING=z)) for i, (y, z) in enumerate((("AH", 0), ("WAH", 32), ("LA", 64), ("DOO", 96), ("NO", 126), ("MOH", 127))) for q in (0, 7, 12)], 3.3, {})
    for i in range(6):                                    # every knob at one of its ends or in the middle, all at once
        v = Y.VOICES[i]
        X[f"ends {i} {v}"] = ([(.01 + .35 * j, v, Y.LISTS[v][int(r.integers(0, len(Y.LISTS[v])))], int(r.choice([0, 24, 48, 60, 72, 96, 127])), .25, dict({k: int(r.choice([0, 64, 127])) for k in KN}, vel=int(r.choice([1, 127])))) for j in range(6)], 2.6, {})
    X["held an hour and a half"] = ([(.02 + .1 * i, v, y, n, 1.2, dict(VIB=60)) for i, (v, y, n) in enumerate((("CLASSIC", "AH", 50), ("SCAT", "BAP", 57), ("BASS", "BOM", 43), ("CHOIR", "LA", 64), ("BIG", "OOH", 52)))], 2.2, {})
    X["mixed voices"] = ([(.02 + .08 * i, Y.VOICES[i % 6], Y.LISTS[Y.VOICES[i % 6]][i % 13], 45 + 2 * i, .3, {}) for i in range(20)], 2.6, {})
    return X


def rough(n, seed):
    """frames no player would send: notes over notes on one voice, machine changes, bends, knobs that jump every few frames, words no knob can give"""
    import vc_ref as R, vy_ref
    r, F, rows = np.random.default_rng(seed), [], {v: dict(note=60) for v in range(16)}
    for k in range(n):
        on = off = 0
        for v in range(16):
            q = rows[v]
            if r.random() < .012:
                on |= 1 << v
                q["note"] = float(r.integers(24, 90)) + float(r.random())
                q["VOICE"], q["SYL"], q["vel"] = int(r.integers(0, 6)), int(r.integers(0, 30)), int(r.integers(0, 128))
            if r.random() < .015:
                off |= 1 << v
            if r.random() < .002:
                q["machine"] = 5 if q.get("machine", 5) != 5 else 2
            if r.random() < .03:
                q[KN[int(r.integers(0, len(KN)))]] = int(r.integers(0, 256 if seed % 2 else 128)) % 256
            if r.random() < .05:
                q["note"] = min(max(q["note"] + float(r.normal()) * .5, 0), 127)
        fr = R.make_frame(rows, on, off)
        if seed >= 8:                                  # LFOs on every knob: PTCH, SIZE and VOWL glide, and all words have a part below the step
            w = np.frombuffer(fr, "<u2").copy()
            for v in range(16):
                a = (146 * v + 218) // 2
                w[a:a + 40] += r.integers(0, 256, 40).astype("<u2")
                for j, s in enumerate((48, 49, 50)):
                    if (v + j) % 3 == seed % 3 or v % 5 == 0:
                        w[a + s - 25] = int((.5 + .5 * np.sin(k * (.004 + .003 * v + .01 * j) + v)) * 0x7F00)
            fr = w.tobytes()
        F.append(fr)
    return F


AGE = (600, 2. ** 28 - 6400)                              # frame, and how old every sounding note becomes in it ("held an hour and a half"): 0.13 s later its time goes back
def aged(e, F, poke, at, run):                             # noqa: E302
    """run the frames, with every note that sounds made that old before frame AGE[0]. at: where the notes stand; poke(address, word)"""
    n = e.u.recs["Note"]
    a, on, t = run(F[:AGE[0]]), n.at["on"][0], n.at["t"][0]
    for v in range(16):
        if poke(at + 4 * (n.words * v + on)):
            poke(at + 4 * (n.words * v + t), int(np.float32(AGE[1]).view("<u4")))
    return a, run(F[AGE[0]:])


_c = {}


def work(a):
    nm, sc = a
    import vc_ref as R, vy_pc, vy_ref
    e = _c.get("e") or _c.setdefault("e", vy_pc.Engine())
    t0 = time.time()
    F = rough(*sc) if nm.startswith("rough") else R.play(sc[0], sc[1], sc[2])
    s = vy_ref.Synth(e.T.T)
    s.age = AGE if nm.startswith("held") else None
    s.run(F)
    e.reset()
    if s.age:
        c = []
        y = np.concatenate(aged(e, F, lambda a, x=None: e.d.peek(a) if x is None else e.d.poke(a, x), e.u.places["NOTES"], lambda f: (e.run(f), c.append(e.count))[0]), 1)
        e.count = np.concatenate(c)
    else:
        y = e.run(F)
    own = np.array([np.frombuffer(fr, "<u2", 16, 148) == 5 for fr in F]).T.repeat(32, 1)      # a track on another machine is not ours to write
    y, s.voices = np.where(own, y, 0), np.where(own, s.voices, 0)
    d = y != s.voices
    c = np.array(s.count)
    msg = ""
    if d.any():
        t = int(np.nonzero(d.any(0))[0][0])
        v = int(np.nonzero(d[:, t])[0][0])
        msg = f"first at frame {t // 32} sample {t % 32} voice {v}: {y[v, t]!r} for {s.voices[v, t]!r}; {int(d.sum())} samples"
    p = np.nonzero(e.count[:, 2] != c[:, 0])[0]
    if len(p):
        msg += f"; pulses differ from frame {p[0]} ({e.count[p[0], 2]} for {c[p[0], 0]})"
    return nm, len(F), msg, float(np.abs(y).max()), int(c[:, 2].max()), int(c[:, 5].max()), s.skipped, s.lost, float(e.d.lowest()), time.time() - t0


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    import vy_pc
    vy_pc.build()
    J = list(scenes().items()) + [(f"rough {i}", (700, i)) for i in range(11)]
    if len(sys.argv) > 1:
        J = [j for j in J if any(a in j[0] for a in sys.argv[1:])]
    t0, bad, rows = time.time(), 0, []
    with ProcessPoolExecutor(6) as ex:
        for nm, n, msg, pk, si, po, sk, lost, low, t in ex.map(work, J):
            bad += bool(msg)
            rows.append(f"{nm:24} {n:5} frames, peak {pk:.2f}, singers {si}, places {po}, left out {sk} grains {lost} shots, lowest place read {low:.0f}: {msg or 'the same'}  ({t:.0f} s)")
            print(rows[-1], flush=True)
    rows.append(f"{len(J)} scenes, {bad} differ, {time.time() - t0:.0f} s: {'PASS' if not bad else 'FAIL'}")
    print(rows[-1])
    if len(sys.argv) == 1:
        (HERE / "checks").mkdir(exist_ok=True)
        (HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_pc.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    raise SystemExit(bool(bad))
