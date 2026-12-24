"""Today's synth (vsynth3.py, today's bank) against the chip-shaped one (vc_ref.py, the cut 4-bit bank): the same syllables, notes and lengths.
    python -B check_sound.py make BANK_FOLDER OUT_FOLDER          clips, then level, pitch, tone and clicks -> OUT/measure.md
    tools\\speech_judge_261219\\pyvenv\\Scripts\\python -B check_sound.py judge OUT_FOLDER MODEL 0/3          the speech recognisers (as in the version 3 work), one part of three; then
    python -B check_sound.py report OUT_FOLDER MODEL          -> OUT/judge_MODEL.md
Our own code (Digivoice, AGPL-3.0-or-later). Recognisers: judge.py of voice_synth_v3_261219 (credits there)."""
import sys, pathlib, json, pickle
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; P = H.parents[2]; V3 = P / "engine/samples/voice_synth_v3_261219"; sys.path[:0] = [str(H), str(V3), str(P / "tools/vox_cf/fullsynth_plan_261220")]
import numpy as np
NOTES = dict(SCAT=(50, 57, 62), SCATF=(62, 67, 74), BASS=(38, 43, 50), CLASSIC=(45, 52)); SR = 48000; LN = .42; _c = {}
def old(a):
    import vsynth3 as Z, voices3 as W
    v, y, n, sd, _ = a; b = _c.setdefault("b", None) or _c.update(b=pickle.load(open(P / "data/voice_packs/voice_synth3_bank_261220-004911.pkl", "rb"))) or _c["b"]; return W.sing(b, v, y, n, LN, np.random.default_rng(sd))
def new(a):
    import vc_ref as R
    v, y, n, sd, F = a; T = _c.get("T") or _c.setdefault("T", R.Tables(F)); s = R.Synth(T, seed=sd); L = s_lead(T, v, y, n); x = s.run(R.play([(0., v, y, n, LN, {})], LN + 1.1)); c = int((L / 24000 - .14) * SR); x = x[c:] if c >= 0 else np.append(np.zeros(-c), x); return x
def s_lead(T, v, y, n):
    w = T.crew[v, n]; q = [T.rows[v, y, c[0]] for c in w[:8 if v == "CHOIR" else 20]]; m = max([T.p[r.cons].lead for r in q if r.cons] + [T.p[r.shot].lead for r in q if r.shot] + [r.ld for r in q]); return float(np.ceil(m / 16) * 16)
def small(x):
    import vt; x = np.trim_zeros(x, "b"); x = vt.resample(x[:len(x) // 3 * 3], 1 / 3); return (x * .1 / np.sqrt(np.mean(x ** 2))).astype(np.float32)
def measure(x, n):
    """level of the held part (dB), pitch error and wobble (cents), loudest click above 13 kHz against the voice (dB)"""
    import vt
    a, b = int(.28 * SR), int(.48 * SR); L = 20 * np.log10(np.sqrt(np.mean(x[a:b] ** 2)) + 1e-9); f0, _ = vt.track(x[int(.2 * SR):int(.54 * SR)], SR, lo=50, hi=1100, win=.06); c = 1200 * np.log2(np.maximum(f0[f0 > 0], 1) / (440 * 2 ** ((n - 69) / 12))); c = c[np.abs(c) < 300]
    F = np.fft.rfft(x); q = np.fft.irfft(F * (np.fft.rfftfreq(len(x), 1 / SR) > 13000), len(x)); k = 20 * np.log10(np.sqrt(np.convolve(q ** 2, np.ones(96) / 96, "same")).max() / np.sqrt(np.mean(x[a:b] ** 2))); return L, float(np.median(c)) if len(c) else np.nan, float(np.std(c)) if len(c) else np.nan, k
def tone(a, c):
    m = min(len(a), len(c)); W = np.hanning(512); e = np.linspace(2, 30, 21); hz = 1960 * (np.linspace(1, 21, 21) + .53) / (26.28 - np.linspace(1, 21, 21)); fr = np.arange(257) * 16000 / 512; BD = np.array([np.clip(1 - np.abs(fr - h) / max(60., h * .12), 0, 1) for h in hz]).T
    sp = lambda x: np.log10(np.array([np.abs(np.fft.rfft(x[k:k + 512] * W)) ** 2 for k in range(1600, m - 512, 256)]).mean(0) @ BD + 1e-9) * 10; d = sp(a) - sp(c); return float(np.sqrt(np.mean((d - d.mean()) ** 2)))
if __name__ == "__main__":
    if sys.argv[1] == "make":
        from concurrent.futures import ProcessPoolExecutor
        import vc_sylls as Y; F, O = sys.argv[2], pathlib.Path(sys.argv[3]); O.mkdir(parents=True); J = [(v, y, n, 41 + i, F) for v in NOTES for y in Y.LISTS[v] for i, n in enumerate(NOTES[v])]
        with ProcessPoolExecutor(6) as ex: A = list(ex.map(old, J, chunksize=8)); B = list(ex.map(new, J, chunksize=8)); MA = list(ex.map(measure, A, [j[2] for j in J], chunksize=16)); MB = list(ex.map(measure, B, [j[2] for j in J], chunksize=16))
        SA, SB = [small(x) for x in A], [small(x) for x in B]; np.savez(O / "clips.npz", jobs=json.dumps([j[:4] for j in J]), **{f"a{i}": x for i, x in enumerate(SA)}, **{f"b{i}": x for i, x in enumerate(SB)}); D = [tone(a, b) for a, b in zip(SA, SB)]
        MA, MB = np.array(MA), np.array(MB); out = [f"# Today's synth against the chip-shaped one ({pathlib.Path(F).name}), {len(J)} clips", "", "| voice | level new minus today, dB: middle, widest | level spread today / new | pitch off, cents: today / new (worst) | wobble, cents | click above 13 kHz, dB: today / new (worst) | tone distance, dB: middle / worst tenth |", "|---|---|---|---|---|---|---|"]
        for v in NOTES:
            i = np.array([j[0] == v for j in J]); d = MB[i, 0] - MA[i, 0]; out.append(f"| {v} | {np.median(d):+.1f}, {d.min():+.1f} to {d.max():+.1f} | {MA[i, 0].std():.1f} / {MB[i, 0].std():.1f} | {np.nanmedian(abs(MA[i, 1])):.1f} ({np.nanmax(abs(MA[i, 1])):.0f}) / {np.nanmedian(abs(MB[i, 1])):.1f} ({np.nanmax(abs(MB[i, 1])):.0f}) | {np.nanmedian(MA[i, 2]):.1f} / {np.nanmedian(MB[i, 2]):.1f} | {np.median(MA[i, 3]):.0f} ({MA[i, 3].max():.0f}) / {np.median(MB[i, 3]):.0f} ({MB[i, 3].max():.0f}) | {np.median(np.array(D)[i]):.1f} / {np.percentile(np.array(D)[i], 90):.1f} |")
        out += ["", "Furthest apart in tone: " + ", ".join(f"{J[i][0]} {J[i][1]} {J[i][2]}: {D[i]:.1f}" for i in np.argsort(D)[::-1][:14]), "", "Level furthest apart: " + ", ".join(f"{J[i][0]} {J[i][1]} {J[i][2]}: {MB[i, 0] - MA[i, 0]:+.1f}" for i in np.argsort(-abs(MB[:, 0] - MA[:, 0]))[:14]), "", "Loudest clicks, new: " + ", ".join(f"{J[i][0]} {J[i][1]} {J[i][2]}: {MB[i, 3]:.0f} (today {MA[i, 3]:.0f})" for i in np.argsort(-MB[:, 3])[:12]), "", "Pitch furthest off, new: " + ", ".join(f"{J[i][0]} {J[i][1]} {J[i][2]}: {MB[i, 1]:.0f} (today {MA[i, 1]:.0f})" for i in np.argsort(-np.nan_to_num(abs(MB[:, 1])))[:8])]
        (O / "measure.md").write_text("\n".join(out) + "\n", encoding="utf8"); print("\n".join(out))
    elif sys.argv[1] == "judge":
        import judge; O, M = pathlib.Path(sys.argv[2]), sys.argv[3]; k, m = map(int, sys.argv[4].split("/")); z = np.load(O / "clips.npz"); J = json.loads(str(z["jobs"])); I = [(c, i) for i in range(len(J)) for c in "ab"][k::m]
        R = judge.Judge(M).run([z[f"{c}{i}"] for c, i in I], [J[i][1] for _, i in I], bs=12); (O / f"part_{M}_{k}of{m}.json").write_text(json.dumps([[c, i, r["rank"], r["top"][0]] for (c, i), r in zip(I, R)]))
    else:
        O, M = pathlib.Path(sys.argv[2]), sys.argv[3]; J = json.loads(str(np.load(O / "clips.npz")["jobs"])); Q = {(c, i): dict(rank=r, top=[t]) for p in O.glob(f"part_{M}_*.json") for c, i, r, t in json.loads(p.read_text())}; A, B = ([Q[c, i] for i in range(len(J))] for c in "ab"); out = [f"# Recogniser {M}: named right (right one among its best three)", "", "| voice | clips | today | chip-shaped |", "|---|---|---|---|"]
        T = lambda R, v: (sum(r["rank"] == 1 for r, j in zip(R, J) if v in (j[0], "all")), sum(r["rank"] <= 3 for r, j in zip(R, J) if v in (j[0], "all")))
        for v in [*NOTES, "all"]: a, b = T(A, v), T(B, v); out.append(f"| {v} | {sum(v in (j[0], 'all') for j in J)} | {a[0]} ({a[1]}) | {b[0]} ({b[1]}) |")
        out += ["", "| voice | syllable | today | chip-shaped |", "|---|---|---|---|"]; D = {}
        for j, a, b in zip(J, A, B): D.setdefault((j[0], j[1]), []).append((a, b))
        g = lambda r: "ok" if r["rank"] == 1 else f"{r['top'][0]} {r['rank']}"
        for (v, y), L in D.items(): out.append(f"| {v} | {y} | {', '.join(g(a) for a, _ in L)} | {', '.join(g(b) for _, b in L)} |")
        (O / f"judge_{M}.md").write_text("\n".join(out) + "\n", encoding="utf8"); print("\n".join(out[:9]))
