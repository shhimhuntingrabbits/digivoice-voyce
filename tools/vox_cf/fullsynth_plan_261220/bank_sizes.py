"""Evidence for docs/voice_synth_chip_plan_261220.md: what the voice bank weighs, whole, cut down, and squeezed. Reads only; our own code (AGPL-3.0-or-later).
    python -B tools\\vox_cf\\fullsynth_plan_261220\\bank_sizes.py"""
import sys, pathlib, pickle, json, lzma
import numpy as np
P = pathlib.Path(__file__).resolve().parents[3]; sys.dont_write_bytecode = True
sys.path[:0] = [str(P / "engine/samples/voice_synth_v3_261219"), str(P / "external/dn2_firmware_explore/src")]
import vsynth3 as Z
b = pickle.load(open(P / "data/voice_packs/voice_synth3_bank_261220-004911.pkl", "rb")); BR = 24000; KB = 1024
SCAT = "BAP DAP BOP BOOP DOOT DOOWAH BA DA DOO BOO BEE DEE DAY DOH DWEE DWAH YAH WAH WEE WOW HEY LA NO MEE AH OOH SHOO SKEE".split(); BASS = "DOOM BOM DOOT BOP DOO DOH BOO BOH OH OOH BA DA MOH".split()
CH = "AH OOH OH EH EE MAH MOO MEE MOH LA LOO LEE NO NOO WAH DOO".split(); CL = "AH OOH OH EH EE YAH WAH WEE WOW MAH MEE MOO LA NO DOO BA".split(); FR = [s for w in Z.WORDS.values() for s, _ in w]
CHOIR = ["m1", "m6", "m4", "m8", "f3", "f7", "f5", "f2"]
def need(s, syls):
    """-> vowels used, consonants used {(owner, name): seconds needed}"""
    V, C = set(), {}
    def use(c, sec):
        o = s
        while isinstance(b[o]["c"].get(c), str): o = b[o]["c"][c]
        if c in b[o]["c"]: C[o, c] = max(C.get((o, c), 0), sec)
    for y in syls:
        c, vs, _, (jn, jl) = Z.SYL[y]; T = Z.tuned(s, y); c = T.get("c", c); vs = T.get("vs", vs); jn = T.get("join", jn); jl = T.get("jl", jl); V |= set(vs)
        if c == "@H": V.add("e")
        elif c == "@SK": use("@S", .07); use("@K", .05)
        elif c and c[0] == "@": use(c, 9)
        elif c: use(c, max(jn + jl, .02) + .012)                      # after the vowel starts: to the end of the hand-over, and half a pulse
        e = Z.END.get(y)
        if e:
            use(T.get("shut", Z.SHUT[e].get(vs[-1], "BA")), .09)
            use(dict(p="PAH", t="TEH", m="MEH")[e], 0 if e != "m" else .02)
    return V, C
def wave(k): return k["clip"][::2] if "clip" in k else k["x"]
def cut(k, sec):
    if "clip" in k or sec > 1: return wave(k)
    a = max(0, int(k["c0"] - .012 * BR)); return k["x"][a:int(k["v0"] + sec * BR)]
def adpcm(x, order=8, bits=4):
    """fixed linear prediction a recording (order 8), residual in 4 bits with a step that follows it (the adaptation of IMA/OKI ADPCM); -> decoded sound"""
    x = np.asarray(x, float); r = np.correlate(x, x, "full")[len(x) - 1:len(x) + order]; r[0] *= 1.0001; a = np.linalg.solve(r[np.abs(np.subtract.outer(np.arange(order), np.arange(order)))], r[1:]); a = np.round(a * 4096) / 4096
    n = 1 << (bits - 1); st = np.abs(x).max() / 60; lo = st / 40; y = np.zeros(len(x) + order); out = []
    for i, v in enumerate(x):
        p = float(a @ y[i + order - 1:i - 1 if i else None:-1]) if i else float(a @ y[order - 1::-1]); e = v - p; q = int(np.clip(np.floor(e / st), -n, n - 1)); y[i + order] = p + (q + .5) * st; out.append(q & 15)
        m = abs(q + .5) / n; st = max(lo, st * (.92 if m < .5 else 1.15 if m < .7 else 1.6))
    return y[order:], np.array(out, np.uint8)
def snr(x, y): return 10 * np.log10(np.mean(x ** 2) / np.mean((x - y) ** 2))
G = {"SCAT": [("m2", SCAT + FR)], "SCAT F": [("f1", SCAT + FR)], "BASS": [("m3", BASS)], "CLASSIC": [("classic", CL)], "CHOIR, BIG": [(s, CH) for s in CHOIR]}
def items(L, notes=None, vsec=.35, syl=None):
    R = {}
    for s, y in L:
        V, C = need(s, syl or y); ns = sorted({n for _, n in b[s]["v"]}); keep = ns if not notes or len(ns) <= notes else [ns[int(round(i))] for i in (np.linspace(0, len(ns) - 1, notes) if notes > 1 else [len(ns) // 2])]
        for v in V:
            for n in keep: k = b[s]["v"][v, n]; x = k["x"]; m = int(vsec * BR); a = max(0, (len(x) - m) // 2); R[s, "v", v, n] = x[a:a + m]
        for (o, c), sec in C.items(): z = cut(b[o]["c"][c], sec); R[o, "c", c] = z if len(z) > len(R.get((o, "c", c), [])) else R[o, "c", c]
    return R
def kb(R): return sum(len(x) for x in R.values()) / KB                # at 1 byte a sample
marks = lambda R: sum(len(x) / BR * 180 * 1 for x in R.values()) / KB   # a pulse place a period in 1 byte (the step from the last), about 180 a second
if __name__ == "__main__":
    print("KB of sound at 8 bits; consonants cut to the part that is heard, unused ones left out\n")
    tot = {}
    for g, L in G.items():
        a = items(L); c = items(L, notes=3, vsec=.35); d = items(L, notes=2, vsec=.25); e = items(L, notes=1, vsec=.18)
        tot.update(a); print(f"{g:11s} all takes {kb(a):5.0f} ({len(a)} pieces) | 3 notes a vowel {kb(c):5.0f} | 2 notes, 0.25 s {kb(d):5.0f} | 1 note, 0.18 s {kb(e):5.0f}   consonants alone {kb({k: x for k, x in a.items() if k[1] == 'c'}):4.0f}")
    print(f"together, shared pieces once: {kb(tot):.0f} KB at 8 bits, {kb(tot) / 2:.0f} at 4 bits; pulse places about {marks(tot):.0f}")
    for nm, kw in (("3 notes", dict(notes=3)), ("2 notes, 0.25 s", dict(notes=2, vsec=.25)), ("1 note, 0.18 s", dict(notes=1, vsec=.18)), ("1 note, 0.12 s", dict(notes=1, vsec=.12))):
        R = {}; [R.update(items(L, **kw)) for L in G.values()]; print(f"  everything with {nm:16s}: {kb(R):5.0f} KB at 8 bits, {kb(R) / 2:4.0f} at 4 bits")
    print("\n4-bit storage, error below the voice (dB), and after the ear's 8-bit: mu-law here is 38-39")
    S = {k: tot[k] for k in list(tot)[::9]}; q = [snr(x, adpcm(x)[0]) for x in S.values() if len(x) > 1000]; print(f"  {len(q)} pieces: median {np.median(q):.1f}, worst {min(q):.1f}")
    raw = b"".join(np.round(np.clip(x / np.abs(x).max(), -1, 1) * 127).astype(np.int8).tobytes() for x in S.values()); nib = b"".join((lambda o: (o[: len(o) // 2 * 2].reshape(-1, 2) @ [1, 16]).astype(np.uint8).tobytes())(adpcm(x)[1]) for x in S.values())
    print(f"  how much further a general packer gets (lzma): 8-bit {len(lzma.compress(raw)) / len(raw):.2f}, 4-bit {len(lzma.compress(nib)) / len(nib):.2f} of the size")
