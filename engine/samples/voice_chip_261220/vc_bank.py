"""The final sound bank of the voice synth, stage 1 (2026-12-20): cut to what is heard, 4 bits a sample (Classic 8), in four parts for four updates.
    python -B engine\\samples\\voice_chip_261220\\vc_bank.py            # makes data/voice_packs/voice_chip_bank_<time>/ (part1..part4.vsb, manifest.json); prints sizes
Format: FORMAT.md in this folder. Reads voice_synth3_bank_261220-004911.pkl (the sound the owner approved) and never changes it.
Voice data: VocalSet (Wilkins, Seetharaman, Wahl, Pardo, ISMIR 2018, https://zenodo.org/records/1442513, CC BY 4.0). Our own code (Digivoice, AGPL-3.0-or-later).
Put into the recordings here, so the chip need not do it: the Bass's extra clarity (+2.5 dB round 1450 Hz), HEY's breath, SH and SK as one sound each, the closing P and T already cleaned
(only the burst and its breath), and the 8 ms fade at the start of every consonant."""
import sys, pathlib, pickle, json, struct, datetime, zlib
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent; P = HERE.parents[2]; sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(P / "engine/samples/voice_synth_v3_261219"), str(P / "tools/vox_cf/fullsynth_plan_261220")]
import vc_codec as C
SRC = P / "data/voice_packs/voice_synth3_bank_261220-004911.pkl"; BR = 24000; PRE = .138; PEAK = 28000
KIND = dict(v=0, c=1, s=2)                                          # vowel, consonant, one-shot (played once as recorded)
HEAD, PIECE = struct.Struct(">4sHHIIIII"), struct.Struct(">8sBBBBHHHHIIff9H8h2x")     # big-endian, as the ColdFire reads
GROUPS = dict(SCAT="m2", SCATF="f1", BASS="m3", CLASSIC="classic", CHOIR="m1 m6 m4 m8 f3 f7 f5 f2")
def lists():
    import bank_sizes as B
    return B, {"m2": B.SCAT, "f1": B.SCAT, "m3": B.BASS, "classic": B.CL, **{s: B.CH for s in B.CHOIR}}
def presence(x):
    n = len(x); X = np.fft.rfft(x, 2 * n); f = np.fft.rfftfreq(2 * n, 1 / BR); return np.fft.irfft(X * (1 + (10 ** (2.5 / 20) - 1) * np.exp(-(np.log2(np.maximum(f, 1) / 1450) / .55) ** 2)), 2 * n)[:n]
def half(z): import vt; z = np.pad(z, 480); z = z[:len(z) // 2 * 2]; return vt.resample(z, .5)[240:-240]
def oneshots(b, s):
    """H, SH, SK before the vowel and the closing P and T -> name: (24 kHz sound, samples from its start to the vowel's start; a closing one: 0)"""
    import vsynth3 as Z
    S = b[s]; q = S["c"] if "@SH" in S["c"] else b["m2"]["c"]; O = {}
    if "h" in S:
        O["H"] = (Z.breath(S, np.random.default_rng(1))[::2] * .33, .10 - .035)
        def put(L, pre):
            y = np.zeros(int(.2 * 48000))
            for z, end, g in L: z = z * g; n = min(96, len(z) // 4); z[:n] *= np.linspace(0, 1, n); z[-n:] *= np.linspace(1, 0, n); a = int((pre + end) * 48000) - len(z); y[a:a + len(z)] += z
            return half(y[:int((pre + .004) * 48000)])
        c = q["@SH"]["clip"].copy(); d = len(c) / 48000 - .004; O["SH"] = (put([(c, .004, .9)], d), d)
        O["SK"] = (put([(q["@S"]["clip"][-int(.07 * 48000):].copy(), -.062, .9), (q["@K"]["clip"][:int(.042 * 48000)].copy(), .004, 1.1)], .132), .132)
    for e in "pt":
        z = Z.release(S, b, e, True)
        if z is not None: O["end" + e.upper()] = (z[::2] * 3 * Z.PUFF[e], 0.)
    return O
def collect():
    """-> {(owner, kind, name): dict(x float, scale, q, p, ...)}"""
    import vsynth3 as Z
    B, LST = lists(); b = B.b; R = {}; sec = {}
    for s, L in LST.items():
        V, Cn = B.need(s, L)
        for v in V:
            for (w, n), k in b[s]["v"].items():
                if w == v: R[s, "v", f"{v}{n}"] = k
        for (o, c), t in Cn.items():
            if c not in ("PAH", "TEH") and c[0] != "@": sec[o, c] = max(sec.get((o, c), 0), t)
    out = {}
    for (s, _, nm), k in R.items():
        out[s, "v", nm] = dict(x=k["x"].copy(), q=k["q"], p=k["p"], cal=k["cal"], dr=k["dr"], v0=0., lead=0.)
    for (s, c), t in sec.items():
        k = b[s]["c"][c]; first = max(k["c0"] - .010 * BR, k["v0"] - PRE * BR); a = max(0, int(first - .002 * BR)); e = min(len(k["x"]), int(k["v0"] + t * BR)); i = np.arange(a, e); x = k["x"][a:e] * np.clip((i - first) / (.008 * BR), 0, 1)
        ok = (k["q"] >= a) & (k["q"] < e - 2); out[s, "c", c] = dict(x=x, q=k["q"][ok] - a, p=k["p"][ok], cal=k["cal"], dr=None, v0=k["v0"] - a, lead=k["v0"] - first, un=.72 / k["rms"])
    for s in ("m2", "f1", "m3"):
        for nm, (x, d) in oneshots(b, s).items():
            if s == "m3" and nm not in ("endP", "endT"): continue
            out[s, "s", nm] = dict(x=x, q=np.zeros(0), p=np.zeros(0), cal=np.ones(9), dr=None, v0=d * BR, lead=d * BR)
    for (s, kd, nm), k in out.items():
        if s == "m3" and kd != "s": k["x"] = presence(k["x"])
    for (s, kd, nm), k in list(out.items()):                          # the same take under two names is stored once
        if kd == "v":
            for (s2, kd2, n2), k2 in out.items():
                if s2 == s and n2 != nm and k2.get("same") is None and k is not k2 and n2[0] == nm[0] and len(k["x"]) == len(k2["x"]) and np.array_equal(k["x"], k2["x"]): k["same"] = (s, kd, n2); break
    return out
def marks_bytes(k):
    """three bytes a pulse place: the step from the last one in 1/16 sample (bit 15: voiced), then for vowels the singer's own slow drift, for consonants half the period"""
    q = np.round(np.asarray(k["q"]) * 16).astype(np.int64); d = np.diff(np.append(0, q)); assert (d >= 0).all() and (d < 32768).all(), d; f = (np.asarray(k["p"]) > 0).astype(np.int64) << 15
    z = np.clip(np.round((np.asarray(k["dr"]) - 1) * 2048), -127, 127).astype(np.int64) & 255 if k["dr"] is not None else np.clip(np.round(np.asarray(k["p"]) / 2), 0, 255).astype(np.int64); return b"".join(struct.pack(">HB", int(a | b), int(c)) for a, b, c in zip(d, f, z))
def make():
    K = {i: k for i, k in collect().items() if "same" not in k}; ids = list(K); four = [i for i in ids if i[0] != "classic"]
    for k in K.values(): k["sc"] = PEAK / np.abs(k["x"]).max(); k["i"] = np.round(k["x"] * k["sc"]).astype(np.int64)
    for i, (q, a, i0, y) in zip(four, C.encode4([K[i]["i"] for i in four], .3)): K[i].update(code=C.pack4(q), a=a, i0=i0, g8=0, y=y, bits=4)
    for i in ids:
        if i[0] == "classic": d, g, y = C.encode8(K[i]["i"]); K[i].update(code=d.astype(np.int8).tobytes(), a=np.zeros(8, np.int64), i0=0, g8=g, y=y, bits=8)
    part = {}; size = {i: len(K[i]["code"]) + 3 * len(K[i]["q"]) + PIECE.size for i in ids}; tot = sum(size.values()); fill = [0] * 4
    home = {"m2": 0, "f1": 1, "m3": 2, "classic": 2, "m1": 3, "m6": 3, "m4": 3, "m8": 3, "f3": 3, "f7": 3, "f5": 3, "f2": 3}
    for s, h in home.items():
        for i in ids:
            if i[0] == s:
                p = h if h < 3 or fill[3] + size[i] <= tot / 4 else int(np.argmin(fill[:3])); part[i] = p; fill[p] += size[i]
    O = P / f"data/voice_packs/voice_chip_bank_{datetime.datetime.now():%y%m%d-%H%M%S}"; O.mkdir(); man = dict(source=SRC.name, pieces={}, parts=[])
    for p in range(4):
        L = [i for i in ids if part[i] == p]; head = b""; body = b""; base = HEAD.size + PIECE.size * len(L)
        for i in L:
            k = K[i]; c = k["cal"]; m = marks_bytes(k); pv = np.asarray(k["p"]); pm = float(np.median(pv[pv > 0])) if (pv > 0).any() else 0.; cr = c[4] if i[1] != "s" else 1.; g = 32768 / k["sc"] * cr
            head += PIECE.pack(nid(i), KIND[i[1]], k["bits"], k["i0"], len(m) // 3, len(k["i"]), int(round(k["v0"] * 2)), int(round(k["lead"] * 2)), int(round(k.get("un", 0.) / c[4] * 4096)) if i[1] == "c" else 0, base + len(body), k["g8"], pm, g, *[int(min(65535, round(v / cr * 4096))) for v in c], *[int(v) for v in k["a"]])
            body += m + bytes(len(m) & 1) + k["code"]; body += bytes(-len(body) % 4 if (base + len(body)) % 4 == 0 else -(base + len(body)) % 4); man["pieces"]["/".join(i)] = dict(part=p + 1, bytes=size[i], samples=len(k["i"]), snr=round(float(10 * np.log10(np.mean(k["i"] ** 2.) / max(np.mean((k["i"] - k["y"]) ** 2.), 1e-9))), 1))
        d = head + body; f = O / f"part{p + 1}.vsb"; f.write_bytes(HEAD.pack(b"VSB1", p + 1, len(L), HEAD.size + len(d), zlib.crc32(d), 1, 0, 0) + d); man["parts"].append(dict(file=f.name, bytes=f.stat().st_size, pieces=len(L), crc32=zlib.crc32(d)))
    man["same"] = {"/".join(i): "/".join(k["same"]) for i, k in collect().items() if "same" in k}; (O / "manifest.json").write_text(json.dumps(man, indent=1)); return O, man
def nid(i): return f"{dict(classic='cl').get(i[0], i[0])}{i[1]}{i[2]}".encode().ljust(8, b"\0")
class Piece: pass
def load(folder, guard=700):
    """the decoder side: the four parts -> {id: Piece}. x = the sound at 48 kHz as 32-bit floats (vs_data.expand's exact doubling) with `guard` silent samples at each end;
    m = pulse places in it, V0 = the vowel's start in it; P, p, lead = periods and lead in 24 kHz samples"""
    folder = pathlib.Path(folder); sys.path.insert(0, str(P / "tools/vox_cf")); from vs_data import expand
    f = np.float32; R = {}; J = []
    for p in sorted(folder.glob("part*.vsb")):
        d = p.read_bytes(); mg, pn, n, ln, crc, ver, _, _ = HEAD.unpack_from(d); assert mg == b"VSB1" and ln == len(d) and zlib.crc32(d[HEAD.size:]) == crc, p
        for j in range(n):
            h = PIECE.unpack_from(d, HEAD.size + PIECE.size * j); k = Piece(); k.id = h[0].rstrip(b"\0").decode(); k.kind, bits, i0, nm, ns, v0, lead, un, at, g8, per, g = h[1:13]; cal, a = h[13:22], h[22:30]; t, v, z = 0, [], []
            for i in range(nm): w, c = struct.unpack_from(">HB", d, at + 3 * i); t += w & 32767; v.append((t, w >> 15)); z.append(c)
            q = at + 3 * nm + (3 * nm & 1); k.m = np.array([guard + x / 8 for x, _ in v], f); k.v = np.array([x for _, x in v], bool); k.V0, k.lead, k.P = f(guard + v0), f(lead / 2), f(per)
            k.Pi = f(1) / k.P if per else f(0); k.p = np.array([2 * c for c in z], f) if k.kind == 1 else np.full(nm, k.P, f); k.dr = np.array([(c - 256 if c > 127 else c) / 2048 for c in z], f) if k.kind == 0 else np.zeros(nm, f)
            k.g, k.cal, k.un, k.ns = f(g), np.array([c / 4096 for c in cal], f), f(un / 4096), ns; R[k.id] = k
            if bits == 4: J.append((k, C.unpack4(d[q:q + (ns + 1) // 2], ns), a, i0))
            else: k.y = C.decode8(np.frombuffer(d[q:q + ns], np.int8), g8)
    for (k, *_), y in zip(J, C.decode4_many(*zip(*[j[1:] for j in J]))): k.y = y
    for k in R.values(): k.x = np.concatenate([np.zeros(guard, f), expand(k.y), np.zeros(guard, f)]); k.guard = guard
    for s in (a for a in ("manifest.json",) if (folder / a).exists()):
        for a, b in json.loads((folder / s).read_text())["same"].items(): R[nid(tuple(a.split("/"))).rstrip(b"\0").decode()] = R[nid(tuple(b.split("/"))).rstrip(b"\0").decode()]
    return R
if __name__ == "__main__":
    O, m = make(); print(O); print([(p["file"], round(p["bytes"] / 1024, 1), p["pieces"]) for p in m["parts"]], "KB in all", round(sum(p["bytes"] for p in m["parts"]) / 1024, 1))
    for g, S in GROUPS.items(): print(g, round(sum(q["bytes"] for i, q in m["pieces"].items() if i.split("/")[0] in S.split()) / 1024, 1), "KB", {q["part"] for i, q in m["pieces"].items() if i.split("/")[0] in S.split()})
    q = [v["snr"] for i, v in m["pieces"].items() if i.split("/")[1] != "s"]; print("storage error below the sound, dB: median %.1f worst %.1f" % (np.median(q), min(q)), "same takes", m["same"])
    R = load(O); print(len(R), "pieces read back;", round(sum(len(k.x) for k in {id(k): k for k in R.values()}.values()) * 4 / 1e6, 1), "MB in the sound chip")
