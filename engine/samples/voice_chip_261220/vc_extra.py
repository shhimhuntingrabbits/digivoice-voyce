"""Possible extra knobs for Voyce, taken from the first engine (VOX): a try-out on the PC, not part of the reference.
    python -B engine\\samples\\voice_chip_261220\\vc_extra.py BANK_FOLDER [names]      -> engine/reference/renders/<time>_voyce_extra_knobs/ and a table of the extra work
vc_ref.py stays as it is. This reads it and changes only the lines below, so each entry shows how little the knob needs. Knob meanings: docs/vox_engine_spec.md (VOX).
Notes: docs/voyce_knobs_261220.md. Voice data: VocalSet (CC BY 4.0). Our own code (Digivoice, AGPL-3.0-or-later)."""
import re, sys, pathlib, types, copy, datetime
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; sys.path[:0] = [str(H)]
import numpy as np
from concurrent.futures import ProcessPoolExecutor
EDITS = [                                                             # all settings 0..1 unless said; X = what the knobs stand at
    # VRAT: 1 = as now, 0.5 .. 2 times as fast
    ("(f(4.8) + f(.8) * s.r()) * f(1 / BR)", "(f(4.8) + f(.8) * s.r()) * f(X.get('VRAT', 1.) / BR)"),
    # VDLY: the vibrato begins after so many ms (450 now)
    ("if vib > 0 and t > ms(450):", "if vib > 0 and t > ms(X.get('VDLY', 450)):"), ("up((t - ms(450)) * f(2.5 / BR))", "up((t - ms(X.get('VDLY', 450))) * f(2.5 / BR))"),
    # RAND: so many names after SYL to pick from
    ('q.y = L[min(int(k["SYL"]), len(L) - 1)]', 'q.y = L[(min(int(k["SYL"]), len(L) - 1) + (int(s.r() * (X["RAND"] + 1)) if X.get("RAND") else 0)) % len(L)]'),
    # RATE: consonants 0.5 .. 2 times as fast (their tables are shortened in tables())
    ("st = C.V0 + TWO * t  ", "st = C.V0 + TWO * t * f(X.get('RATE', 1.))  "), ("TWO * M.lead + ms(44)", "TWO * M.lead0 + ms(44)"),
    # STRK: the mouth follows the note, 12 % an octave at 1, from the middle of the voice
    ("        a = f(1 / math.sqrt(max(q.ng, 1)))", "        if X.get('STRK'):\n            m = pow2(clip((note * f(1 / 256) - f(dict(BASS=45, SCAT=55, SCATF=67).get(q.voice, 60))) * f(-.175 / 12), f(-.4), f(.4)) * f(X['STRK']))\n            sz, szi = sz * m, szi / m\n        a = f(1 / math.sqrt(max(q.ng, 1)))"),
    # OPEN: each note opens from OO to its own vowel, in 80 to 600 ms
    ('vowl = (q.k["VOWL"] - 64) * f(1 / 32)', "vowl = (q.k['VOWL'] - 64) * f(1 / 32) + (f(4 * X['OPEN'] ** .5) * ease(up(ONE - max(q.t, ZERO) / ms(80 + 520 * X['OPEN']))) if X.get('OPEN') else ZERO)"),
    # SCOP wide: up to 7 semitones, slower
    ('scoop = f(q.pre["scoop"]) * q.k["SCOP"] * f(1 / 64) * q.sc', 'scoop = (f(q.pre["scoop"]) + f(X.get("SCOP", 0.))) * q.k["SCOP"] * f(1 / 64) * q.sc'), ("math.exp(-BLK / (.028 * BR))", "math.exp(-BLK / ((.07 if X.get('SCOP') else .028) * BR))"),
    # ROBO: no drift, no scoop, exact semitones, and one single pulse of the recording said over and over
    ('q.k["DRFT"] * f(3 / 64)', 'q.k["DRFT"] * f(3 / 64) * f(1 - X.get("ROBO", 0))'), ("z = LN * ce\n", "z = LN * ce * f(1 - X.get('ROBO', 0))\n"), ("* f(q.pre[\"human\"]))", "* f(q.pre[\"human\"] * (1 - X.get('ROBO', 0))))"),
    ("J = g.J[i] + hop * W.Pi * g.D[i]", "J = g.J[i] + hop * W.Pi * g.D[i] * f(1 - X.get('ROBO', 0))"),
    # GRWL: every other pulse weaker and a little late, unevenly: an octave lower rumbles along. FRY: now and then a pulse stays away for a while
    ("            s.lay(q, g, L, Ts, Tsi, size, sizei)\n", "            if X.get('GRWL') and voiced:\n                a = f(X['GRWL'])\n                if g.slot & 1:\n                    b = ONE - a * (f(.55) + f(.35) * s.r())\n                    L = [(p[0], p[1], p[2], p[3] * b, p[4]) for p in L]\n                hop = hop * (ONE + a * f(.07 if g.slot & 1 else -.07))\n"
     "            if X.get('FRY') and voiced and s.r() < f(.5 * X['FRY']):\n                hop = hop * (f(1.6) + f(.9) * s.r())\n            s.lay(q, g, L, Ts, Tsi, size, sizei)\n")]
def module(X):
    t = (H / "history/vc_ref_v1_261220.py").read_text(encoding="utf8")
    for a, b in EDITS: assert t.count(a) == 1, (t.count(a), a); t = t.replace(a, re.sub(r"\bX(?=\.get|\[['\"])", 'KX', b))
    m = types.ModuleType("vc_ref_extra"); m.__file__ = str(H / "vc_ref.py"); m.KX = X; sys.modules["vc_ref_extra"] = m; exec(compile(t, "vc_ref_extra", "exec"), m.__dict__); return m
_T = {}
def tables(F, rate=1.):
    import vc_ref as R
    if F not in _T: _T[F] = R.Tables(F)
    T = _T[F]
    for k in T.p.values(): k.lead0 = k.lead
    if rate == 1: return T
    T = copy.copy(T); T.p = {a: (copy.copy(k) if k.kind == 1 else k) for a, k in T.p.items()}; T.at = dict(T.at); T.rows = {a: copy.copy(r) for a, r in T.rows.items()}
    for a, k in T.p.items():
        if k.kind == 1: T.at[id(k)] = _T[F].at[id(_T[F].p[a])]; k.lead = np.float32(np.ceil(float(k.lead) / rate))
    for r in T.rows.values():
        if r.cons: r.join, r.jl = np.float32(r.join / rate), np.float32(r.jl / rate)
    return T
def synth(F, sc, sec, X, seed=1):
    M = module(X); T = tables(F, X.get("RATE", 1.)); s = M.Synth(T, seed=seed); y = s.run(M.play(sc, sec)); return s, y
def seq(v, L, gap, ln, at=.1, **k): return [(at + gap * i, v, y, n, ln, dict(k)) for i, (y, n) in enumerate(L)]
def jobs():
    A = "AH"; J = {}; TUNE = [("DOO", n) for n in (55, 57, 60, 62, 60, 57, 55, 52)]
    J["RAND_0_then_4_then_20_names"] = [(seq("SCAT", TUNE, .32, .2), 2.8, dict(RAND=a)) for a in (0, 4, 20)]
    C = [("LA", 55), ("NO", 57), ("BOP", 60), ("DAY", 57)]; J["RATE_slow_now_fast"] = [(seq("SCAT", C, .62, .36), 2.8, dict(RATE=a)) for a in (.5, 1., 2.)]
    V = [(.1, "SCAT", A, 57, 2.3, dict(VIB=90))]; J["VRAT_slow_now_fast"] = [(V, 2.7, dict(VRAT=a, VDLY=250)) for a in (.6, 1., 1.6)]; J["VDLY_at_once_now_late"] = [(V, 2.7, dict(VDLY=a)) for a in (0, 450, 1200)]
    S = [(.1 + .55 * i, "SCAT", "DOO" if i % 2 else A, n, .42, {}) for i, n in enumerate((43, 48, 55, 62, 67))]; J["STRK_off_then_full_low_to_high"] = [(S, 3., dict(STRK=a)) for a in (0, 1.)]
    ch = lambda y, N, at=.1, ln=1.7, v="CHOIR": [(at, v, y, n, ln, {}) for n in N]; J["OPEN_off_half_full_choir"] = [(ch(A, (48, 55, 60, 64)), 2.2, dict(OPEN=a)) for a in (0, .4, 1.)]
    G = seq("SCAT", [("BA", 50), ("AH", 53), ("DOO", 55), ("HEY", 57)], .6, .48); J["GRWL_off_half_full"] = [(G, 2.7, dict(GRWL=a)) for a in (0, .5, 1.)]
    B = seq("BASS", [("DOOM", 38), ("BOH", 41), ("OH", 36), ("BA", 43)], .7, .5); J["FRY_off_half_full_bass"] = [(B, 3.1, dict(FRY=a)) for a in (0, .4, 1.)]
    R = seq("SCAT", [("DOO", 50), ("AH", 53), ("DAY", 55), ("WOW", 48)], .62, .5); J["ROBO_off_then_full"] = [(R, 2.8, dict(ROBO=a)) for a in (0, 1.)]
    Z = seq("SCAT", [("AH", 57), ("DOO", 60), ("HEY", 62), ("LA", 55)], .62, .5); J["SCOP_0_then_full_now_then_full_if_widened"] = [(Z2, 2.8, x) for Z2, x in ((seq("SCAT", [("AH", 57), ("DOO", 60), ("HEY", 62), ("LA", 55)], .62, .5, SCOP=a), x) for a, x in ((0, {}), (127, {}), (127, dict(SCOP=330.))))]
    return J
def part(a): F, sc, sec, X = a; s, y = synth(F, sc, sec, X); return y, s.skipped
SH = (0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24, 26)
def price(a):
    """extra load in points against the same chord without the knob: load_count.py's prices (an estimate)"""
    import json, check_load as CL
    F, nm, v, y, X = a; k = np.array(json.loads((H / "load_prices.json").read_text())["core"]); K = json.loads((H / "load_factors.json").read_text()); s, _ = synth(F, [(.02, v, y, (36 if v == "BASS" else 48) + q, .5, {}) for q in SH], .5, X); c = np.array(s.count); m = len(c); g, gs, ms, _ = CL.work([s], m)
    L = 100 / 666667 * (K["core"] * (np.stack([c[:, 4], c[:, 2], c[:, 0], g, gs], 1) @ k) + K["cache"] * 100 * ms); return nm, v, y, 33.42 + L[300:700].mean(), 33.42 + L[60:].max()
if __name__ == "__main__":
    import vc_ref as R
    F = sys.argv[1]; only = sys.argv[2:]; J = {n: q for n, q in jobs().items() if not only or n.split("_")[0] in only}; L = [(F, *q) for X in J.values() for q in X]
    W = [(F, "none", v, y, {}) for v, y in (("SCAT", "AH"), ("CHOIR", "AH"), ("BASS", "OH"))] + [(F, n, v, "AH", X) for n, X in (("OPEN", dict(OPEN=1.)), ("GRWL", dict(GRWL=1.)), ("STRK", dict(STRK=1.)), ("ROBO", dict(ROBO=1.))) for v in ("SCAT", "CHOIR")] + [(F, "FRY", "BASS", "OH", dict(FRY=1.))]
    with ProcessPoolExecutor(5) as ex: Y = ex.map(part, L); Q = ex.map(price, W if not only else []); Y = list(Y); Q = list(Q)
    O = P / f"engine/reference/renders/{datetime.datetime.now():%y%m%d-%H%M%S}_voyce_extra_knobs"; O.mkdir(); i = 0
    for n, X in J.items():
        z = Y[i:i + len(X)]; i += len(X); y = np.concatenate([np.append(q[0], np.zeros(14400)) for q in z]); y = y * min(.1 / np.sqrt(np.mean(y ** 2)), .95 / np.abs(y).max()); R.wav(O / f"{n}.wav", y)
        hf = [np.sqrt(np.mean(q[0] ** 2)) for q in z]; print(n, round(len(y) / 48000, 1), "s, peak %.2f" % np.abs(y).max(), "levels dB", np.round(20 * np.log10(np.array(hf) / hf[0]), 1), "left out", [q[1] for q in z])
    b = {q[1]: q for q in Q if q[0] == "none"}
    for nm, v, y, a, w in Q: print(f"| {nm} | {v} {y}, 16 notes | {a:.1f} | {a - b[v][3]:+.1f} | worst {w:.1f} {w - b[v][4]:+.1f} |")
    print(O)
