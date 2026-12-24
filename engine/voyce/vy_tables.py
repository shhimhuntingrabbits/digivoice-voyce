"""Voyce stage 3 (2026-12-22): the constant tables the sound chip reads, laid out as words, made from the approved bank and vc_ref's own tables.

    T = tables()  ->  T.words (what sits at BASE), T.sym (names -> addresses), T.x (the decoded sound), T.xbase (its address)

The words ride in the update; the sound comes from the four parts on the +Drive, decoded by the ColdFire in the order of T.order. The values are vc_ref's, bit for bit.
Voice data: VocalSet (CC BY 4.0). Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import math, pathlib, struct, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(PROJECT / "engine/samples/voice_chip_261220"), str(PROJECT / "tools/vox_cf")]
BANK = PROJECT / "data/voice_packs/voice_chip_bank_261220-120445"
BASE = 0x80601000
WHO = ["m2", "f1", "m3", "classic", "m1", "m6", "m4", "m8", "f3", "f7", "f5", "f2"]
f = np.float32
fb = lambda x: struct.unpack("<I", struct.pack("<f", float(x)))[0]              # noqa: E731
# words of each record (vy_eng.py's structs must agree: checked by vy_cc)
PIECE_W, SHAPE_W, ROW_W, CREW_W = 24, 71, 6, 10


class Out:
    pass


def tables(bank=BANK):
    import vc_ref as R
    T = R.Tables(bank)
    Y = T.Y
    W, sym, fix = [], {}, []                              # fix: (word index, "x"/"w", key) patched when addresses are known
    here = lambda: BASE + 4 * len(W)                      # noqa: E731

    def mark(n):
        sym[n] = here()

    F = lambda *a: W.extend(fb(x) for x in a)             # noqa: E731
    mark("ISQ")
    F(0, *[f(1 / math.sqrt(n)) for n in range(1, 33)])
    mark("INV")                                           # whole-number division: trunc(a * INV[b]) = a // b for a <= 96, b <= 16
    inv = [f(0)] + [np.nextafter(f(1 / b), f(2)) for b in range(1, 17)]
    assert all(int(f(a) * inv[b]) == a // b for a in range(97) for b in range(1, 17))
    F(*inv)
    mark("SCDEC")
    F(*[f(math.exp(-16 / ((.028 + .042 * float(R.up((f(s) - 64) * f(1 / 63)))) * R.BR))) for s in range(128)])
    mark("TONEA")
    F(*R.TONE_A)
    mark("LG")
    F(*R._lg)
    mark("FADE")
    F(*np.linspace(0, 1, 192, dtype=f))
    line = lambda L: [z for i, (t, x) in enumerate(L) for z in (t, x, R.ONE / (L[i + 1][0] - t) if i + 1 < len(L) else f(0))]     # noqa: E731
    mark("HUM")
    W.append(len(R.HUM))
    F(*line(R.HUM))
    mark("MID")
    F(*[f(R.MID[v]) for v in Y.VOICES])
    mark("PRE")
    for v in Y.VOICES:
        p = Y.PRESET.get(v, dict(human=.35, scoop=20., vib=0.))
        F(f(p["human"]), f(p["scoop"]), f(p["vib"]))
    # -- the pieces, in the parts' own order
    uniq, order = {}, []
    for nm, k in T.p.items():
        if id(k) not in uniq:
            uniq[id(k)] = len(order)
            order.append(k)
    order.sort(key=lambda k: T.at[id(k)])
    uniq = {id(k): i for i, k in enumerate(order)}
    pw = {}
    mark("PIECES")
    for i, k in enumerate(order):
        pw[id(k)] = here()
        a = len(W)
        fix.append((a, "x", T.at[id(k)]))
        fix.append((a + 1, "m", id(k)))
        W.extend([0, 0, len(k.m)])
        lo, top = (k.lo, k.top) if len(k.m) else (0, 0)
        F(k.V0, k.lead, k.P, k.Pi, lo, top, k.g, k.un, R.lg2(k.P) if k.P > 0 else 0)
        W.append((len(k.x) - 2 * k.guard) // 2)           # samples at 24 kHz (one-shots)
        F(*k.cal)
        W.extend([0] * (PIECE_W - (len(W) - a)))
        assert len(W) - a == PIECE_W
    mk = {}
    for k in order:
        mk[id(k)] = here()
        for j in range(len(k.m)):
            if k.kind == 0:
                F(k.m[j], k.dr[j])
            else:
                p = k.p[j]
                assert not k.v[j] or p > 0
                F(*((k.m[j], p, R.ONE / p, R.lg2(p)) if k.v[j] else (k.m[j], 0, 0, 0)))
    P = lambda nm: pw[id(T.p[nm])] if nm else 0           # noqa: E731
    mark("NATS")                                          # a singer's recorded notes, then his recordings of ee eh ah oh oo at each
    for w in WHO:
        n = Y.NAT[w]
        W.append(len(n))
        F(*n, *[0] * (5 - len(n)))
        for c in Y.LINE:
            pre = T.pre(w) + "v" + c
            W.extend([P(pre + str(q)) if pre + str(q) in T.p else 0 for q in n] + [0] * (5 - len(n)))
    # -- the syllables: shapes stored once, a row a singer
    shapes, rows = {}, []
    mark("SHAPES")
    for v in Y.VOICES:
        for y in Y.LISTS[v]:
            for w in ([Y.LEAD[v]] if v in Y.LEAD else Y.MEN + Y.WOM):
                r = T.rows[v, y, w]
                q = []
                fl = lambda *a: q.extend(fb(x) for x in a)      # noqa: E731,B023
                q.append({None: 0, "m": 1, "p": 2, "t": 3}[r.end])
                q.append(len(r.vs))
                q.extend([Y.LINE.index(c) for c in r.vs] + [0] * (5 - len(r.vs)))
                fl(r.join, r.jl, r.cg, r.ld, r.must, r.fade)
                q.append(1 if r.round else 0)
                fl(*(r.round or (0, 0, 0)), r.grow, r.ext, r.min)
                fl(*((r.cl, r.off, r.gap, r.puff) if r.end else (0, 0, 0, 0)))
                for L, n in ((r.path, 6), (r.loud, 9)):
                    q.append(len(L))
                    fl(*line(L), *[0] * (3 * (n - len(L))))
                assert len(q) == SHAPE_W, len(q)
                q = tuple(q)
                if q not in shapes:
                    shapes[q] = here()
                    W.extend(q)
                rows.append((shapes[q], P(r.cons), P(r.shot), P(r.shut) if r.end else 0, P(r.hum) if r.end else 0, P(r.burst) if r.end else 0))
    mark("ROWS")
    n = 0
    base = []
    for v in Y.VOICES:
        nw = 1 if v in Y.LEAD else 8
        base.append((here() + 4 * ROW_W * n, nw, len(Y.LISTS[v])))
        n += nw * len(Y.LISTS[v])
    for r in rows:
        W.extend(r)
    crew = []
    mark("CREWS")
    for v in Y.VOICES:
        lead = v in Y.LEAD
        for note in (0, 54, 60, 67):
            crew.append(here())
            for c in T.crew[v, note]:
                W.append(WHO.index(c[0]))
                W.append(0 if lead else (Y.MEN + Y.WOM).index(c[0]))
                F(c[1], c[2], c[3], c[4], c[5])
                W.append(int(c[6]))
                F(c[7], c[8])
    mark("VOICES")                                        # a voice: rows, singers' rows a syllable, syllables, four crews, how many sing, one singer?
    want = dict(CHOIR=8, BIG=20)
    for i, v in enumerate(Y.VOICES):
        W.extend([*base[i], *crew[4 * i:4 * i + 4], want.get(v, 1), 1 if v in Y.LEAD else 0, 0])
    W.extend([0] * (-len(W) % 16))
    o = Out()
    o.xbase = here()
    for a, kind, key in fix:
        W[a] = o.xbase + 4 * key if kind == "x" else mk[key]
    o.words, o.sym, o.x, o.T, o.order, o.shapes = np.array(W, "<u4"), sym, T.x, T, order, len(shapes)
    return o


if __name__ == "__main__":
    import zlib
    o = tables()
    print(len(o.words), "words", 4 * len(o.words), "B, zlib", len(zlib.compress(o.words.tobytes(), 9)), "; shapes", o.shapes, "; sound", 4 * len(o.x), "B at", hex(o.xbase), "to", hex(o.xbase + 4 * len(o.x)))
    print({k: hex(v) for k, v in o.sym.items()})
