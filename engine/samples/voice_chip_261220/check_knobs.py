"""Voyce's page 3 and the wider SCOP and DRFT.      python -B check_knobs.py BANK_FOLDER [part ...]      parts: rest does stress clicks load
rest: with the new knobs at rest the sound is the same, sample for sample, as before they were added (history/vc_ref_v1_261220.py). Our own code (AGPL-3.0-or-later)."""
import sys, pathlib, types, json
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; sys.path[:0] = [str(H)]
import numpy as np, vc_ref as R, demo_knobs as D
from concurrent.futures import ProcessPoolExecutor
F = sys.argv[1] if len(sys.argv) > 1 else None; SR = 48000; NEWK = "RAND RATE VRAT VDLY STRK OPEN GRWL ROBO".split()
def v1():
    m = types.ModuleType("vc_ref_v1"); m.__file__ = str(H / "vc_ref.py"); sys.modules["vc_ref_v1"] = m; exec(compile((H / "history/vc_ref_v1_261220.py").read_text(encoding="utf8"), "vc_ref_v1", "exec"), m.__dict__); return m
def go(sc, sec, **K): return D.play((F, sc, sec, K))[0]
def rest(k):
    """scene k: many voices and syllables, the sixteen knobs anywhere (SCOP and DRFT up to their middle)"""
    O = v1(); g = np.random.default_rng(k); T = D.tab(F); Y = T.Y; sc = []
    for i in range(14):
        v = Y.VOICES[(i + k) % 6]; K = {} if k % 2 == 0 else {q: int(g.integers(0, 128)) for q in ("SIZE", "TONE", "CONS", "VELO", "GLID", "TAIL", "VIB", "SPRD", "VOWL")} | dict(SCOP=int(g.integers(0, 65)), DRFT=int(g.integers(0, 65)), vel=int(g.integers(1, 128)))
        sc.append((.15 * i, v, Y.LISTS[v][int(g.integers(len(Y.LISTS[v])))], int(g.integers(40, 76)), .4, K))
    a, b = R.Synth(T, short=None).run(R.play(sc, 3.)), O.Synth(T).run(O.play(sc, 3.)); return len(a), int((a != b).sum())
def f0(y, lo, hi, w=2400, h=480):
    o = []
    for a in range(0, len(y) - 2 * w, h): z = y[a:a + 2 * w] - y[a:a + 2 * w].mean(); S = np.fft.irfft(np.abs(np.fft.rfft(z * np.hanning(2 * w), 4 * w)) ** 2); L = np.arange(int(SR / hi), int(SR / lo)); i = L[np.argmax(S[L])]; p = (S[i - 1] - S[i + 1]) / (2 * (S[i - 1] - 2 * S[i] + S[i + 1])); o.append(SR / (i + p))
    return np.array(o)
def cen(y): Z = np.abs(np.fft.rfft(y * np.hanning(len(y)))) ** 2; q = np.fft.rfftfreq(len(y), 1 / SR); m = (q > 200) & (q < 3500); return (Z[m] * q[m]).sum() / Z[m].sum()
def does(_):
    o = []; V = [(.1, "SCAT", "AH", 57, 2.3, {})]; cents = lambda y: 1200 * np.log2(f0(y, 130, 270) / 220)                                        # noqa: E731
    for a in (0, 64, 127): c = cents(go(V, 2.7, VIB=90, VDLY=0, VRAT=a)[int(.6 * SR):int(2.3 * SR)]); c -= c.mean(); Z = np.abs(np.fft.rfft(c * np.hanning(len(c)), 4096)); o.append(f"VRAT {a}: {(np.argmax(Z[60:]) + 60) * 100 / 4096:.1f} swings a second")
    for a in (0, 36, 96): c = cents(go(V, 2.7, VIB=90, VDLY=a)[int(.2 * SR):int(2.3 * SR)]); w = np.array([np.ptp(c[i:i + 22]) for i in range(len(c) - 22)]); o.append(f"VDLY {a}: swinging from {np.argmax(w > 45) / 100 + .2:.2f} s")
    for a in (0, 64, 127): s = R.Synth(D.tab(F)); s.run(R.play([(.1, "SCAT", "NO", 55, .6, dict(RATE=a))], 1.)); o.append(f"RATE {a}, consonants at most 60 ms at rest: the vowel of NO comes {float(s.N[0].lead) / 24:.0f} ms after the key")
    for n in (43, 55, 67): o.append(f"STRK, note {n}: centre of the sound {' -> '.join('%.0f' % cen(go([(.1, 'SCAT', 'AH', n, .8, {})], 1., STRK=a)[int(.3 * SR):int(.8 * SR)]) for a in (0, 127))} Hz")
    for a in (0, 50, 127): y = go(D.jobs()["OPEN"][0], 2.2, OPEN=a); o.append(f"OPEN {a}: centre at 0.15, 0.3, 0.5, 0.9 s {[round(cen(y[int(t * SR):int((t + .08) * SR)])) for t in (.15, .3, .5, .9)]} Hz")
    for a in (0, 64, 127):
        y = go([(.1, "SCAT", "AH", 55, .9, {})], 1., GRWL=a)[int(.3 * SR):int(.9 * SR)]; Z = np.abs(np.fft.rfft(y * np.hanning(len(y)), 1 << 17)); b = lambda q: Z[int((q - 6) * (1 << 17) / SR):int((q + 6) * (1 << 17) / SR)].max(); o.append(f"GRWL {a}: the octave below {20 * np.log10(sum(b(196. * (i + .5)) for i in range(6)) / sum(b(196. * (i + 1)) for i in range(6))):.0f} dB against the voice")
    for a in (0, 64, 96, 127): c = cents(go(V, 2.7, SCOP=a, DRFT=0)[int(.1 * SR):int(1.5 * SR)]); m = np.median(c[60:]); o.append(f"SCOP {a}: starts {m - c[:12].min():.0f} cents low (smeared by the 0.1 s window), within 20 cents after {np.argmax(np.abs(c - m) < 20) / 100 + .05:.2f} s")
    W = [(.1, "SCAT", "AH", 57, 9.3, {})]
    for a in (0, 64, 127): c = cents(go(W, 9.5, SCOP=0, DRFT=a)[int(.5 * SR):int(9 * SR)]); o.append(f"DRFT {a}: pitch wanders {np.percentile(c, 98) - np.percentile(c, 2):.0f} cents in all")
    for a in (0, 127): c = cents(go(V, 2.7, VIB=60, ROBO=a)[int(.3 * SR):int(2.2 * SR)]); o.append(f"ROBO {a}: pitch moves {c.max() - c.min():.1f} cents")
    T = D.tab(F); pick = {}
    for a in (0, 19, 127): s = [R.Synth(T, seed=1)]; sc = [(.05 * i, "SCAT", "DOO", 55, .02, dict(RAND=a)) for i in range(60)]; got = []; f = s[0].start; s[0].start = lambda q, w: (f(q, w), got.append(q.y))[0]; [s[0].frame(x) for x in R.play(sc, 3.1)]; o.append(f"RAND {a}: {len(set(got))} different names in {len(got)} notes: {' '.join(sorted(set(got), key=T.Y.LISTS['SCAT'].index))}")
    return o
def stress(k, old=False):
    """all 24 knobs anywhere, jumping every 0.1 s, 16 notes from 0 to 127"""
    g = np.random.default_rng(100 + k); M = v1() if old else R; s = M.Synth(D.tab(F)); fr = []; rows = {}
    for t in range(1800):
        on = off = 0
        if t % 150 == 0: rows = {v: dict({q: int(g.choice([0, 127, g.integers(128)])) for q in M.KNOB if q != "ATK"}, VOICE=int(g.integers(6)), SYL=int(g.integers(28)), note=float(g.integers(0, 128)), vel=int(g.integers(1, 128))) for v in range(16)}
        if t % 300 == 0: on = 0xFFFF & int(g.integers(65536)) | 1
        if t % 300 == 220: off = 0xFFFF
        fr.append(M.make_frame(rows, on=on, off=off))
    y = s.run(fr); c = np.array(s.count); return bool(np.isfinite(y).all()), float(np.abs(s.voices).max()), int(c[:, 2].max()), int(c[:, 5].max()), s.skipped
def clicks(_):
    import check_moves as C
    fr = lambda on=0, **a: R.make_frame({3: a}, on=8 * on); sw = lambda k, mid=64, d=60: mid + d * np.sin(k / 40); o = []                            # noqa: E731
    X = {"choir, STRK turned": lambda k: fr(k == 0, note=72, VOICE=4, STRK=sw(k)), "choir, OPEN full": lambda k: fr(k == 0, note=60, VOICE=4, OPEN=127), "choir, GRWL turned": lambda k: fr(k == 0, note=55, VOICE=4, GRWL=sw(k)), "scat, GRWL full": lambda k: fr(k == 0, note=50, SYL=24, GRWL=127),
         "scat, ROBO turned": lambda k: fr(k == 0, note=55, SYL=24, ROBO=sw(k)), "scat, VRAT and VDLY turned": lambda k: fr(k == 0, note=57, SYL=24, VIB=127, VRAT=sw(k), VDLY=sw(k, 30, 30)), "scat, SCOP full, struck again": lambda k: fr(k % 250 == 0, note=[50, 57, 62][k // 250 % 3], SYL=8, SCOP=127),
         "scat LA, RATE 0": lambda k: fr(k % 400 == 0, note=57, SYL=21, RATE=0), "scat LA, RATE 127": lambda k: fr(k % 250 == 0, note=57, SYL=21, RATE=127), "choir, DRFT full": lambda k: fr(k == 0, note=60, VOICE=4, DRFT=127)}
    for nm, g in X.items(): s = R.Synth(D.tab(F)); y = s.run([g(k) for k in range(1200)]); o.append(f"{nm:34s} loudest moment above 13 kHz {C.high(y)[0]:.0f} dB against the voice; pieces left out {s.skipped}")
    return o
SH = (0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 17, 19, 21, 23, 24, 26)
def load(a):
    import check_load as CL
    v, y, K = a; k = np.array(json.loads((H / "load_prices.json").read_text())["core"]); Z = json.loads((H / "load_factors.json").read_text()); s = R.Synth(D.tab(F)); s.run(R.play([(.02, v, y, (36 if v == "BASS" else 60 if v == "CHOIR" else 48) + q, .5, K) for q in SH], .5)); c = np.array(s.count); m = len(c); g, gs, ms, _ = CL.work([s], m)
    L = 33.42 + 100 / 666667 * (Z["core"] * (np.stack([c[:, 4], c[:, 2], c[:, 0], g, gs], 1) @ k) + Z["cache"] * 100 * ms); return float(L[300:700].mean()), float(L[60:].max())
if __name__ == "__main__":
    W = sys.argv[2:] or ["rest", "does", "stress", "clicks", "load"]; LD = [(v, y, K) for v, y in (("SCAT", "AH"), ("CHOIR", "AH"), ("CHOIR", "LA")) for K in ({}, dict(STRK=127), dict(OPEN=127), dict(GRWL=127), dict(ROBO=127), dict(SCOP=127), dict(RATE=0), dict(STRK=127, OPEN=127, GRWL=127, SCOP=127, VIB=127))]
    with ProcessPoolExecutor(5) as ex:
        A = {w: list(ex.map(*dict(rest=(rest, range(10)), does=(does, [0]), stress=(stress, range(8)), clicks=(clicks, [0]), load=(load, LD))[w], chunksize=1)) if 0 else ex.map(*dict(rest=(rest, range(10)), does=(does, [0]), stress=(stress, range(8)), clicks=(clicks, [0]), load=(load, LD))[w]) for w in W}
        for w, r in A.items():
            r = list(r); print(f"\n## {w}")
            if w == "rest": print(f"{len(r)} scenes, {sum(a for a, _ in r):,} samples, {sum(b for _, b in r)} differ")
            elif w == "stress": print(f"{len(r)} scenes of 16 notes, every knob jumping: all numbers finite {all(a[0] for a in r)}, largest sample of a voice {max(a[1] for a in r):.2f}, at most {max(a[2] for a in r)} singing, {max(a[3] for a in r)} places, pieces left out {sum(a[4] for a in r)}")
            elif w == "load":
                print("| 16 notes | knobs | held | worst frame | more than at rest |\n|---|---|---|---|---|"); b = None
                for (v, y, K), (a, m) in zip(LD, r): b = (a, m) if not K else b; print(f"| {v} {y} | {' '.join(f'{q} {x}' for q, x in K.items()) or 'at rest'} | {a:.1f} | {m:.1f} | {a - b[0]:+.1f}, {m - b[1]:+.1f} |")
            else: print("\n".join("- " + x for x in r[0]))
