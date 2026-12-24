"""The voice synth in the steps the chip will take: the PC reference for stage 3 (stage 1 of docs/voice_synth_chip_plan_261220.md, 2026-12-20).

Grown from tools/vox_cf/vs_ref.py, whose held vowels already run on the owner's unit bit for bit: 32-bit floats, 16 samples at 24 kHz a block (one frame), the same pieces of sound ("grains")
with the same arithmetic, the same doubling filter. check_held.py proves that a held note still gives exactly vs_ref's bits. New: syllables (a consonant handed over to its vowel, closings, vowel
movement), vibrato, scoop, drift, tone, loudness shape, the bigger mouth of low Bass notes, one shared pool of singers, and the choirs' rule "one piece of sound per pulse".
The sound it follows is vsynth3.py + tuned.json (owner-approved, unchanged). What differs on purpose: README.md in this folder.

How it is computed here: each frame decides, on the chip's terms, which grains are born. Their samples are then worked out for many grains at once and added in the chip's order (pool place, layer,
grain place), so the sums round as on the chip. Nothing in a grain depends on anything after its birth, so this gives the same bits as going frame by frame.

A frame is the ColdFire's 2,688 bytes, as vs_ref reads them: on and off bits, note words, machine types, velocities (byte 52 + 2v), 40 slots a voice. Knobs: KNOB below (places: plan, section 5; page 3 docs/voyce_knobs_261220.md). AIR was removed by the owner (2026-12-20): its place, 29, is free.
Our own code (Digivoice, AGPL-3.0-or-later). Method: Moulines & Charpentier 1990 (PSOLA). Breath through an all-pole mouth: textbook linear prediction, lattice form (Itakura & Saito)."""
from __future__ import annotations
import math, pathlib, struct, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
P = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(P / "tools/vox_cf")]
import vs_const as VC                                 # noqa: E402
from vs_ref import K, pow2, word                      # noqa: E402   the chip's own constants and its power of two, unchanged
f = np.float32
BLK, NG, BR = 16, 4, 24000.
ONE, ZERO, HALF, TWO = f(1), f(0), f(.5), f(2)
POOL, SING, STARTS, GROW = 128, 96, 16, 8             # singers there are; singing at once; started a frame; frames between singers joining a note that already sings
KNOB = dict(VOICE=25, SYL=27, SIZE=49, TONE=55, CONS=51, VELO=52, PTCH=48, ATK=30, GLID=31, TAIL=32, SCOP=35, VIB=33, DRFT=45, SPRD=41, VOWL=50,
            RAND=36, RATE=53, VRAT=34, VDLY=57, STRK=46, OPEN=60, GRWL=59, ROBO=38)       # page 3, chosen by the owner 2026-12-20
NEUTRAL = dict(VOICE=1, SYL=0, SIZE=64, TONE=64, CONS=64, VELO=64, PTCH=64, ATK=0, GLID=64, TAIL=64, SCOP=64, VIB=0, DRFT=64, SPRD=64, VOWL=64,
               RAND=0, RATE=64, VRAT=64, VDLY=36, STRK=0, OPEN=0, GRWL=0, ROBO=0)
LN = f(math.log(2) / 1200)
MID = dict(CLASSIC=52, SCAT=55, SCATF=67, BASS=45, CHOIR=60, BIG=60)            # STRK: the note at which a voice keeps its own mouth
SCOPE = f(700)                                        # SCOP at the top: cents below the note
LOUD = f(.178)
SLEW = LOUD * f(1 / 8)                                # the loudness never moves faster than this a frame while something sounds
RATS = f(math.log2(10) ** -1 * 10)                    # the level table has ten steps to a factor of ten in pitch (vsynth.RAT)
TONE_A = np.array([1 - math.exp(-2 * math.pi * min(250 * 2 ** (i / 32 * 5.4), 11000) / BR) for i in range(34)], f)
HUM = [(ZERO, ONE), (f(3600), f(.607)), (f(7200), f(.368)), (f(14400), f(.135)), (f(28800), f(.018)), (f(72000), ZERO)]      # how an M hums out
ms = lambda t: f(t * .001 * BR)                       # noqa: E731


def clip(x, a, b):
    return a if x < a else b if x > b else x


def up(x):
    return clip(x, ZERO, ONE)


def ease(x):
    """0..1 -> a soft step"""
    return x * x * (f(3) - TWO * x)


def quarter(x):
    """in place of a square root: within half a decibel over a join"""
    return x * (TWO - x)


def sine(p):
    """a sine made from a parabola; p in turns"""
    p = p - f(math.floor(p))
    p = p - HALF
    y = p * (HALF - abs(p)) * f(-16)
    return y * (f(.775) + f(.225) * abs(y))


_lg = np.log2(1 + (np.arange(258) / 256)).astype(f)


def lg2(x):
    """log2 from the number's own exponent and a 256-step table with a straight line"""
    b = struct.unpack("<I", struct.pack("<f", x))[0]
    m = (b & 0x7FFFFF) / 32768
    i = int(m)
    return f((b >> 23) - 127) + (_lg[i] + (_lg[i + 1] - _lg[i]) * f(m - i))


def line(T, t):
    """a drawn line [(time, value)] read at t"""
    if t <= T[0][0]:
        return T[0][1]
    for (a, x), (b, y) in zip(T, T[1:]):
        if t < b:
            return x + (y - x) * ((t - a) * (ONE / (b - a)))
    return T[-1][1]


class Rand:
    """a whole-number random generator: 32-bit multiply and add"""
    def __init__(s, seed):
        s.x = seed & 0xFFFFFFFF

    def __call__(s):
        s.x = (s.x * 1664525 + 1013904223) & 0xFFFFFFFF
        return f(s.x >> 9) * f(2 ** -23)


class Tables:
    """what lies in the sound chip's memory: the decoded bank, the syllable rows, the crews"""
    def __init__(s, folder, bank=None):
        import pickle
        import vc_bank as B, vc_sylls as Y
        s.Y, s.p, s.rows, s.crew = Y, bank or B.load(folder), {}, {}
        b = pickle.load(open(B.SRC, "rb"))            # only to see who lends a consonant to whom; no sound is taken from it
        F = lambda q: [(f(a), f(x)) for a, x in q]    # noqa: E731
        for v in Y.VOICES:
            for who in ([Y.LEAD[v]] if v in Y.LEAD else Y.MEN + Y.WOM):
                for y in Y.LISTS[v]:
                    r = s.rows[v, y, who] = Y.syllable(b, who, y)
                    r.path, r.loud = F(r.path), F(r.loud)
                    for k in ("join", "jl", "cg", "ld", "must", "fade", "grow", "ext", "min") + (("cl", "off", "gap", "puff") if r.end else ()):
                        setattr(r, k, f(getattr(r, k)))
                    r.round = r.round and tuple(map(f, r.round))
            for n in range(128):
                if n in (0, 54, 60, 67):
                    s.crew[v, n] = [(q[0], f(q[1]), f(1 / q[1]), f(q[2]), f(q[3]), f(q[4]), q[5], f(q[6]), f(q[7])) for q in Y.crew(v, n)]
                else:
                    s.crew[v, n] = s.crew[v, n - 1]
        x, s.at, o = [], {}, 0
        for k in s.p.values():
            if id(k) not in s.at:
                s.at[id(k)] = o
                x.append(k.x)
                o += len(k.x)
                if len(k.m):                          # the pulses whose whole grain lies inside the recording: the walk stays among them
                    ok = np.nonzero((k.m > k.guard + 2.1 * k.P) & (k.m < len(k.x) - k.guard - 2.1 * k.P - 4))[0] if k.kind == 0 else np.arange(len(k.m))
                    k.lo, k.top = f(ok[0]), f(ok[-1])
        s.x = np.concatenate(x)

    def pre(s, who):
        return "cl" if who == "classic" else who

    def vowel(s, who, v, note):
        return s.p[s.pre(who) + "v" + v + str(min(s.Y.NAT[who], key=lambda q: abs(q - note)))]

    def has(s, who, v):
        return s.pre(who) + "v" + v + str(s.Y.NAT[who][0]) in s.p

class Singer:
    """a place in the pool: up to three layers of four grains for the PC's A/B; on the chip one layer, and a single voice uses three places"""
    def __init__(s, i):
        s.i, s.v, s.sings, s.extra, s.last, s.end = i, -1, False, [], 0, [[0] * NG for _ in range(3)]

    def busy(s, now):
        return s.sings or s.last > now

    def leave(s):
        for h in [s] + s.extra:
            h.sings = False


class Note:
    def __init__(s, v):
        s.v, s.on, s.env, s.ns, s.S, s.y1, s.fading, s.ng = v, False, None, ZERO, [], False, False, 0


class Synth:
    """sound = Synth(tables).run(frames). rule: the choirs' "one" piece a pulse, or "fade" (the full cross-fade, for the A/B); mouth: the low Bass rule; crews: singers in CHOIR and BIG;
    short: the longest a consonant may sound before its vowel, in ms (owner 2026-12-20: 60; None: as recorded, up to 138); a longer one begins later inside its recording.
    After a run, s.count holds what each frame did: pulses, grain samples, singers singing, singers started, notes, pool places in use"""
    def __init__(s, T, rule="one", mouth=True, crews=(8, 20), seed=1, limit=SING, short=60):
        s.T, s.rule, s.mouth, s.crews, s.limit = T, rule, mouth, dict(CHOIR=crews[0], BIG=crews[1]), limit
        s.short = f(math.ceil(short * 1.5) * 16) if short else f(1e6)
        s.pool, s.N, s.r, s.now, s.skipped, s.legacy = [Singer(i) for i in range(POOL)], [Note(v) for v in range(16)], Rand(seed * 7919 + 12345), 0, 0, None
        s.G, s.env, s.shots, s.tone, s.count = [], [], [], [], []

    # ---- a note begins -------------------------------------------------------------------------------------------------------------------------------------------------
    def knobs(s, v, F):
        return {a: f(F(146 * v + 218 + 2 * (b - 25)) >> 8) for a, b in KNOB.items()}

    def velo(s, q):
        return pow2(q.k["VELO"] * f(1 / 64) * (q.vel - 100) * f(1 / 50))        # at 64: 12 dB between velocity 0 and 100

    def start(s, q, F):
        Y, T = s.T.Y, s.T
        k = q.k = s.knobs(q.v, F)
        q.voice = Y.VOICES[min(int(k["VOICE"]), 5)]
        L = Y.LISTS[q.voice]
        i = min(int(k["SYL"]), len(L) - 1)
        if k["RAND"] > 0:                             # one of so many names from SYL on; the whole list at the top
            i = (i + int(s.r() * (f(int(k["RAND"] * f(len(L) - 1) * f(1 / 127) + HALF)) + ONE))) % len(L)
        q.y = L[i]
        q.rate, q.ri = (ONE, ONE) if k["RATE"] == 64 else (pow2((k["RATE"] - 64) * f(1 / 63)), pow2((64 - k["RATE"]) * f(1 / 63)))      # consonants half to twice as fast
        q.n0 = f(F(2 + 2 * q.v)) * f(1 / 256) + (k["PTCH"] - 64) * f(12 / 64)
        for g in q.S:                                 # the note that was here rings out under the new one
            g.leave()
        if not q.on:
            q.env = None
        q.crew = T.crew[q.voice, int(clip(q.n0 + HALF, ZERO, f(127)))]
        q.want = s.crews.get(q.voice, 1)
        q.alone = q.voice in Y.LEAD
        q.row = T.rows[q.voice, q.y, q.crew[0][0]]
        q.pre = Y.PRESET.get(q.voice, dict(human=.35, scoop=20., vib=0.))
        rows = [T.rows[q.voice, q.y, c[0]] for c in q.crew[:q.want]]
        lead = max([T.p[r.cons].lead * q.ri for r in rows if r.cons] + [T.p[r.shot].lead for r in rows if r.shot] + [r.ld for r in rows])
        q.lead = min(f(math.ceil(lead / 16) * 16), s.short if q.ri == 1 else f(math.ceil(s.short * q.ri / 16) * 16))     # how long the consonant sounds before the vowel (RATE stretches the limit too): the vowel lands this much after the key
        q.t = q.u = -q.lead
        q.on, q.up, q.ln, q.BT, q.sc, q.m, q.S, q.ng, q.born, q.next, q.burst, q.fading = True, False, None, None, ONE, 0, [], 0, s.now, 0, False, False
        q.vel = f(F(52 + 2 * q.v))
        q.cgk = pow2((k["CONS"] - 64) * f(1 / 24))
        if q.row.shot:
            p = T.p[q.row.shot]
            s.shots.append((s.now * BLK + int(q.lead - p.lead), q.v, p, p.g * q.row.cg * q.cgk * LOUD * s.velo(q)))        # cut short: begins inside (render)

    # ---- the shared pool: who may sing (plan, section 3) ----------------------------------------------------------------------------------------------------------------
    def share(s):
        A = [q for q in s.N if q.on]
        H, R = [q for q in A if not q.fading], [q for q in A if q.fading]
        for q in H:
            q.n = min(q.want, max(1, (s.limit - len(R)) // len(H)))
        left = s.limit - sum(q.n for q in H)
        for q in R:
            q.n = max(1, min(q.ng, left // len(R)))   # notes fading out give up singers first, and take no new ones
        for q in A:
            for g in q.S[q.n:]:
                g.leave()                             # they finish the sound they are in
            q.S = q.S[:q.n]
            q.ng = len(q.S)
        go, now = STARTS, s.now * BLK
        for q in sorted(H, key=lambda q: (not q.alone, q.born)):                # single singers first, then the oldest note
            while q.ng < q.n and go:
                first = s.now - q.born < 24           # a note's own first singers come as fast as places allow, later ones one at a time
                if not first and s.now < q.next:
                    break
                free = [g for g in s.pool if not g.busy(now)][:3 if q.alone else 1]
                if len(free) < (3 if q.alone else 1):
                    return
                s.join(q, free)
                go -= 1
                q.next = s.now + GROW

    def join(s, q, free):
        c = q.crew[q.ng]
        g = free[0]
        g.extra = free[1:]
        for h in free:
            h.v, h.sings, h.end = q.v, True, [[0] * NG for _ in range(3)]
        sprd = q.k["SPRD"] * f(1 / 64)
        g.c, g.row, g.late = c, s.T.rows[q.voice, q.y, c[0]], c[4] * sprd
        r = g.row
        g.ld, g.join, g.jl = (s.T.p[r.cons].lead * q.ri, r.join * q.ri, r.jl * q.ri) if r.cons else (r.ld, r.join, r.jl)
        g.W = [s.T.vowel(c[0], v, q.n0 - (12 if c[6] else 0)) for v in r.vs]
        g.C = s.T.p[r.cons] if r.cons else None
        g.E = s.T.p[r.shut] if r.end else None
        g.M = s.T.p[r.hum] if r.end and r.hum else None
        g.J = [w.lo + (w.top - w.lo) * (f(.25) + HALF * s.r()) for w in g.W]
        g.D = [ONE] * len(g.W)
        z = LN * c[3] * sprd
        g.det, g.deti = ONE - z + HALF * z * z, ONE + z + HALF * z * z
        if c[6]:                                      # the low men of BIG: an octave down
            g.det, g.deti = g.det * TWO, g.deti * HALF
        g.q = (s.r(), s.r(), (f(.3) + f(.3) * s.r()) * f(1 / BR), (f(4.8) + f(.8) * s.r()) * f(1 / BR))      # drift and vibrato: where they begin, how fast
        g.slot = g.jc = 0
        g.t0 = max(-g.ld, q.t - g.late)       # this singer's own clock when it begins
        g.t = g.t0 + g.late - q.t
        g.cut = g.C is not None and g.t0 > -g.ld  # begins inside its consonant: 8 ms of fade
        g.fresh = g.C is None or g.t0 > g.join
        g.ramp = r.fade if g.t0 <= g.join else ms(30)
        q.S.append(g)
        q.ng = len(q.S)
        s.born += 1

    # ---- one frame -------------------------------------------------------------------------------------------------------------------------------------------------------
    def frame(s, fr):
        F = word(fr)
        on, off = F(34), F(36)
        s.born = s.pulses = s.gs = 0
        for q in s.N:
            v = q.v
            if F(148 + 2 * v) != 5:
                for g in q.S:
                    g.leave()
                q.on, q.S = False, []
                continue
            if off >> v & 1 and q.on:
                q.up = True
            if on >> v & 1:
                s.start(q, F)
            if q.on:
                q.k = s.knobs(v, F)
                s.clock(q)
                q.fading = q.BT is not None and q.t >= q.BT and q.row.end != "m"
        s.share()
        for q in s.N:
            if q.on:
                s.sing(q, F)
        s.now += 1
        now = s.now * BLK
        s.count.append((s.pulses, s.gs, sum(len(q.S) for q in s.N if q.on), s.born, sum(q.on for q in s.N), sum(g.busy(now) for g in s.pool)))

    def clock(s, q):
        """when the note ends. The whole note runs late by the consonant's lead, its end too, so it keeps the length it was played with"""
        r, t = q.row, q.t
        if q.up and q.ln is None:
            q.ln = t + q.lead
        if q.BT is None:
            if r.end == "m":                          # the vowel of DOOM and BOM is at most half a second, then the M hums as long as the key is down
                if q.ln is not None or t >= ms(500) - r.cl:
                    q.BT = max(min(max(q.ln, r.min), ms(500)) if q.ln is not None else ms(500), t + r.cl)
            elif q.ln is not None:
                q.BT = max(max(q.ln + r.ext, r.min), t + (r.cl if r.end else ZERO))
        if q.BT is not None and r.must > 0 and q.u < r.must:
            q.BT = max(q.BT, t + (r.must - q.u) * HALF)

    def sing(s, q, F):
        k, r, t = q.k, q.row, q.t
        note = clip(f(F(2 + 2 * q.v)) + (k["PTCH"] - 64) * f(48), f(VC.LO), f(VC.HI))
        x = note * K["N12"]
        x = x + K["N69"]
        x = K["LT"] - x
        T, Ti = pow2(x), pow2(x * K["MONE"])
        z = k["SIZE"] * f(256) * K["SZ"] - K["SZ0"]
        sz, szi = pow2(z), pow2(z * K["MONE"])
        if s.mouth and q.voice == "BASS" and note < 40 * 256:                   # low Bass notes: the mouth grows, 15 % at note 33
            m = ONE + f(.15) * up((f(40) - note * f(1 / 256)) * f(1 / 7))
            sz, szi = sz * m, szi * (ONE / m)
        if k["STRK"] > 0:                             # the mouth follows the note: 12 % an octave at the top
            m = clip((note * f(1 / 256) - MID[q.voice]) * f(.175 / 12), f(-.4), f(.4)) * k["STRK"] * f(1 / 127)
            sz, szi = sz * pow2(-m), szi * pow2(m)
        a = f(1 / math.sqrt(max(q.ng, 1)))
        if q.ng:
            q.ns = a if q.m == 0 else (a - q.ns) * K["NSM"] + q.ns
            q.m = q.ng
        s.VG = q.ns * pow2(x * K["HALF"])            # only for check_held.py: the load test's level rule
        q.gain = ONE if s.legacy else q.ns
        for g in q.S:
            if not g.t >= BLK:
                s.pulse(q, g, T, Ti, sz, szi)
            g.t = g.t - K["BLK"]
        # loudness: the syllable's own line, the easing off, then closing or release
        e1 = t + BLK
        G = s.velo(q) * LOUD * line(r.loud, q.u) * (ONE - f(.25) * up((e1 - ms(100)) * f(2 / BR)))
        done = False
        if k["ATK"] > 0:
            G = G * up((e1 + q.lead) / (ms(4) * pow2(k["ATK"] * f(1 / 16))))
        if q.BT is not None:
            d = e1 - q.BT
            if r.end == "m":
                if d > 0:
                    G = G * line(HUM, d)
                if q.ln is not None:
                    w = up((max(q.ln, q.BT) + ms(400) - e1) / ms(120))
                    G, done = G * w, not w > 0
                done = done or d >= HUM[-1][0]
            elif r.end:
                w = up((q.BT + ms(4) - e1) / r.off)
                G, done = G * w, not w > 0
            elif d > 0:
                w = up(ONE - d / (ms(70) * pow2((k["TAIL"] - 64) * f(1 / 12))))
                G, done = G * (w * w), not w > 0
            if r.end in ("p", "t") and not q.burst:
                q.burst = True
                p = s.T.p[r.burst]
                s.shots.append((s.now * BLK + int(q.BT - t + r.gap), q.v, p, p.g * r.puff * q.cgk * LOUD * s.velo(q)))
        a = G if q.env is None else q.env
        b = ZERO if done else a + clip(G - a, -SLEW, SLEW)
        s.env.append((s.now, q.v, a, (b - a) * K["SB"]))
        q.env = b
        lips = up((q.BT - t) * f(1 / 480)) if r.end == "p" and q.BT is not None else ONE
        if k["TONE"] != 64 or lips < 1:
            s.tone.append((s.now, q.v, k["TONE"], lips))
        if done:
            for g in q.S:
                g.leave()
            q.on, q.S, q.env = False, [], None
        if t >= 0:
            q.sc = q.sc * f(math.exp(-BLK / ((.028 + .042 * float(up((k["SCOP"] - 64) * f(1 / 63)))) * BR)))
        q.t = t + K["BLK"]
        q.u = q.u + K["BLK"] * (TWO if q.BT is not None and r.must > 0 else ONE) * pow2((64 - k["GLID"]) * f(1 / 32)) if t >= 0 else q.t

    # ---- the pulses of one singer in this block ------------------------------------------------------------------------------------------------------------------------
    def pulse(s, q, g, T, Ti, sz, szi):
        r, c, one = g.row, g.c, s.rule == "one" and not q.alone
        size, sizei, gain = sz * c[1], szi * c[2], q.gain * c[5]
        k, calm = q.k, ONE - q.k["ROBO"] * f(1 / 127)                           # ROBO: no movement of the pitch, and the walk through the recording stands still
        drift = (k["DRFT"] * f(3 / 64) if k["DRFT"] <= 64 else f(3) + (k["DRFT"] - 64) * f(17 / 63)) * calm
        vib = (f(q.pre["vib"]) + k["VIB"] * f(50 / 127)) * calm
        vr, vd = ONE if k["VRAT"] == 64 else pow2((k["VRAT"] - 64) * f(.8 / 64)), k["VDLY"] * f(300)                  # vibrato 3 to 9 a second, after 0 to 1.6 s
        scoop = f(q.pre["scoop"]) * min(k["SCOP"], f(64)) * f(1 / 64) * q.sc * calm
        deep = (k["SCOP"] - 64) * f(1 / 63) * (SCOPE - f(q.pre["scoop"])) * q.sc * calm if k["SCOP"] > 64 else ZERO      # the right half: up to seven semitones
        if deep > 0:
            T, Ti = T * pow2(deep * f(1 / 1200)), Ti * pow2(deep * f(-1 / 1200))
        vowl = (k["VOWL"] - 64) * f(1 / 32)
        if k["OPEN"] > 0:                             # every note opens from OO to its own vowel, in 80 to 600 ms
            w = k["OPEN"] * f(1 / 127)
            vowl = vowl + f(4) * quarter(w) * ease(up(ONE - max(q.t, ZERO) / (ms(80) + ms(520) * w)))
        while not g.t >= BLK:
            t = q.t + g.t - g.late
            u = t if q.t < 0 else q.u + g.t - g.late
            ce = drift * sine(g.q[0] + g.q[2] * t) - scoop
            if vib > 0 and t > vd:
                ce = ce + vib * up((t - vd) * f(2.5 / BR)) * sine(g.q[1] + g.q[3] * vr * t)
            z = LN * ce
            zz = HALF * z * z
            Ts, Tsi = T * g.det * (ONE - z + zz), Ti * g.deti * (ONE + z + zz)
            hop, voiced, L = Ts, True, []             # L: the pieces this pulse lays down = (recording, place in it, half length, strength, size or None for a noise as recorded)
            wa = we = wm = ZERO
            if g.C is not None and t < g.join + g.jl:
                wa = up(ONE - (t - g.join) / g.jl)
                if one:
                    wa = ONE if wa > c[7] else ZERO   # a choir singer switches over at a moment of its own
            if wa > 0:
                C = g.C
                st = C.V0 + TWO * t * q.rate                   # the consonant runs at its own speed, whatever the note
                while g.jc + 1 < len(C.m) and abs(C.m[g.jc + 1] - st) <= abs(C.m[g.jc] - st):
                    g.jc += 1
                j, voiced = g.jc, bool(C.v[g.jc])
                w = quarter(wa) * (ONE + (r.cg * q.cgk - ONE) * (ONE - up((t - ms(5)) * f(50 / BR))))
                if g.cut:
                    w = w * up((t - g.t0) * f(125 / BR))
                if voiced:
                    L.append((C, C.m[j], C.p[j], w * s.level(C, C.p[j], Ts) * gain, ONE))
                else:
                    hop = ms(6)
                    L.append((C, st, hop, w * C.un * C.g * HALF * q.ns * c[5], None))
            if g.E is not None and q.BT is not None:
                we = up((t - q.BT + r.cl) * f(1 / 720))
                if we > 0:
                    if t >= q.BT - ms(4) and g.M is None:
                        g.t = f(1e9)                  # the mouth is shut
                        break
                    if g.M is not None:
                        wm = up((t - q.BT + ms(12)) * f(50 / BR))
                    E = g.E
                    j = s.near(E, E.V0 + TWO * max(q.BT - t, ms(3)))            # the start of a B or D read backwards
                    if E.v[j] and wm < 1:
                        L.append((E, E.m[j], E.p[j], quarter(we) * quarter(ONE - wm) * s.level(E, E.p[j], Ts) * gain, ONE))
                    if wm > 0:                        # the hum of a real M, walked there and back
                        M = g.M
                        lo = M.V0 - TWO * M.lead + ms(44)
                        w = max(M.V0 - ms(24), lo + ms(40)) - lo
                        y = TWO * max(t - q.BT, ZERO)
                        y = y - f(math.floor(y / (w + w))) * (w + w)
                        j = s.near(M, lo + (w - y if y < w else y - w))
                        if M.v[j]:
                            L.append((M, M.m[j], M.p[j], quarter(wm) * s.level(M, M.p[j], Ts) * gain, ONE))
            if wa < 1 and we < 1 and voiced:
                m = line(r.path, u)
                A = min(int(m), len(g.W) - 1)
                fm = m - f(A)
                hop = Ts * (ONE + g.W[A].dr[int(g.J[A] + HALF)] * f(q.pre["human"]) * calm)
                w = quarter(ONE - wa) * quarter(ONE - we)
                if g.fresh:
                    w = w * ease(up((t - g.t0) / g.ramp))
                if fm > 0 and A + 1 < len(g.W):
                    V = [(A + 1 if fm > c[8] else A, ONE)] if one else [(A, ONE - fm), (A + 1, fm)]
                else:
                    V = [(A, ONE)]
                for i, wv in V:
                    W, big = g.W[i], ONE
                    if r.round and r.vs[i] != "u":    # a W: the mouth itself slides open
                        big = big + r.round[2] * ease(ONE - up((u - r.round[0]) / r.round[1]))
                    if r.grow > 0 and r.vs[i] == "a" and m > i:
                        big = big * (ONE + r.grow * min(m - f(i), ONE))
                    for X, wx in (s.shift(g, q, r.vs[i], vowl, one) if vowl != 0 and i == len(g.W) - 1 else [(W, ONE)]):
                        j = int(g.J[i] + HALF) if X is W else int(X.lo + (g.J[i] - W.lo) / (W.top - W.lo) * (X.top - X.lo) + HALF)
                        L.append((X, X.m[j], X.P, w * wv * wx * s.level(X, X.P, Ts) * gain, big))
                for i, W in enumerate(g.W):           # an even walk through the recording, there and back
                    J = g.J[i] + hop * W.Pi * g.D[i] * calm
                    if not J <= W.top:
                        J = (W.top + W.top) - J
                        g.D[i] = -ONE
                    if not J >= W.lo:
                        J = (W.lo + W.lo) - J
                        g.D[i] = ONE
                    g.J[i] = J
            if k["GRWL"] > 0 and voiced:              # every other pulse weaker and late, unevenly: an octave below rumbles along
                a = k["GRWL"] * f(1 / 127)
                if g.slot & 1:
                    b = ONE - a * (f(.55) + f(.35) * s.r())
                    L = [(p[0], p[1], p[2], p[3] * b, p[4]) for p in L]
                hop = hop * (ONE + a * f(.07 if g.slot & 1 else -.07))
            s.lay(q, g, L, Ts, Tsi, size, sizei)
            g.t = g.t + hop

    def near(s, C, st):
        return int(np.argmin(np.abs(C.m - st)))

    def level(s, C, per, Ts):
        """how loud a recording comes out when its pitch is moved: nine stored levels, a straight line between them"""
        if s.legacy:
            return C.g * s.VG
        x = clip((lg2(per) - lg2(Ts)) * RATS + f(4), ZERO, f(7.999))
        i = int(x)
        return C.g * HALF * (C.cal[i] + (C.cal[i + 1] - C.cal[i]) * (x - f(i)))

    def shift(s, g, q, v, by, one):
        """VOWL: from the sung vowel along ee eh ah oh oo"""
        L = s.T.Y.LINE
        p = clip(f(L.index(v)) + by, ZERO, f(4))
        a = min(int(p), 3)
        x, n = p - f(a), q.n0 - (12 if g.c[6] else 0)
        A, B = (s.T.vowel(g.c[0], L[i], n) if s.T.has(g.c[0], L[i]) else g.W[-1] for i in (a, a + 1))
        return [(B if x > g.c[8] else A, ONE)] if one else [(w, k) for w, k in ((A, ONE - x), (B, x)) if k > 0]

    def lay(s, q, g, L, Ts, Tsi, size, sizei):
        """a pulse's grains: vs_ref's arithmetic, one grain a piece"""
        i = int(g.t) + 1
        fr = f(i) - g.t
        now = s.now * BLK
        for n, (C, mk, per, G, big) in enumerate(L[:3]):
            if not G > 0:
                continue
            sz, szi = (ONE, ONE) if big is None else (size, sizei) if big == 1 else (size * big, sizei * (ONE / big))
            step = szi + szi                          # the recordings are at 48 kHz
            h = sz * per
            hi = (C.Pi if per == C.P else ONE / per) * szi
            if big is not None and not h <= K["LIM"] * Ts:
                h, hi = K["LIM"] * Ts, Tsi * K["LIMI"]
            hi = hi * K["PI"]
            e = hi * hi
            e = e - (e * e) * K["TW"]
            hs, h2, eg = h * step, h + h, G * e
            left, at = int(h2 - fr), now + i
            o, lay = (g, n) if not g.extra else (([g] + g.extra)[n], 0)
            if o.end[lay][g.slot] > now:              # the old grain is still sounding (a jump up in pitch): leave it
                s.skipped += 1
                continue
            o.end[lay][g.slot] = at + left
            o.last = max(o.last, at + left)
            s.pulses += 1
            s.gs += left
            s.G.append((at, left, q.v, o.i * 16 + lay * 4 + g.slot, s.T.at[id(C)], (mk - hs) + step * fr, step, (eg * HALF * fr) * fr, eg * (fr - HALF), e, eg))
        g.slot = (g.slot + 1) & (NG - 1)

    # ---- the sound -------------------------------------------------------------------------------------------------------------------------------------------------------
    def run(s, frames):
        for fr in frames:
            s.frame(fr)
        return s.render(len(frames) * BLK)

    def mixes(s, N):
        """every grain's samples, added in the chip's order -> (16, N) sums before loudness"""
        M = np.zeros((16, N + 2048), f)
        G, X = sorted(s.G, key=lambda g: g[3]), s.T.x
        for v in range(16):
            Lv = [g for g in G if g[2] == v]
            for a in range(0, len(Lv), 6000):
                at, n, _, _, base, *z = (np.array(c) for c in zip(*Lv[a:a + 6000]))
                pos, step, w, d, e, eg = (c.astype(f) for c in z)
                m = int(n.max())
                Y = np.zeros((m, len(at)), f)
                j = np.floor(pos).astype(np.int64)
                r = pos - j.astype(f)
                for i in range(m):
                    xa, xb = X[np.minimum(base + j, len(X) - 1)], X[np.minimum(base + j + 1, len(X) - 1)]
                    Y[i] = (xa - (xa - xb) * r) * w
                    pos = pos + step
                    ew = e * w
                    d = d + eg
                    d = d - ew
                    j = np.floor(pos).astype(np.int64)
                    r = pos - j.astype(f)
                    w = w + d
                k = np.arange(m)[:, None]
                ok = (k < n).T
                np.add.at(M[v], (at + k).T[ok], Y.T[ok])
        return M

    def render(s, N):
        nb = N // BLK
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
        for at, v, p, g in s.shots:                   # H, SH, SK and the closing P and T: played once as recorded
            x = p.x[p.guard:len(p.x) - p.guard:2]
            on = next((b * BLK for b, w, _, _ in s.env if w == v and b * BLK >= at), at)          # the note's first frame
            if on > at and p.lead > 0 and s.short < p.lead:
                x, at = x[on - at:].copy(), on
                x[:192] *= np.linspace(0, 1, 192, dtype=f)
            e = min(N, at + len(x))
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

    def tones(s, out):
        """TONE: two one-pole low-passes a note; left of the middle darker, right brighter. Also the lips shutting on a P"""
        st = {}
        for b, v, k, lips in s.tone:
            l1, l2 = st.pop(v, (b, ZERO, ZERO))[1:] if st.get(v, (-9,))[0] == b else (ZERO, ZERO)
            dark = ONE if lips < 1 else up((64 - k) * f(1 / 8))
            i = (clip(k * HALF, ZERO, f(32)) if k < 64 else f(32)) * lips
            j = int(i)
            a, br = TONE_A[j] + (TONE_A[j + 1] - TONE_A[j]) * (i - f(j)), max((k - 64) * f(1.3 / 63), ZERO)
            if br > 0 and not dark > 0:
                a = TONE_A[19]                        # about 2.3 kHz
            for n in range(BLK):
                y = out[v, b, n]
                l1 = l1 + a * (y - l1)
                l2 = l2 + a * (l1 - l2)
                out[v, b, n] = y + dark * (l2 - y) if dark > 0 else y + br * (y - l2)
            st[v] = (b + 1, l1, l2)


def make_frame(rows, on=0, off=0):
    """rows: voice -> dict(note=, vel=, machine=5, and any knob of KNOB as 0..127)"""
    b = bytearray(2688)
    put = lambda at, w: struct.pack_into("<H", b, at, w)                        # noqa: E731
    put(34, on)
    put(36, off)
    for v, r in rows.items():
        put(148 + 2 * v, r.get("machine", 5))
        put(2 + 2 * v, int(round(r["note"] * 256)))
        put(52 + 2 * v, int(r.get("vel", 100)))
        for k, d in NEUTRAL.items():
            put(146 * v + 218 + 2 * (KNOB[k] - 25), int(round(r.get(k, d) * 256)))
    return bytes(b)


def play(score, sec, knobs=None):
    """score: [(key down at s, voice name, syllable, note, key held s, more knobs)] -> frames, on up to 16 chip voices as the Digitone hands them out"""
    import vc_sylls as Y
    ev, free, rows, F, cur, i, alive = [], [0.] * 16, {}, [], None, 0, {}
    for at, vo, y, nt, ln, kn in sorted(score, key=lambda q: q[0]):
        v = min(range(16), key=lambda i: (free[i] > at, free[i] if free[i] > at else i))
        free[v] = at + ln + .30
        a = int(round(at * BR / BLK))
        r = dict(knobs or {}, note=nt, VOICE=Y.VOICES.index(vo), SYL=Y.LISTS[vo].index(y), **kn)
        ev += [(a, 1, v, r), (a + max(1, int(round(ln * BR / BLK))), 0, v, r)]
    ev.sort(key=lambda q: q[:3])
    for k in range(int(sec * BR / BLK)):
        on = off = 0
        while i < len(ev) and ev[i][0] == k:
            _, o, v, r = ev[i]
            i += 1
            if o:
                rows[v] = alive[v] = r
                on |= 1 << v
            elif alive.get(v) is r:
                off |= 1 << v
        if on or off:
            F.append(make_frame(rows, on, off))
            cur = None
        else:
            cur = cur or make_frame(rows)
            F.append(cur)
    return F


def wav(path, y):
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes((np.clip(y, -1, 1) * 32767).round().astype("<i2").tobytes())
