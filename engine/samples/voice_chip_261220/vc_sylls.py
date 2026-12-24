"""The syllable tables of the voice synth as the chip will have them (stage 1, 2026-12-20): made from vsynth3.py's lists and tuned.json, which stay the owner-approved original.
Times are in 24 kHz samples. One thing the chip cannot copy: the PC synth knows a note's length when it starts, the chip only when the key goes up. So a vowel that moves by itself
(DAY HEY WOW) moves at fixed times, and if the key goes up sooner the rest of the move runs at twice the speed before the note ends.   Our own code (Digivoice, AGPL-3.0-or-later)."""
import sys, pathlib
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent; P = HERE.parents[2]
sys.path[:0] = [str(HERE), str(P / "engine/samples/voice_synth_v3_261219"), str(P / "tools/vox_cf/fullsynth_plan_261220")]
import vsynth3 as Z, bank_sizes_lists as L
BR = 24000.; VOICES = ["CLASSIC", "SCAT", "SCATF", "BASS", "CHOIR", "BIG"]; LISTS = dict(CLASSIC=L.CL, SCAT=L.SCAT, SCATF=L.SCAT, BASS=L.BASS, CHOIR=L.CH, BIG=L.CH)
LEAD = dict(CLASSIC="classic", SCAT="m2", SCATF="f1", BASS="m3"); MEN, WOM = ["m1", "m6", "m4", "m8"], ["f3", "f7", "f5", "f2"]
NAT = dict(m2=[48, 52, 55, 59, 62], f1=[60, 64, 67, 71, 74], m3=[45, 49, 52, 56], classic=[50], m1=[48], m6=[50], m4=[57], m8=[60], f3=[60], f7=[64], f5=[69], f2=[67])
PRESET = {"CLASSIC": dict(human=0., scoop=0., vib=0.), "CHOIR": dict(human=.7, scoop=25., vib=10.), "BIG": dict(human=.7, scoop=25., vib=10.)}   # else human .35, scoop 20, vib 0
HELD = dict(move=.45, wow=.70)                                        # the note lengths the moves were made for, now fixed
LINE = "ieaou"                                                        # VOWL walks along this line
def pid(s, kind, nm): return ("cl" if s == "classic" else s) + kind + nm
def path(y, vs, tm, T):
    """how the mouth moves: [(time s, place in vs)], as vsynth3.reach with a fixed note length"""
    if len(vs) == 1: return [(0., 0.)]
    gl, first, ln = T.get("gl"), 1 if vs[:2] in ("oa", "ia") else 2, HELD["wow"] if tm and tm[0] == "wow" else HELD["move"]
    if gl:
        a, d = gl[1], gl[2]; X, Y = list(np.linspace(a, a + d, first + 1)), list(range(first + 1))
        if tm and tm[0] == "wow": q = ln; e, o, u, z = T.get("wow") or (.35, .75, .98, 3.6); X, Y = X + [max(e * q, a + d + .01), max(o * q, a + d + .06), max(u * q, a + d + .09)], Y + [first, first + 1, z - 2 + first]
        return list(zip(X, Y))
    if tm[0] == "at": return [(0., tm[1])]
    if tm[0] == "wow": q = ln; return list(zip([.05, .09, .14, .40 * q, .62 * q, .95 * q], [0, 1, 2, 1.95, 3, 4]))
    if tm[0] == "rel": a = min(max(.10, tm[1] * ln), .32); b = min(max(.20, tm[2] * ln), a + .16); return [(a, 0), (b, 1)]
    assert isinstance(tm[0], float), (y, tm); return list(zip(tm, range(len(tm))))
class Syl: pass
def syllable(b, s, y):
    """singer s, syllable y -> its row of the table. b = the approved bank (only its names are read)"""
    c, vs, tm, (jn, jl) = Z.SYL[y]; T = Z.tuned(s, y); tm = tuple(T["tm"]) if "tm" in T else tm; c = T.get("c", c) or None; vs = T.get("vs", vs); jn, jl = T.get("join", jn), T.get("jl", jl); own = lambda q: (lambda o: pid(o, "c", q))(s if not isinstance(b[s]["c"][q], str) else b[s]["c"][q])
    r = Syl(); r.name, r.vs = y, vs; r.shot = pid(s, "s", dict(H="H", SH="SH", SK="SK")[c[1:]]) if c and c[0] == "@" else None; r.cons = own(c) if c and c[0] != "@" else None; r.join, r.jl, r.cg = jn * BR, jl * BR, T.get("cg", 1.)
    gl = T.get("gl"); r.ld = (gl[0] if gl and not r.cons and not r.shot else 0.) * BR; r.path = [(t * BR, float(v)) for t, v in path(y, vs, tm, T)]; r.must = r.path[-1][0] if tm and tm[0] in ("rel", "wow") else 0.
    r.fade = (.045 if r.shot else max(.025, .6 * r.ld / BR)) * BR; rd = T.get("w", Z.ROUND.get(y)); rd = (gl[1], gl[2], rd[2]) if gl and rd else rd; r.round = (rd[0] * BR, rd[1] * BR, rd[2]) if rd and rd[2] else None; r.grow = .35 if y == "WOW" else 0.
    r.loud = [(0., 1.)]; q = HELD["wow"]
    if y in Z.LIPW: r.loud = [(a * BR, g) for a, g in ([(gl[1] - .02, gl[3]), (gl[1] + .35 * gl[2], .5 + .5 * gl[3]), (gl[1] + gl[2], 1.)] if gl else [(0, .42), (.05, .55), (.13, 1.)])]
    if y == "WOW":                                                    # two curves in one: the lips' opening times the weight on the open middle
        f = lambda t, C: float(np.interp(t, *zip(*C))); A = r.loud; B = [(a * BR, g) for a, g in [(.10, 1.), (.18, 1.3), (.60 * q, 1.35), (.95 * q, .7)]]; X = sorted({t for t, _ in A + B}); r.loud = [(t, f(t, A) * f(t, B)) for t in X]
    r.end = e = Z.END.get(y); r.ext = r.min = 0.
    if y == "DOOWAH": r.min = .36 * BR
    if e:
        U = {q: T[q] for q in ("gap", "puff", "min", "ext") if ("art" in T or "clean" in T) and q in T}; r.shut = own(T.get("shut", Z.SHUT[e].get(vs[-1], "BA"))); r.cl = T.get("cl", .075) * BR; r.min = U.get("min", Z.CLOSE[e]) * BR; r.ext = U.get("ext", 0.) * BR; r.off = T.get("off", .010) * BR
        r.hum = own("MEH") if e == "m" else None; r.burst = pid(s, "s", "end" + e.upper()) if e != "m" else None; r.gap = U.get("gap", .045) * BR; r.puff = U.get("puff", 1.)
    return r
def vdc(i, base=2):
    f, r = 1., 0.; i += 1
    while i: f /= base; r += f * (i % base); i //= base
    return r
def crew(voice, note):
    """the hidden part: who sings on this note, in the order in which they join (any first few of them keep the balance) -> rows (singer, size, cents, late samples, gain, octave, two switch points)"""
    if voice in LEAD: return [(LEAD[voice], 1., 0., 0., 1., 0, .5, .5)]
    big = voice == "BIG"; n = 20 if big else 8; low = [2, 7, 12, 17] if big else []; men = 1. if note < 54 else .75 if note < 60 else .5 if note < 67 else .25; R = []; m = w = k = l = 0; rng = np.random.default_rng(16 + big)
    for i in range(n):
        off = (vdc(i) * 2 - 1) * 26; late = vdc(i, 3) * .04 * BR; g = float(rng.uniform(.8, 1.1)); sw = (vdc(i, 5), vdc(i, 7))
        if i in low: R.append((["m6", "m1", "m4", "m1"][l], 1.07, float(rng.normal() * 8), .02 * BR, 1.61, 1, *sw)); l += 1; continue
        if m < round(men * (k + 1) + 1e-6): s = MEN[m % 4]; m += 1
        else: s = WOM[w % 4]; w += 1
        R.append((s, [.97, 1.03, 1., 1.05, .95, 1.02, .98, 1.04][k % 8] * (1. if k < 8 else [1.05, .96, 1.06, .95][k % 4]), off, late, g * (1.06 / .95 if big else 1.), 0, *sw)); k += 1
    return R
if __name__ == "__main__":
    import pickle; b = pickle.load(open(P / "data/voice_packs/voice_synth3_bank_261220-004911.pkl", "rb"))
    for v in VOICES:
        s = LEAD.get(v, "m1"); print(v, len(LISTS[v]))
        for y in LISTS[v]: r = syllable(b, s, y); print("  ", y, r.cons or r.shot, r.vs, [(round(t / BR, 3), p) for t, p in r.path], "must", round(r.must / BR, 2), r.end, r.cg)
    for n in (48, 57, 62, 70): print(n, " ".join(("low:" if q[5] else "") + q[0] for q in crew("BIG", n)), "|", " ".join(q[0] for q in crew("CHOIR", n)))
