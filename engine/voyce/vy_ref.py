"""Voyce stage 3 (2026-12-22): the approved PC synth (vc_ref.py, stage 1), with the few rules a chip needs written into it. This is what the chip must give, bit for bit.

Changed against vc_ref, and why (nothing else; check_same.py says what that does to the sound):
1. The sounds played once (H SH SK, the P and T that close a word) sit in SHOTS places a voice; when all are taken a new one is left out. They stop when the track changes to another machine
   (vc_ref: any number, and they went on). They are added in the order of their places.
2. A sound cut short at its start (the 60 ms rule) begins inside its recording at the note's own first frame, with 8 ms of fade. vc_ref looked for the first frame the voice was heard in, which with
   RATE turned down could also cut and fade a sound that needed neither.
3. SCOP, SYL and the other knobs are whole numbers 0..127; a frame word above that (it cannot come from a knob) counts as 127 in the tables only.
4. SING (the owner, 2026-12-22): how many of a choir sing a note, 1 at 0 to all of them at 127, where it rests. Read when the note starts. The consonant's lead stays the whole choir's, so the
   vowel lands at the same moment however many sing. At 127 nothing changes; it does nothing to the voices of one singer.
5. The key's velocity stands in the frame times 256, as the instrument sends it (docs/findings.md Q3; seen again in vy_cf_emu.py's frames). vc_ref wrote and read it as it is, which agreed with itself
   but not with the instrument: a note would have come out at a quarter of its level, or anywhere.
6. PTCH, SIZE and VOWL are read with what lies between two steps (the final check, 2026-12-22): an LFO sends it, and PTCH in whole steps is a staircase of 19 cents. A knob turned by hand is a whole number.
7. A note's own time goes back by half when it has been held for an hour and a half: a 32-bit number stops counting after three hours, and the note would never have ended.
Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import pathlib, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE.parents[1] / "engine/samples/voice_chip_261220")]
import vc_ref as R                                    # noqa: E402
f, BLK, K = R.f, R.BLK, R.K
SHOTS = 4
OLD = f(2 ** 28)
MOST = 90                                             # the plan's step down from 96 singers at once: the chip code is estimated over 70 % with 96 (vy_cycles.py)
_plain = R.make_frame


def make_frame(rows, on=0, off=0):
    b = bytearray(_plain(rows, on, off))
    for v in range(16):
        b[52 + 2 * v], b[53 + 2 * v] = 0, b[52 + 2 * v]
    return bytes(b)


R.make_frame = make_frame                             # R.play takes it from there
R.KNOB["SING"], R.NEUTRAL["SING"] = 29, 127            # AIR's old place
FADE = np.linspace(0, 1, 192, dtype=f)


class Synth(R.Synth):
    def __init__(s, *a, **k):
        super().__init__(*a, **{"limit": MOST, **k})
        s.place = [[None] * SHOTS for _ in range(16)]     # what plays: [samples, gain, begins at, ends at]
        s.all, s.lost, s.age = [], 0, None

    def start(s, q, F):
        super().start(q, lambda at: F(at) >> 8 if 52 <= at < 84 else F(at))
        full = q.want
        q.want = min(full, 1 + int(q.k["SING"] * f(full - 1) * f(1 / 127) + R.HALF))

    def knobs(s, v, F):
        k = super().knobs(v, F)
        for a in ("PTCH", "SIZE", "VOWL"):
            k[a] = f(F(146 * v + 218 + 2 * (R.KNOB[a] - 25))) * f(1 / 256)
        return k

    def clock(s, q):
        if q.t >= OLD and not q.up:
            q.t = q.t - OLD * R.HALF
        super().clock(q)

    def frame(s, fr):
        if s.age and s.now == s.age[0]:                # for the check of rule 7
            for q in s.N:
                if q.on:
                    q.t = f(s.age[1])
        F = R.word(fr)
        now = s.now * BLK
        for v in range(16):
            for k, x in enumerate(s.place[v]):
                if x is not None and (x[3] <= now or F(148 + 2 * v) != 5):
                    x[3] = min(x[3], now)
                    s.place[v][k] = None
        n = len(s.shots)
        super().frame(fr)
        for at, v, p, g in s.shots[n:]:
            k = next((k for k in range(SHOTS) if s.place[v][k] is None), None)
            if k is None:
                s.lost += 1
                continue
            x = p.x[p.guard:len(p.x) - p.guard:2]
            if at < now:
                x = x[now - at:].copy()
                x[:192] *= FADE
                at = now
            s.place[v][k] = q = [x, g, at, at + len(x), v, k]
            s.all.append(q)

    def render(s, N):
        nb = N // BLK
        # vc_ref's render; only the shots differ
        A, D = np.zeros((16, nb), f), np.zeros((16, nb), f)
        for b, v, a, d in s.env:
            A[v, b], D[v, b] = a, d
        Z = s.mixes(N)[:, :N].reshape(16, nb, BLK)
        out = np.empty_like(Z)
        for i in range(BLK):
            out[:, :, i] = Z[:, :, i] * A
            A = A + D
        if s.tone:
            s.tones(out)
        out = out.reshape(16, N)
        for x, g, at, to, v, k in sorted(s.all, key=lambda q: q[5]):
            e = min(N, to)
            out[v, at:e] += x[:max(0, e - at)] * g
        B = np.concatenate([np.zeros((16, 7), f), out], 1)
        c0, c1, c2, c3 = (K[k] for k in ("F0", "F1", "F2", "F3"))
        x = [B[:, i:i + N] for i in range(8)]
        p = x[0] * c3 + x[2] * c1 + x[4] * c0 + x[6] * c2
        q = x[1] * c2 + x[3] * c0 + x[5] * c1 + x[7] * c3
        y = np.empty((16, 2 * N), f)
        y[:, 0::2], y[:, 1::2] = x[3], p + q
        s.voices = y
        return y.astype(float).sum(0)
