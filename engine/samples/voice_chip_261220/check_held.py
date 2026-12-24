"""Does the new reference still give exactly the bits of vs_ref.py, the arithmetic that runs on the owner's unit, for held notes?
    python -B engine\\samples\\voice_chip_261220\\check_held.py
The load test's own recordings, singers and level rule are put into vc_ref; everything new is at rest. Compared once vs_ref's 8 ms attack is over (its loudness is then exactly 1; the attack itself is
a new rule here). Includes a size change, a bend and a chord. Our own code (Digivoice, AGPL-3.0-or-later)."""
import sys, pathlib, types
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(H))
import numpy as np, vc_ref as R, vs_ref as V, vs_data as D
f = np.float32; VT = V.Tables()
def tables(note, syl):
    T = types.SimpleNamespace(); v = V.Voice(VT, 0); v.start(note << 8, syl << 8); T.Y = types.SimpleNamespace(VOICES=["CHOIR"], LEAD={}, LISTS=dict(CHOIR=["AH"]), PRESET=dict(CHOIR=dict(human=0., scoop=0., vib=0.))); T.p = {}; T.x = VT.f; T.at = {}; C = []
    for i, q in enumerate(v.S):
        k = types.SimpleNamespace(g=q.g, P=q.P, Pi=q.Pi, lo=f(0), top=q.ml, kind=0, cal=np.ones(9, f)); k.m = VT.f[q.m:q.m + int(q.ml) + 1]; k.dr = np.zeros(len(k.m), f); T.p[i] = k; T.at[id(k)] = q.x; C.append((i, q.sz, q.szi, f(0), f(0), f(1), 0, f(.5), f(.5)))
    r = types.SimpleNamespace(cons=None, shot=None, end=None, vs="a", path=[(f(0), f(0))], loud=[(f(0), f(1))], ld=f(0), must=f(0), join=f(0), jl=f(0), fade=f(1), round=None, grow=f(0)); T.rows = {("CHOIR", "AH", i): r for i in range(16)}; T.crew = {("CHOIR", n): C for n in range(128)}; T.vowel = lambda who, v, n: T.p[who]; T.S = v.S; return T
class Held(R.Synth):
    def join(s, q, free):
        super().join(q, free); g, o = q.S[-1], s.T.S[q.S[-1].c[0]]; g.det, g.deti, g.J, g.t, g.fresh = o.det, o.deti, [o.J], o.t, False
def one(name, syl, n, rows, size=lambda k: 64, bend=lambda k: 0., N=700):
    vs = [V.Voice(VT, v) for v in rows]; new = []
    for a, (v, nt) in enumerate(rows.items()):                        # one note an engine, as the pool's places would change the adding order between notes
        s = Held(tables(nt, syl), crews=(n, n)); s.legacy = True; s.count = []; new.append(s)
    A = []; B = [[] for _ in rows]
    for k in range(N):
        sz, b = size(k), bend(k); fr = V.make_frame({v: dict(note=nt + b, SRC=(n - 1) << 11, SIZE=int(sz * 256), SYL=syl << 8) for v, nt in rows.items()}, on=sum(1 << v for v in rows) if k == 0 else 0); A.append([x.frame(V.word(fr)) for x in vs])
        for s, (v, nt) in zip(new, rows.items()): s.frame(R.make_frame({v: dict(note=nt + b, SIZE=sz, VOICE=0, DRFT=0)}, on=1 << v if k == 0 else 0))
    bad = 0
    for i, (s, v) in enumerate(zip(new, rows)): s.env = [(k, v, f(1), f(0)) for k in range(N)]; s.render(N * 16); a = np.concatenate([x[i] for x in A]); b = s.voices[v]; bad += int((a[32 * 14:].view(np.uint32) != b[32 * 14:].view(np.uint32)).sum())
    tot = (N - 14) * 32 * len(rows); print(f"{name:44s} {tot:,} samples, {bad} differ", flush=True); return bad
if __name__ == "__main__":
    b = one("one singer, AH, note 57", 1, 1, {0: 57}) + one("8 singers, AH, note 50", 1, 8, {3: 50}) + one("16 singers, OOH, note 72", 2, 16, {5: 72}) + one("Bass OH, note 36", 4, 1, {2: 36})
    b += one("8 singers, SIZE turning, bending", 1, 8, {1: 64}, size=lambda k: int(64 + 40 * np.sin(k / 60)), bend=lambda k: round(2 * np.sin(k / 50) * 256) / 256) + one("four notes of 8", 1, 8, {0: 48, 1: 55, 2: 60, 3: 64}, N=300)
    print("PASS" if not b else "FAIL"); sys.exit(bool(b))
