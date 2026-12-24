"""The load test singers' arithmetic in Python, step for step in float32: what engine/asm/vs_frame.asm (vs_gen.py) must give, bit for bit.
Version 2 (2026-12-20); version 1 in singtest_v1_261220/. What changed and why: docs/singer_load_review_261220.md. Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import struct
import numpy as np
import vs_data as D
import vs_const as C
f = np.float32
K = {k: f(struct.unpack("<f", struct.pack("<I", int(v, 16)))[0]) for k, v in C.K.items()}
BLK, NG, HI = C.BLK, C.NG, C.HIST
bits = lambda x: struct.unpack("<I", struct.pack("<f", float(x)))[0]            # noqa: E731


def pow2(x):
    y = x + K["S64"]
    i = int(y)
    fr = y - f(i)
    p = K["C5"]
    for c in ("C4", "C3", "C2", "C1", "C0"):
        p = p * fr
        p = p + K[c]
    return f(struct.unpack("<f", struct.pack("<I", (bits(p) + ((i - 64) << 23)) & 0xFFFFFFFF))[0])


class Tables:
    def __init__(s):
        t = D.tables()
        s.w = np.frombuffer(t, "<u4")
        s.f = np.frombuffer(t, "<f4")


class Singer:
    pass


class Voice:
    def __init__(s, T: Tables, v: int):
        s.T, s.v, s.active, s.rel, s.env, s.S = T, v, 0, 0, f(0), None
        s.res, s.ns, s.m, s.hold, s.pn, s.hist, s.cut = f(0), f(0), 0, 0, 0, [f(0)] * HI, 0
        s.grains_run = s.pulses = s.grains = s.skipped = 0
        s.lo = s.hi = None                                # the part of the sound data read (for the bounds check)

    def start(s, w_note, w_syl):
        if not s.active:
            s.hist, s.res = [f(0)] * HI, f(0)
        else:
            s.res = s.hist[-1]                            # the old sound does not stop dead: what it last gave fades away
        n = w_note >> 8
        c = 0 if n < 54 else 16 if n < 60 else 32 if n < 67 else 48
        y = w_syl >> 8
        s.active, s.rel, s.env, s.ns, s.m, s.S = 1, 0, f(0), f(0), 0, []
        for i in range(16):
            q = Singer()
            r = 0 if y == 3 else 16 + y if y in (4, 5) else int(s.T.w[D.W_CLASS + c + i]) + (10 if y == 2 else 0)
            h = D.W_HEAD + 8 * r
            t = D.W_SINGER + 8 * i
            q.x, q.m = (int(s.T.w[h]) - D.BASE) // 4, (int(s.T.w[h + 1]) - D.BASE) // 4
            q.P, q.Pi, q.g, q.ml = s.T.f[h + 2], s.T.f[h + 3], s.T.f[h + 4], K["MLT"] if y == 3 else s.T.f[h + 5]
            q.det, q.deti, q.sz, q.szi, q.t = (s.T.f[t + k] for k in range(5))
            q.J = s.T.f[t + 5] * q.ml
            q.D, q.slot, q.G = f(1), 0, [[f(0), 0, f(0), f(0), 0, f(0), f(0), f(0)] for _ in range(NG)]
            s.S.append(q)

    def frame(s, F) -> np.ndarray:
        """F(byte) -> the frame's 16-bit word"""
        v, out = s.v, np.zeros(32, f)
        slot = lambda k: F(146 * v + 218 + 2 * (k - 25))      # noqa: E731
        if F(148 + 2 * v) != 5:
            s.active = 0
            return out
        if F(36) >> v & 1:
            s.rel = 1
        if F(34) >> v & 1:
            s.start(F(2 + 2 * v), slot(27))
        if not s.active:
            return out
        note = max(min(F(2 + 2 * v), C.HI), C.LO)
        x = f(note) * K["N12"]
        x = x + K["N69"]
        x = K["LT"] - x
        T, Ti, VG = pow2(x), pow2(x * K["MONE"]), pow2(x * K["HALF"])
        z = f(slot(49)) * K["SZ"]
        z = z - K["SZ0"]
        sz, szi = pow2(z), pow2(z * K["MONE"])
        n = min((slot(37) >> 11) + 1, 16)
        a = s.T.f[D.W_NORM + n]
        s.ns = a if s.m == 0 else (a - s.ns) * K["NSM"] + s.ns
        VG = s.ns * VG
        if n != s.pn:
            s.pn, s.hold = n, C.HOLD
        if n >= s.m:
            s.m = n
        else:
            s.hold -= 1
            if s.hold <= 0:
                s.m = n
                s.cut += sum(G[1] > 0 for q in s.S[n:] for G in q.G)            # grains cut short: must stay 0
        mix = np.zeros(1 + BLK, f)                        # [0] = the word before the first sample
        for i in range(s.m):
            s.singer(s.S[i], i < n, T, Ti, VG, sz, szi, mix)
        if not s.rel:
            e = s.env + K["ATT"]
            if not e <= K["ONE"]:
                e = K["ONE"]
        else:
            e = s.env * K["REL"]
            e = e - K["RELS"]
            if not e > 0:
                e = f(0)
                s.active = 0
        a, s.env = s.env, e
        d = (e - a) * K["SB"]
        r = s.res
        if not r * r > K["TINY"]:
            r = f(0)
        B = list(s.hist)
        for i in range(BLK):
            y = mix[1 + i] * a
            y = y + r
            a = a + d
            r = r * K["RES"]
            B.append(y)
        s.res, s.hist = r, B[-HI:]
        c0, c1, c2, c3 = (K[k] for k in ("F0", "F1", "F2", "F3"))
        for i in range(BLK):
            x0, x1, x2, x3, x4, x5, x6, x7 = B[i:i + 8]
            p, q = f(0) + x0 * c3, f(0) + x1 * c2
            p, q = p + x2 * c1, q + x3 * c0
            p, q = p + x4 * c0, q + x5 * c1
            p, q = p + x6 * c2, q + x7 * c3
            out[2 * i], out[2 * i + 1] = x3, p + q
        return out

    def singer(s, q, sings, T, Ti, VG, sz, szi, mix):
        X = s.T.f
        if sings:
            if not q.t >= K["BLK"]:                       # a new pulse in this block: only now are the singer's own numbers needed
                Ts = T * q.det
                o = szi * q.szi                           # reading speed, 1 = as recorded
                step = o + o                              # the recordings are at 48 kHz
                h = (sz * q.sz) * q.P
                hi = q.Pi * o
                lim = K["LIM"] * Ts
                if not h <= lim:
                    h = lim
                    hi = (Ti * q.deti) * K["LIMI"]
                hi = hi * K["PI"]
                e = hi * hi
                e = e - (e * e) * K["TW"]
                adv = Ts * q.Pi
                hs = h * step
                h2 = h + h
                eg = (q.g * VG) * e
                while not q.t >= K["BLK"]:
                    i = int(q.t) + 1
                    fr = f(i) - q.t
                    G = q.G[q.slot]
                    if G[1] <= 0:                         # else the old grain is still sounding (a jump up): leave it
                        st = step * fr
                        pos = (X[q.m + int(q.J + K["HALF"])] - hs) + st
                        eh = eg * K["HALF"]
                        q.G[q.slot] = [pos, int(h2 - fr), (eh * fr) * fr, eg * (fr - K["HALF"]), i, e, step, eg]
                        s.pulses += 1
                    else:
                        s.skipped += 1
                    q.slot = (q.slot + 1) & (NG - 1)
                    J = q.J + adv * q.D
                    if not J <= q.ml:
                        J = (q.ml + q.ml) - J
                        q.D = f(-1)
                    if not J >= 0:
                        J = f(0) - J
                        q.D = f(1)
                    q.J = J
                    q.t = q.t + Ts
            q.t = q.t - K["BLK"]
        for G in q.G:
            if G[1] <= 0:
                continue
            pos, left, w, d, i0, e, step, eg = G
            n = min(BLK - i0, left)
            G[1] = left - n
            G[4] = 0
            if n <= 0:
                continue
            s.grains_run += n
            s.grains += 1
            j = int(pos)
            r = pos - f(j)
            prod = f(0)
            s.lo = min(j, s.lo if s.lo is not None else j)
            s.hi = max(j, s.hi or 0)
            for i in range(i0, i0 + n):
                a, b = X[q.x + j], X[q.x + j + 1]
                s.hi = max(s.hi, j + 1)
                pos = pos + step
                d, ew = d + eg, e * w
                j = int(pos)
                u = (a - b) * r
                r = pos - f(j)
                y = a - u
                d = d - ew
                mix[i], prod = mix[i] + prod, y * w
                w = w + d
            mix[i0 + n] = mix[i0 + n] + prod
            G[0], G[2], G[3] = pos, w, d


def make_frame(rows: dict, on=0, off=0) -> bytes:
    """rows: voice -> dict(note=, SRC=, SIZE=, SYL=, machine=5) -> a 2,688-byte frame with just the words the singers read"""
    b = bytearray(2688)
    put = lambda at, w: struct.pack_into("<H", b, at, w)          # noqa: E731
    put(34, on)
    put(36, off)
    for v, r in rows.items():
        put(148 + 2 * v, r.get("machine", 5))
        put(2 + 2 * v, r["word"] if "word" in r else int(round(r["note"] * 256)))
        for k, d in ((37, r.get("SRC", 0)), (49, r.get("SIZE", 0x4000)), (27, r.get("SYL", 0x100))):
            put(146 * v + 218 + 2 * (k - 25), d)
    return bytes(b)


def word(fr: bytes):
    return lambda at: struct.unpack_from("<H", fr, at)[0]
