"""The stage 1 listening files for the owner.   python -B demos.py BANK_FOLDER      -> engine/reference/renders/<time>_chip_shaped_voices/
PC only. Our own little tunes. Voice data: VocalSet (CC BY 4.0). Our own code (Digivoice, AGPL-3.0-or-later)."""
import sys, pathlib, datetime, pickle, zlib
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; sys.path[:0] = [str(H), str(P / "engine/samples/voice_synth_v3_261219")]
import numpy as np
from concurrent.futures import ProcessPoolExecutor
SR = 48000; F = sys.argv[1] if len(sys.argv) > 1 else None; _c = {}
seq = lambda v, L, gap, ln, at=.3: [(at + gap * i, v, y, n, ln if len(q) == 0 else q[0]) for i, (y, n, *q) in enumerate(L)]                     # noqa: E731
chords = lambda v, C, dur, ln, at=.3: [(at + dur * i, v, y, n, ln) for i, (y, N) in enumerate(C) for n in N]                                     # noqa: E731
def tables():
    import vc_ref as R
    return _c.get("T") or _c.setdefault("T", R.Tables(F))
def new(sc, sec, kw={}, kn={}, beat=False):
    """times are where the VOWEL lands (the key goes down earlier by the consonant's length), as today's synth does it; beat: times are where the KEY goes down"""
    import vc_ref as R, check_sound as C
    T = tables(); s = R.Synth(T, **kw); S = [(a - (0 if beat else C.s_lead(T, v, y, n) / 24000), v, y, n, ln, dict(kn, **(q[0] if q else {}))) for a, v, y, n, ln, *q in sc]; return s.run(R.play(S, sec))
def old(sc, sec):
    import voices3 as W, vsynth3 as Z
    b = _c.get("b") or _c.setdefault("b", pickle.load(open(P / "data/voice_packs/voice_synth3_bank_261220-004911.pkl", "rb"))); o = np.zeros(int((sec + 2) * SR))
    for a in sc: x = W.sing(b, "CHOIR8" if a[1] == "CHOIR" else a[1], *a[2:5], np.random.default_rng(zlib.crc32(repr(a).encode()))); i = int((a[0] - Z.PRE) * SR); o[i:i + len(x)] += x
    return o[:int(sec * SR)]
SCAT = [("BAP", 55), ("DAP", 57), ("DOO", 60), ("BEE", 62), ("DOOT", 57), ("DOOWAH", 55), ("WOW", 52, .7), ("DAY", 59), ("HEY", 62), ("LA", 60), ("SKEE", 57), ("BOP", 50)]
CH = [("AH", (48, 55, 60, 64)), ("MOH", (45, 52, 57, 60)), ("LA", (43, 50, 59, 62)), ("OOH", (48, 55, 64, 67)), ("DOO", (53, 57, 60, 65)), ("WAH", (48, 55, 60, 64))]
MOVE = [("AH", (48, 55, 60, 64)), ("AH", (46, 53, 58, 65)), ("OOH", (45, 52, 60, 64)), ("OOH", (43, 50, 59, 62)), ("MAH", (41, 48, 57, 64)), ("LA", (43, 53, 59, 62)), ("AH", (48, 55, 60, 67))]
LOWB = [("DOOM", 40), ("BOH", 38), ("DOO", 36), ("OH", 35), ("BAH", 34), ("DOOM", 33), ("DOH", 36), ("OOH", 33, .9)]
fix = lambda L: [(dict(BAH="BA", DAH="DA").get(y, y), *q) for y, *q in L]                                                                        # noqa: E731
GROW = [(.3, "BIG", "AH", n, 7.2) for n in (48, 60)] + [(1.8, "BIG", "AH", n, 4.2) for n in (55, 64)] + [(3.3, "BIG", "AH", n, 1.3) for n in (52, 67, 71, 72)]
def jobs():
    J = {}
    for v, nm, L in (("SCAT", "a1_scat", SCAT), ("SCATF", "a2_scat_f", [(y, n + 12, *q) for y, n, *q in SCAT])): s = seq(v, L, .72, .40); J[nm] = [("1_today", "old", (s, 9.3)), ("2_cut_4bit_chip", "new", (s, 9.3))]
    s = seq("BASS", fix([("DOOM", 43), ("BOM", 41), ("DOOT", 45), ("BOP", 48), ("DOO", 50), ("DOH", 45), ("BOO", 43), ("BAH", 46), ("MOH", 41), ("OOH", 48)]), .8, .40); J["a3_bass"] = [("1_today", "old", (s, 8.8)), ("2_cut_4bit_chip", "new", (s, 8.8))]
    s = chords("CHOIR", CH, 1.4, 1.1); J["a4_choir"] = [("1_today", "old", (s, 9.)), ("2_cut_4bit_chip", "new", (s, 9.))]
    s = seq("BASS", fix(LOWB), .95, .55); J["b_low_bass"] = [("1_mouth_as_now", "new", (s, 8.4, dict(mouth=False))), ("2_bigger_mouth", "new", (s, 8.4))]
    s = chords("BIG", MOVE, 1.15, 1.12); J["c1_big_choir_chords"] = [("1_twenty_singers", "new", (s, 8.8)), ("2_eight_singers", "new", (s, 8.8, dict(crews=(8, 8))))]
    J["c2_big_choir_2_4_8_4_2_notes"] = [("1_twenty_singers", "new", (GROW, 8.)), ("2_eight_singers", "new", (GROW, 8., dict(crews=(8, 8))))]
    s = chords("CHOIR", [("LA", (48, 55, 60, 64)), ("MOH", (45, 52, 57, 60)), ("NO", (43, 50, 59, 62)), ("DOO", (48, 55, 64, 67)), ("WAH", (53, 57, 60, 65)), ("LOO", (48, 52, 55, 60))], 1.2, .9); J["d_choir_joins"] = [("1_full_crossfade", "new", (s, 7.8, dict(rule="fade"))), ("2_one_piece_per_pulse", "new", (s, 7.8))]
    q = [("DOO", 55), ("BA", 57), ("AH", 60), ("HEY", 57)]; s = [(.3 + 2.6 * k + .62 * i, "SCAT", y, n, .42, dict(AIR=a)) for k, a in enumerate((0, 32, 64, 96, 127)) for i, (y, n) in enumerate(q)]; J["e1_air_scat"] = [("0_32_64_96_127", "new", (s, 13.6))]
    s = [(.3 + 1.7 * k, "CHOIR", "AH", n, 1.4, dict(AIR=a)) for k, a in enumerate((0, 32, 64, 96, 127)) for n in (48, 55, 60, 64)]; J["e2_air_choir"] = [("0_32_64_96_127", "new", (s, 9.2))]
    L = [("LA", 55), ("NO", 57), ("BOP", 60), ("SKEE", 57), ("DOOT", 55), ("LA", 52), ("BAP", 50), ("DOO", 55)]; s = seq("SCAT", L, .5, .25, .5); J["f_on_the_beat"] = [("1_consonants_as_recorded", "beat", (s, 5., dict(short=None))), ("2_consonants_60_ms_at_most", "beat", (s, 5., dict(short=60)))]
    return J
def run(j):
    k, a = j
    if k == "old": return old(*a)
    if k == "new": return new(*a)
    y = new(*a, beat=True); t = np.arange(int(.03 * SR)) / SR; c = .22 * np.sin(2 * np.pi * 1600 * t) * np.exp(-t / .006)
    for q in a[0]: i = int(q[0] * SR); y[i:i + len(c)] += c * .6
    return y
if __name__ == "__main__":
    import vc_ref as R
    J = jobs(); L = [(nm, lab, (k, a)) for nm, X in J.items() for lab, k, a in X]; only = sys.argv[2:]; L = [q for q in L if not only or q[0].split("_")[0] in only]
    with ProcessPoolExecutor(5) as ex: Y = list(ex.map(run, [q[2] for q in L]))
    O = P / f"engine/reference/renders/{datetime.datetime.now():%y%m%d-%H%M%S}_chip_shaped_voices"; O.mkdir(); by = {}
    for (nm, lab, _), y in zip(L, Y): by.setdefault(nm, []).append((lab, y * .1 / np.sqrt(np.mean(y ** 2))))
    for nm, X in by.items():                                              # a pair has the same loudness
        g = min(1., .95 / max(np.abs(y).max() for _, y in X))
        for lab, y in X: R.wav(O / f"{nm}_{lab}.wav", y * g); print(nm, lab, round(len(y) / SR, 1), "s, peak %.2f" % np.abs(y * g).max(), "gain %.2f" % g)
    print(O)
