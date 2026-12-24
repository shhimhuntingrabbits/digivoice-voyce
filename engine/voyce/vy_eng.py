"""Voyce's engine for the Digitone II's sound chip (stage 3, 2026-12-22), in the small language of vy_cc.py: compiled to C for the PC and to SHARC+ code for the chip.

It does what vy_ref.py does (the approved PC synth, vc_ref.py, with a chip's limits), bit for bit; the names are the same where they can be. Once a frame (32 samples at 48 kHz): ctl() reads the
frame the ColdFire sent, starts and ends notes, hands out singers, and lays down the pieces of sound ("grains") that begin in it; then voice(v, out) adds up a voice's grains and writes its sound.
The loops over samples (vy_mix, vy_env, vy_fir) and the division are written by hand in vy_asm.py.
Differences of form only: times are kept as differences from now, so nothing overflows however long the unit is on; the singers' numbers sit in their own store of 96, apart from the 128 places for grains.

Our own code (Digivoice, AGPL-3.0-or-later). Method: Moulines & Charpentier 1990 (PSOLA). Voice data: VocalSet (CC BY 4.0)."""
# ruff: noqa
# flake8: noqa


class Piece:                    # a recording (vy_tables.py)
    x: i
    m: Mark
    n: i
    V0: f
    lead: f
    P: f
    Pi: f
    lo: f
    top: f
    g: f
    un: f
    lg: f
    size: i
    cal: f[9]
    pad: i[2]


class Mark:                     # a pulse place of a recording with its own pitch in every place (consonants)
    m: f
    p: f
    inv: f
    lg: f


class Pt:                       # a point of a drawn line: time, value, one over the time to the next
    t: f
    x: f
    inv: f


class Shape:                    # how a syllable goes
    end: i
    nv: i
    v: i[5]
    join: f
    jl: f
    cg: f
    ld: f
    must: f
    fade: f
    rnd: i
    r0: f
    r1: f
    r2: f
    grow: f
    ext: f
    min: f
    cl: f
    off: f
    gap: f
    puff: f
    np: i
    path: f[18]
    nl: i
    loud: f[27]


class Row:                      # a syllable of one singer
    shape: Shape
    cons: Piece
    shot: Piece
    shut: Piece
    hum: Piece
    burst: Piece


class Crew:                     # a member of the choir
    who: i
    row: i
    sz: f
    szi: f
    cents: f
    late: f
    gain: f
    low: i
    sw: f
    sv: f


class Nat:                      # a singer's own notes, and the vowels recorded at them
    n: i
    note: f[5]
    p: i[25]


class Vox:                      # a voice
    rows: i
    nw: i
    ny: i
    crew: i[4]
    want: i
    alone: i
    pad: i


class Shot:                     # a sound played once
    x: i
    n: i
    wait: i
    g: f
    fade: i


class Place:                    # room for four grains; in its voice's list, lowest place first, while it sings or sounds
    v: i                        # its voice + 1; 0: in no list
    sings: i
    rest: i
    nxt: Place
    g: f[32]


class Singer:
    t: f
    late: f
    slot: i
    jc: i
    je: i
    jm: i
    c: Crew
    r: Shape
    C: Piece
    E: Piece
    M: Piece
    det: f
    deti: f
    q0: f
    q1: f
    q2: f
    q3: f
    t0: f
    join: f
    jl: f
    ramp: f
    cut: i
    fresh: i
    plain: i                    # held: nothing but the last vowel from here on
    pl: i[3]
    W: i[5]
    J: f[5]                     # where the walk is; its sign bit: walking backwards
    xa: i                       # VOWL, a choir singer: the vowel sung instead + 1, and its recording
    X: Piece


class Note:
    on: i
    mach: i
    up: i
    hasln: i
    hasbt: i
    burst: i
    fading: i
    pick: i
    voice: i
    alone: i
    want: i
    n: i
    ng: i
    m: i
    born: i
    next: i
    sang: i
    tail: i
    toned: i
    shots: i
    rows: i
    crew: i
    r: Shape
    row: Row
    env: f
    a: f
    da: f
    ns: f
    t: f
    u: f
    ln: f
    BT: f
    sc: f
    lead: f
    rate: f
    ri: f
    n0: f
    vel: f
    cgk: f
    human: f
    scoop: f
    vib: f
    tk: f
    lips: f
    l1: f
    l2: f
    hist: f[7]
    S: i[20]                    # its singers
    tm: f[20]                   # and when the next pulse of each comes; right after S (sing() counts on it)
    key: i[22]                  # the frame's words the values below were made from
    stale: i
    T: f
    Ti: f
    sz: f
    szi: f
    ve: f
    atk: f
    tl: f
    scd: f
    gl: f
    drift: f
    vibr: f
    vr: f
    vd: f
    calm: f
    scoA: f
    scoB: f
    vowl: f
    open: f
    grwl: f


class Lay:                      # a piece this pulse lays down
    x: i
    mk: f
    per: f
    inv: f
    G: f
    big: f


class Glob:
    now: i
    rnd: i
    nfree: i
    pulses: i
    skipped: i
    lost: i
    ask: i                      # somebody came, went or still waits for a place
    T: f
    Ti: f
    sco: f
    vowl: f
    size: f
    sizei: f
    gain: f
    lgT: f
    nL: i
    L: f[18]
    head: i[16]
    mix: f[18]
    buf: f[24]


ARRAYS = {"NOTES": (Note, 16), "PLACES": (Place, 128), "SINGERS": (Singer, 96), "FREE": (One, 96), "SHOTS": (Shot, 64)}


class One:
    x: i


# ---- small arithmetic -------------------------------------------------------------------------------------------------------------------------------------------------------
@inline
def rd(at: i) -> i:
    w = wi(FR + (at & 0xFFFFFFFC))
    if at & 2:
        w = w >> 16
    return w & 0xFFFF


@inline
def knob(v: i, slot: i) -> f:
    """a knob, 0..127, from the frame"""
    return flt(rd(146 * v + 218 + 2 * (slot - 25)) >> 8)


def fine(v: i, slot: i) -> f:
    """the same with what lies between two steps: an LFO moves a knob by less than a step a frame, and a pitch that moves in whole steps of PTCH (19 cents) is a staircase"""
    return flt(rd(146 * v + 218 + 2 * (slot - 25))) * (1 / 256)


def pow2(x: f) -> f:
    y = x + 64.
    i = trunc(y)
    fr = y - flt(i)
    p = K["C5"] * fr + K["C4"]
    p = p * fr + K["C3"]
    p = p * fr + K["C2"]
    p = p * fr + K["C1"]
    p = p * fr + K["C0"]
    return asf(bits(p) + ((i - 64) << 23))


def lg2(x: f) -> f:
    b = bits(x)
    a = SYM["LG"] + (((b >> 15) & 0xFF) << 2)
    y = wf(a)
    return flt((b >> 23) - 127) + (y + (wf(a, 1) - y) * (flt(b & 0x7FFF) * (1 / 32768)))


@inline
def up(x: f) -> f:
    y = x
    if y < 0.:
        y = 0.
    elif y > 1.:
        y = 1.
    return y


@inline
def ease(x: f) -> f:
    return x * x * (3. - 2. * x)


@inline
def quarter(x: f) -> f:
    return x * (2. - x)


def sine(x: f) -> f:
    k = flt(trunc(x))
    if k > x:
        k = k - 1.
    p = (x - k) - .5
    a = p if p >= 0. else -p
    y = p * (.5 - a) * -16.
    a = y if y >= 0. else -y
    return y * (.775 + .225 * a)


def rnd() -> f:
    x = G.rnd * 1664525 + 1013904223
    G.rnd = x
    return flt(x >> 9) * 2 ** -23


def line(T: Pt, n: i, t: f) -> f:
    if t <= T.t:
        return T.x
    while n > 1:
        b = ptr(Pt, num(T) + 12)
        if t < b.t:
            x = T.x
            return x + (b.x - x) * ((t - T.t) * T.inv)
        T = b
        n = n - 1
    return T.x


def ceil16(x: f) -> f:
    y = x * (1 / 16)
    k = flt(trunc(y))
    if k < y:
        k = k + 1.
    return k * 16.


def velo(q: Note, k: f) -> f:
    return pow2(k * (1 / 64) * (q.vel - 100.) * (1 / 50))


# ---- singers and their places ---------------------------------------------------------------------------------------------------------------------------------------------
def leave(q: Note, a: i):
    """the singers from number a on stop; what they have begun rings out"""
    for k in range(a, q.ng):
        g = ptr(Singer, q.S[k])
        ptr(Place, g.pl[0]).sings = 0
        if q.alone:
            ptr(Place, g.pl[1]).sings = 0
            ptr(Place, g.pl[2]).sings = 0
        FREE[G.nfree].x = num(g)
        G.nfree = G.nfree + 1
    if a < q.ng:
        q.ng = a


def shoot(q: Note, v: i, p: Piece, at: i, gain: f):
    """a sound played once: from `at` samples after the frame's start; when that is in the past, from inside the recording"""
    s = SHOTS[v << 2]
    for k in range(4):
        if s.n == 0:
            q.shots = q.shots + 1
            s.x, s.n, s.wait, s.g, s.fade = p.x + 700 * 4, p.size, at, gain, 192
            if at < 0:
                s.x, s.n, s.wait, s.fade = s.x - (at << 3), s.n + at, 0, 0
            return
        s = ptr(Shot, num(s) + 20)
    G.lost = G.lost + 1


@inline
def rowof(q: Note, c: Crew) -> Row:
    return ptr(Row, q.rows + c.row * 24)


def vowel(who: i, v: i, note: f) -> Piece:
    """the recording of vowel v nearest to the note; 0 when the singer has none"""
    n = ptr(Nat, SYM["NATS"] + who * 124)
    best, d, k = 0, 1e9, 0
    while k < n.n:
        e = n.note[k] - note
        if e < 0.:
            e = -e
        if e < d:
            best, d = k, e
        k = k + 1
    if n.p[v * 5] == 0:
        best = 0
    return ptr(Piece, n.p[v * 5 + best])


def start(q: Note, v: i):
    V = ptr(Vox, SYM["VOICES"] + min(rd(146 * v + 218) >> 8, 5) * 40)
    k = min(rd(146 * v + 218 + 4) >> 8, V.ny - 1)
    ra = knob(v, 36)
    if ra > 0.:
        k = k + trunc(rnd() * (flt(trunc(ra * flt(V.ny - 1) * (1 / 127) + .5)) + 1.))
        while k >= V.ny:
            k = k - V.ny
    q.rate, q.ri = 1., 1.
    x = knob(v, 53)
    if x != 64.:
        q.rate = pow2((x - 64.) * (1 / 63))
        q.ri = pow2((64. - x) * (1 / 63))
    n0 = flt(rd(2 + 2 * v)) * (1 / 256) + (fine(v, 48) - 64.) * (12 / 64)
    q.n0 = n0
    leave(q, 0)
    if not q.on:
        q.env = -1.
    q.voice = min(rd(146 * v + 218) >> 8, 5)
    q.alone, q.want = V.alone, V.want
    h = trunc(min(max(n0 + .5, 0.), 127.))
    q.crew = V.crew[0] if h < 54 else V.crew[1] if h < 60 else V.crew[2] if h < 67 else V.crew[3]
    q.rows = V.rows + k * V.nw * 24
    h = SYM["PRE"] + q.voice * 12
    q.human, q.scoop, q.vib = wf(h), wf(h, 1), wf(h, 2)
    lead = 0.
    c = ptr(Crew, q.crew)
    q.row = rowof(q, c)
    q.r = q.row.shape
    for j in range(q.want):
        w = rowof(q, c)
        if w.cons:
            lead = max(lead, w.cons.lead * q.ri)
        if w.shot:
            lead = max(lead, w.shot.lead)
        lead = max(lead, w.shape.ld)
        c = ptr(Crew, num(c) + 40)
    q.want = min(q.want, trunc(knob(v, 29) * flt(q.want - 1) * (1 / 127) + .5) + 1)      # SING
    lead = min(ceil16(lead), ceil16(1440. * q.ri))
    q.lead, q.t, q.u = lead, -lead, -lead
    q.stale = 1
    G.ask = 1
    q.on, q.up, q.hasln, q.hasbt, q.sc, q.m, q.born, q.next, q.burst, q.fading = 1, 0, 0, 0, 1., 0, G.now, G.now, 0, 0
    q.vel = flt(rd(52 + 2 * v) >> 8)
    q.cgk = pow2((knob(v, 51) - 64.) * (1 / 24))
    p = q.row.shot
    if p:
        shoot(q, v, p, trunc(lead - p.lead), p.g * q.r.cg * q.cgk * LOUD * velo(q, knob(v, 52)))


def enter(p: Place, v: i):
    """a place goes into its voice's list; out of the one it may still be in"""
    if p.v:
        a = adr(G.head[p.v - 1])
        while wi(a) != num(p):
            a = adr(ptr(Place, wi(a)).nxt)
        puti(a, num(p.nxt))
    p.v = v + 1
    a = adr(G.head[v])
    while wi(a) and wi(a) < num(p):
        a = adr(ptr(Place, wi(a)).nxt)
    p.nxt = ptr(Place, wi(a))
    puti(a, num(p))


def join(q: Note, a: Place, b: Place, d: Place):
    n = G.nfree - 1
    G.nfree = n
    g = ptr(Singer, FREE[n].x)
    v = q.voice
    a.sings = b.sings = d.sings = 1
    enter(a, q.pick)
    if q.alone:
        enter(b, q.pick)
        enter(d, q.pick)
    g.pl[0], g.pl[1], g.pl[2] = num(a), num(b), num(d)
    c = ptr(Crew, q.crew + q.ng * 40)
    sprd = knob(q.pick, 41) * (1 / 64)
    w = rowof(q, c)
    r = w.shape
    late = c.late * sprd
    g.c, g.r, g.late, g.C, g.E, g.M = c, r, late, w.cons, w.shut, w.hum
    ld, jn, jl = r.ld, r.join, r.jl
    if w.cons:
        ld, jn, jl = w.cons.lead * q.ri, jn * q.ri, jl * q.ri
    g.join, g.jl = jn, jl
    n0 = q.n0
    if c.low:
        n0 = n0 - 12.
    for k in range(r.nv):
        p = vowel(c.who, r.v[k], n0)
        g.W[k] = num(p)
    for k in range(r.nv):
        p = ptr(Piece, g.W[k])
        g.J[k] = p.lo + (p.top - p.lo) * (.25 + .5 * rnd())
    z = LN * c.cents * sprd
    zz = .5 * z * z
    det, deti = 1. - z + zz, 1. + z + zz
    if c.low:
        det, deti = det * 2., deti * .5
    g.det, g.deti = det, deti
    g.q0 = rnd()
    g.q1 = rnd()
    g.q2 = (.3 + .3 * rnd()) * (1 / 24000)
    g.q3 = (4.8 + .8 * rnd()) * (1 / 24000)
    g.slot = g.jc = g.je = g.jm = g.plain = g.xa = 0
    t0 = max(-ld, q.t - late)
    g.t0 = t0
    g.t = t0 + late - q.t
    g.cut = 1 if w.cons and t0 > -ld else 0
    g.fresh = 1 if not w.cons or t0 > jn else 0
    g.ramp = r.fade if t0 <= jn else ms(30)
    q.S[q.ng] = num(g)
    q.tm[q.ng] = g.t
    q.ng = q.ng + 1


def share():
    """who may sing: at most 90 at once (MOST; the plan's step down from 96, as the load is estimated over 70 % with 96), 16 new ones a frame"""
    h = r = 0
    for v in range(16):
        q = NOTES[v]
        if q.on:
            if q.fading:
                r = r + 1
            else:
                h = h + 1
    G.ask = 0
    if h + r == 0:
        return
    left, go = 90, 0
    if h:
        m = max(trunc(flt(90 - r) * wf(SYM["INV"], h)), 1)
        for v in range(16):
            q = NOTES[v]
            if q.on and not q.fading:
                q.n = min(q.want, m)
                left = left - q.n
                if q.ng > q.n:
                    leave(q, q.n)
                if q.ng < q.n:
                    G.ask = 1
                    if G.now - q.born < 24 or G.now - q.next >= 0:
                        go = 1
    if r:
        m = trunc(flt(left) * wf(SYM["INV"], r))
        for v in range(16):
            q = NOTES[v]
            if q.on and q.fading:
                q.n = max(min(q.ng, m), 1)
                if q.ng > q.n:
                    leave(q, q.n)
    if go:
        hand()


def hand():
    """places for the singers that may join: single singers first, then the oldest note"""
    for v in range(16):
        NOTES[v].pick = 0
    go, p, end = 16, PLACES[0], num(PLACES[128])
    while True:
        best, who, age = ptr(Note, 0), 0, 0
        for v in range(16):
            q = NOTES[v]
            if q.on and not q.fading and q.ng < q.n and not q.pick:
                e = G.now - q.born
                if q.alone:
                    e = e + 0x40000000
                if not best or e > age:
                    best, who, age = q, v, e
        if not best:
            return
        q = best
        q.pick = 1
        while q.ng < q.n and go:
            if G.now - q.born >= 24 and G.now - q.next < 0:
                break
            a = b = d = ptr(Place, 0)
            while num(p) < end:
                if not p.sings and p.rest <= 0:
                    if not a:
                        a = b = d = p
                        if not q.alone:
                            p = ptr(Place, num(p) + 144)
                            break
                    elif num(b) == num(a):
                        b = p
                    else:
                        d = p
                        p = ptr(Place, num(p) + 144)
                        break
                p = ptr(Place, num(p) + 144)
            if not a or q.alone and (num(b) == num(a) or num(d) == num(a)):
                return
            q.pick = who
            join(q, a, b, d)
            q.pick = 1
            go = go - 1
            q.next = G.now + 8


# ---- once a frame -------------------------------------------------------------------------------------------------------------------------------------------------------------
def ctl():
    on, off, bit = rd(34), rd(36), 1
    G.pulses = 0
    for v in range(16):
        q = NOTES[v]
        q.sang = 0
        if rd(148 + 2 * v) != 5:
            if q.on:
                leave(q, 0)
                G.ask = 1
            q.on = q.mach = 0
            if q.shots:
                q.shots = 0
                s = SHOTS[v << 2]
                for k in range(4):
                    s.n = 0
                    s = ptr(Shot, num(s) + 20)
        else:
            q.mach = 1
            if off & bit and q.on:
                q.up = 1
            if on & bit:
                start(q, v)
            if q.on:
                clock(q)
        bit = bit + bit
    if G.ask:
        share()
    for v in range(16):
        if NOTES[v].on:
            sing(NOTES[v], v)
    G.now = G.now + 1

def clock(q: Note):
    """when the note ends"""
    if q.t >= 268435456. and not q.up:                    # held for an hour and a half: the time goes back by half, or after three hours it would stand still and the note never end
        q.t = q.t - 134217728.
    r, t = q.r, q.t
    if q.up and not q.hasln:
        q.ln = t + q.lead
        q.hasln = 1
    if not q.hasbt:
        if r.end == 1:
            if q.hasln:
                q.BT = max(min(max(q.ln, r.min), 12000.), t + r.cl)
                q.hasbt = 1
            elif t >= 12000. - r.cl:
                q.BT = max(12000., t + r.cl)
                q.hasbt = 1
        elif q.hasln:
            q.BT = max(max(q.ln + r.ext, r.min), t + (r.cl if r.end else 0.))
            q.hasbt = 1
    if q.hasbt and r.must > 0. and q.u < r.must:
        q.BT = max(q.BT, t + (r.must - q.u) * .5)
    k = 1 if q.hasbt and t >= q.BT and r.end != 1 else 0
    if k != q.fading:
        q.fading = k
        G.ask = 1


def knobs(q: Note, v: i):
    """what the knobs and the note word give, worked out again only when one of them moved"""
    q.stale = 0
    pt = fine(v, 48) - 64.
    note = min(max(flt(rd(2 + 2 * v)) + pt * 48., 6144.), 22528.)
    x = K["LT"] - (note * K["N12"] + K["N69"])
    q.T = pow2(x)
    q.Ti = pow2(-x)
    z = fine(v, 49) * 256. * K["SZ"] - K["SZ0"]
    sz = pow2(z)
    szi = pow2(-z)
    if q.voice == 3 and note < 10240.:
        m = 1. + .15 * up((40. - note * (1 / 256)) * (1 / 7))
        sz = sz * m
        szi = szi * vy_div(1., m)
    s = knob(v, 46)
    if s > 0.:
        m = min(max((note * (1 / 256) - wf(SYM["MID"], q.voice)) * (.175 / 12), -.4), .4) * s * (1 / 127)
        sz = sz * pow2(-m)
        szi = szi * pow2(m)
    q.sz, q.szi = sz, szi
    q.ve = velo(q, knob(v, 52))
    x = knob(v, 30)
    q.atk = ms(4) * pow2(x * (1 / 16)) if x > 0. else 0.
    q.tl = ms(70) * pow2((knob(v, 32) - 64.) * (1 / 12))
    q.tk = knob(v, 55)
    q.gl = pow2((64. - knob(v, 31)) * (1 / 32))
    calm = 1. - knob(v, 38) * (1 / 127)
    q.calm = calm
    x = knob(v, 45)
    q.drift = (x * (3 / 64) if x <= 64. else 3. + (x - 64.) * (17 / 63)) * calm
    q.vibr = (q.vib + knob(v, 33) * (50 / 127)) * calm
    x = knob(v, 34)
    q.vr = 1. if x == 64. else pow2((x - 64.) * (.8 / 64))
    q.vd = knob(v, 57) * 300.
    x = knob(v, 35)
    q.scd = wf(SYM["SCDEC"], min(trunc(x), 127))
    q.scoA = q.scoop * min(x, 64.) * (1 / 64)
    q.scoB = (x - 64.) * (1 / 63) * (700. - q.scoop) if x > 64. else 0.
    q.vowl = (fine(v, 50) - 64.) * (1 / 32)
    q.open = knob(v, 60)
    q.grwl = knob(v, 59)


def moves(q: Note):
    """what bends the pitch and the mouth in this frame, for all the note's singers"""
    calm = q.calm
    G.sco = q.scoA * q.sc * calm
    T, Ti = q.T, q.Ti
    if q.scoB > 0.:
        d = q.scoB * q.sc * calm
        if d > 0.:
            T = T * pow2(d * (1 / 1200))
            Ti = Ti * pow2(d * (-1 / 1200))
    G.T, G.Ti = T, Ti
    b = q.vowl
    if q.open > 0.:                                       # every note opens from OO to its own vowel, in 80 to 600 ms
        w = q.open * (1 / 127)
        b = b + 4. * quarter(w) * ease(up(1. - vy_div(max(q.t, 0.), ms(80) + ms(520) * w)))
    G.vowl = b


def sing(q: Note, v: i):
    r, t = q.r, q.t
    if vy_same((FR + 218 + 146 * v) & 0xFFFFFFFC, adr(q.key), rd(2 + 2 * v)) or q.stale:
        knobs(q, v)
    n = q.ng
    if n:
        a = wf(SYM["ISQ"], n)
        if q.m:
            a = (a - q.ns) * K["NSM"] + q.ns
        q.ns = a
        q.m = n
    go, at = 0, adr(q.S)
    while n > 0:
        s = asf(wi(at + 80))
        if s < 16.:
            g = ptr(Singer, wi(at))
            g.t = s
            if go == 0:
                moves(q)
                go = 1 if G.vowl != 0. or q.grwl > 0. or r.end and q.hasbt else 2
            if g.plain == 2 and go == 2:
                held(q, g)
            elif g.plain and not q.alone:
                bent(q, g)
            else:
                pulse(q, g)
            s = g.t
        puti(at + 80, bits(s - 16.))
        at = at + 4
        n = n - 1
    # loudness: the syllable's own line, the easing off, then closing or release
    e1 = t + 16.
    ve = q.ve
    A = ve * LOUD * line(ptr(Pt, adr(r.loud)), r.nl, q.u) * (1. - .25 * up((e1 - ms(100)) * (2 / 24000)))
    done = 0
    if q.atk > 0. and e1 + q.lead < q.atk:
        A = A * vy_div(e1 + q.lead, q.atk)
    if q.hasbt:
        d = e1 - q.BT
        if r.end == 1:
            if d > 0.:
                A = A * line(ptr(Pt, SYM["HUM"] + 4), 6, d)
            if q.hasln:
                w = up(vy_div(max(q.ln, q.BT) + ms(400) - e1, ms(120)))
                A = A * w
                if not w > 0.:
                    done = 1
            if d >= 72000.:
                done = 1
        elif r.end:
            w = up(vy_div(q.BT + ms(4) - e1, r.off))
            A = A * w
            if not w > 0.:
                done = 1
        elif d > 0.:
            w = up(1. - vy_div(d, q.tl))
            A = A * (w * w)
            if not w > 0.:
                done = 1
        if r.end >= 2 and not q.burst:
            q.burst = 1
            p = q.row.burst
            shoot(q, v, p, trunc(q.BT - t + r.gap), p.g * r.puff * q.cgk * LOUD * ve)
    a = A if q.env < 0. else q.env
    b = 0.
    if not done:
        b = a + min(max(A - a, -SLEW), SLEW)
    q.a = a
    q.da = (b - a) * K["SB"]
    q.sang = 1
    q.env = b
    q.lips = up((q.BT - t) * (1 / 480)) if r.end == 2 and q.hasbt else 1.
    if done:
        G.ask = 1
        leave(q, 0)
        q.on = 0
        q.env = -1.
    if t >= 0.:
        q.sc = q.sc * q.scd
        s = 16.
        if q.hasbt and r.must > 0.:
            s = 32.
        q.u = q.u + s * q.gl
        q.t = t + 16.
    else:
        q.t = t + 16.
        q.u = q.t


# ---- the pulses of one singer in this block ----------------------------------------------------------------------------------------------------------------------------------
@inline
def level(p: Piece, lg: f) -> f:
    """how loud a recording comes out when its pitch is moved"""
    x = min(max((lg - G.lgT) * RATS + 4., 0.), 7.999)
    k = trunc(x)
    a = p.cal[k]
    return p.g * .5 * (a + (p.cal[k + 1] - a) * (x - flt(k)))


def add(x: i, mk: f, per: f, inv: f, s: f, big: f):
    n = G.nL
    G.nL = n + 1
    if n < 3:
        L = ptr(Lay, adr(G.L) + n * 24)
        L.x, L.mk, L.per, L.inv, L.G, L.big = x, mk, per, inv, s, big


def near(p: Piece, j: i, st: f) -> i:
    """the pulse place nearest to st, looked for from place j"""
    a = ptr(Mark, num(p.m) + (j << 4))
    d = a.m - st
    if d < 0.:
        d = -d
    while j > 0:
        e = ptr(Mark, num(a) - 16).m - st
        if e < 0.:
            e = -e
        if e > d:
            break
        a, d, j = ptr(Mark, num(a) - 16), e, j - 1
    while j + 1 < p.n:
        e = ptr(Mark, num(a) + 16).m - st
        if e < 0.:
            e = -e
        if e >= d:
            break
        a, d, j = ptr(Mark, num(a) + 16), e, j + 1
    return j


@inline
def walk(W: Piece, at: i, hop: f, calm: f):
    """on through the recording, there and back"""
    b = wi(at)
    s = b & 0x80000000
    J = asf(b ^ s) + asf(bits(hop * W.Pi) ^ s) * calm
    if not J <= W.top:
        J = W.top + W.top - J
        s = 0x80000000
    if not J >= W.lo:
        J = W.lo + W.lo - J
        s = 0
    puti(at, bits(J) | s)


@inline
def sung(W: Piece, X: Piece, J: f, s: f, big: f):
    """a piece of a vowel, at the place the walk has reached"""
    if num(X) == num(W):
        j = trunc(J + .5)
    else:
        j = trunc(X.lo + vy_div(J - W.lo, W.top - W.lo) * (X.top - X.lo) + .5)
    add(X.x, wf(num(X.m) + (j << 3)), X.P, X.Pi, s * level(X, X.lg) * G.gain, big)


def swap(g: Singer, v: i, W: Piece, n0: f) -> Piece:
    """VOWL for a choir singer: the one recording sung instead of W; looked up when it becomes another vowel"""
    p = min(max(flt(v) + G.vowl, 0.), 4.)
    a = min(trunc(p), 3)
    c = g.c
    if p - flt(a) > c.sv:
        a = a + 1
    if a + 1 != g.xa:
        g.xa = a + 1
        if c.low:
            n0 = n0 - 12.
        X = vowel(c.who, a, n0)
        g.X = X if X else W
    return g.X


def shifted(q: Note, g: Singer, v: i, W: Piece, J: f, w: f, big: f):
    """VOWL: from the sung vowel along ee eh ah oh oo"""
    if not q.alone:
        sung(W, swap(g, v, W, q.n0), J, w, big)
        return
    p = min(max(flt(v) + G.vowl, 0.), 4.)
    a = min(trunc(p), 3)
    x = p - flt(a)
    c = g.c
    n = q.n0
    if c.low:
        n = n - 12.
    A, B = vowel(c.who, a, n), vowel(c.who, a + 1, n)
    if not A:
        A = W
    if not B:
        B = W
    if 1. - x > 0.:
        sung(W, A, J, w * (1. - x), big)
    if x > 0.:
        sung(W, B, J, w * x, big)


def pulse(q: Note, g: Singer):
    r, c = g.r, g.c
    G.size, G.sizei, G.gain = q.sz * c.sz, q.szi * c.szi, q.ns * c.gain
    while True:
        t = q.t + g.t - g.late
        u = t if q.t < 0. else q.u + g.t - g.late
        ce = q.drift * sine(g.q0 + g.q2 * t) - G.sco
        if q.vibr > 0. and t > q.vd:
            ce = ce + q.vibr * up((t - q.vd) * (2.5 / 24000)) * sine(g.q1 + g.q3 * q.vr * t)
        z = LN * ce
        zz = .5 * z * z
        Ts = G.T * g.det * (1. - z + zz)
        Tsi = G.Ti * g.deti * (1. + z + zz)
        G.lgT = lg2(Ts)
        G.nL = 0
        hop, voiced = Ts, 1
        wa = we = 0.
        if g.C and t < g.join + g.jl:
            wa = up(1. - vy_div(t - g.join, g.jl))
            if not q.alone:
                wa = 1. if wa > c.sw else 0.
            if wa > 0.:
                C = g.C
                st = C.V0 + 2. * t * q.rate
                j = g.jc
                a = ptr(Mark, num(C.m) + (j << 4))
                while j + 1 < C.n:                        # only onwards
                    e, f = ptr(Mark, num(a) + 16).m - st, a.m - st
                    if e < 0.:
                        e = -e
                    if f < 0.:
                        f = -f
                    if e > f:
                        break
                    a, j = ptr(Mark, num(a) + 16), j + 1
                g.jc = j
                w = quarter(wa) * (1. + (r.cg * q.cgk - 1.) * (1. - up((t - ms(5)) * (50 / 24000))))
                if g.cut:
                    w = w * up((t - g.t0) * (125 / 24000))
                if a.p > 0.:
                    add(C.x, a.m, a.p, a.inv, w * level(C, a.lg) * G.gain, 1.)
                else:
                    voiced = 0
                    hop = 144.
                    add(C.x, st, 144., 1 / 144, w * C.un * C.g * .5 * q.ns * c.gain, 0.)
        if g.E and q.hasbt:
            we = up((t - q.BT + r.cl) * (1 / 720))
            if we > 0.:
                if t >= q.BT - ms(4) and not g.M:
                    g.t = 1e9
                    return
                closing(q, g, t, we)
        if wa < 1. and we < 1. and voiced:
            m = line(ptr(Pt, adr(r.path)), r.np, u)
            nv = r.nv
            A = min(trunc(m), nv - 1)
            fm = m - flt(A)
            W = ptr(Piece, g.W[A])
            hop = Ts * (1. + wf(num(W.m) + (trunc(asf(bits(g.J[A]) & 0x7FFFFFFF) + .5) << 3), 1) * q.human * q.calm)
            w = quarter(1. - wa) * quarter(1. - we)
            if g.fresh and t - g.t0 < g.ramp:
                w = w * ease(up(vy_div(t - g.t0, g.ramp)))
            if fm > 0. and A + 1 < nv:
                if q.alone:
                    vow(q, g, A, m, u, w * (1. - fm))
                    vow(q, g, A + 1, m, u, w * fm)
                else:
                    if fm > c.sv:
                        A = A + 1
                    vow(q, g, A, m, u, w)
            else:
                vow(q, g, A, m, u, w)
            for k in range(nv):                           # an even walk through the recording, there and back
                walk(ptr(Piece, g.W[k]), adr(g.J[k]), hop, q.calm)
            if not q.alone and not g.E and (not g.C or t >= g.join + g.jl):
                g.plain = 1
            if (not g.C or t >= g.join + g.jl) and A == nv - 1 and fm == 0. and (not g.fresh or t - g.t0 >= g.ramp) and (not r.rnd or u - r.r0 >= r.r1):
                if u >= ptr(Pt, adr(r.path) + (r.np - 1) * 12).t:
                    g.plain = 2
        b = 1.
        if q.grwl > 0. and voiced:
            gr = q.grwl * (1 / 127)
            if g.slot & 1:
                b = 1. - gr * (.55 + .35 * rnd())
                hop = hop * (1. + gr * .07)
            else:
                hop = hop * (1. + gr * -.07)
        lay(q, g, Ts, Tsi, b)
        g.t = g.t + hop
        if g.t >= 16.:
            return


def held(q: Note, g: Singer):
    """pulse() for a singer who holds the last vowel, with nothing else going on: the same steps, those that would do nothing left out"""
    r, c = g.r, g.c
    k = r.nv - 1
    W = ptr(Piece, g.W[k])
    p = ptr(Place, g.pl[0])
    size, sizei = q.sz * c.sz, q.szi * c.szi
    lv = W.g * .5
    at = adr(g.J[k])
    while True:
        gt = g.t
        t = q.t + gt - g.late
        ce = q.drift * sine(g.q0 + g.q2 * t) - G.sco
        if q.vibr > 0. and t > q.vd:
            ce = ce + q.vibr * up((t - q.vd) * (2.5 / 24000)) * sine(g.q1 + g.q3 * q.vr * t)
        z = LN * ce
        zz = .5 * z * z
        Ts = G.T * g.det * (1. - z + zz)
        x = min(max((W.lg - lg2(Ts)) * RATS + 4., 0.), 7.999)
        j = trunc(x)
        a = W.cal[j]
        A = lv * (a + (W.cal[j + 1] - a) * (x - flt(j))) * (q.ns * c.gain)
        j = num(W.m) + (trunc(asf(wi(at) & 0x7FFFFFFF) + .5) << 3)
        hop = Ts * (1. + wf(j, 1) * q.human * q.calm)
        i = trunc(gt) + 1
        fr = flt(i) - gt
        o = ptr(Grain, adr(p.g) + (g.slot << 5))
        g.slot = (g.slot + 1) & 3
        if o.left > 0:
            G.skipped = G.skipped + 1
        elif A > 0.:
            step = sizei + sizei
            h = size * W.P
            hi = W.Pi * sizei
            if not h <= K["LIM"] * Ts:
                h = K["LIM"] * Ts
                hi = G.Ti * g.deti * (1. + z + zz) * K["LIMI"]
            hi = hi * K["PI"]
            e = hi * hi
            e = e - e * e * K["TW"]
            eg = A * e
            left = trunc(h + h - fr)
            o.pos = wf(j) - h * step + step * fr
            o.left = left + (i << 16)
            o.w = eg * .5 * fr * fr
            o.d = eg * (fr - .5)
            o.x = W.x
            o.e = e
            o.step = step
            o.eg = eg
            p.rest = max(p.rest, i + left)
            G.pulses = G.pulses + 1
        walk(W, at, hop, q.calm)
        g.t = gt + hop
        if g.t >= 16.:
            return


def bent(q: Note, g: Singer):
    """pulse() for a choir singer whose consonant is over: one recording a pulse, while the vowels move, and with VOWL and GRWL"""
    r, c = g.r, g.c
    n, k = r.nv - 1, r.nv - 1
    W = S = ptr(Piece, g.W[k])
    w = big = 1.
    p = ptr(Place, g.pl[0])
    size, sizei = q.sz * c.sz, q.szi * c.szi
    while True:
        gt = g.t
        t = q.t + gt - g.late
        if g.plain == 1:                                  # still on the way from vowel to vowel
            u = t if q.t < 0. else q.u + gt - g.late
            m = line(ptr(Pt, adr(r.path)), r.np, u)
            k = min(trunc(m), n)
            fm = m - flt(k)
            W = ptr(Piece, g.W[k])
            w = big = 1.
            if g.fresh and t - g.t0 < g.ramp:
                w = ease(up(vy_div(t - g.t0, g.ramp)))
            elif k == n and fm == 0. and (not r.rnd or u - r.r0 >= r.r1) and u >= ptr(Pt, adr(r.path) + (r.np - 1) * 12).t:
                g.plain = 2
            wj = k
            if fm > c.sv and k < n:
                k = k + 1
            S = ptr(Piece, g.W[k])
            if r.rnd and r.v[k] != 4 and u - r.r0 < r.r1:
                big = big + r.r2 * ease(1. - up(vy_div(u - r.r0, r.r1)))
            if r.grow > 0. and r.v[k] == 2 and m > flt(k):
                big = big * (1. + r.grow * min(m - flt(k), 1.))
        else:
            k = wj = n
            w = big = 1.
            W = S = ptr(Piece, g.W[k])
        X = S
        if G.vowl != 0. and k == n:
            X = swap(g, r.v[k], S, q.n0)
        ce = q.drift * sine(g.q0 + g.q2 * t) - G.sco
        if q.vibr > 0. and t > q.vd:
            ce = ce + q.vibr * up((t - q.vd) * (2.5 / 24000)) * sine(g.q1 + g.q3 * q.vr * t)
        z = LN * ce
        zz = .5 * z * z
        Ts = G.T * g.det * (1. - z + zz)
        x = min(max((X.lg - lg2(Ts)) * RATS + 4., 0.), 7.999)
        j = trunc(x)
        a = X.cal[j]
        A = w * (X.g * .5 * (a + (X.cal[j + 1] - a) * (x - flt(j)))) * (q.ns * c.gain)
        j = num(W.m) + (trunc(asf(bits(g.J[wj]) & 0x7FFFFFFF) + .5) << 3)
        hop = Ts * (1. + wf(j, 1) * q.human * q.calm)
        step0 = hop                                       # the walk goes on by this, growl or not
        J = asf(bits(g.J[k]) & 0x7FFFFFFF)
        if num(X) != num(S):
            J = X.lo + vy_div(J - S.lo, S.top - S.lo) * (X.top - X.lo)
        j = num(X.m) + (trunc(J + .5) << 3)
        if q.grwl > 0.:
            gr = q.grwl * (1 / 127)
            if g.slot & 1:
                b = 1. - gr * (.55 + .35 * rnd())
                hop = hop * (1. + gr * .07)
                if b < 1.:
                    A = A * b
            else:
                hop = hop * (1. + gr * -.07)
        i = trunc(gt) + 1
        fr = flt(i) - gt
        o = ptr(Grain, adr(p.g) + (g.slot << 5))
        g.slot = (g.slot + 1) & 3
        if o.left > 0:
            G.skipped = G.skipped + 1
        elif A > 0.:
            sz, szi = size, sizei
            if big != 1.:
                sz = sz * big
                szi = szi * vy_div(1., big)
            step = szi + szi
            h = sz * X.P
            hi = X.Pi * szi
            if not h <= K["LIM"] * Ts:
                h = K["LIM"] * Ts
                hi = G.Ti * g.deti * (1. + z + zz) * K["LIMI"]
            hi = hi * K["PI"]
            e = hi * hi
            e = e - e * e * K["TW"]
            eg = A * e
            left = trunc(h + h - fr)
            o.pos = wf(j) - h * step + step * fr
            o.left = left + (i << 16)
            o.w = eg * .5 * fr * fr
            o.d = eg * (fr - .5)
            o.x = X.x
            o.e = e
            o.step = step
            o.eg = eg
            p.rest = max(p.rest, i + left)
            G.pulses = G.pulses + 1
        if g.plain == 2 and r.nv == 1:
            walk(W, adr(g.J[0]), step0, q.calm)
        else:
            for k in range(r.nv):
                walk(ptr(Piece, g.W[k]), adr(g.J[k]), step0, q.calm)
        g.t = gt + hop
        if g.t >= 16.:
            return


def closing(q: Note, g: Singer, t: f, we: f):
    """the lips or the tongue close: the start of a B or D read backwards; or the hum of a real M, walked there and back"""
    r, E, M = g.r, g.E, g.M
    wm = 0.
    if M:
        wm = up((t - q.BT + ms(12)) * (50 / 24000))
    if wm < 1.:
        j = near(E, g.je, E.V0 + 2. * max(q.BT - t, ms(3)))
        g.je = j
        a = ptr(Mark, num(E.m) + (j << 4))
        if a.p > 0.:
            add(E.x, a.m, a.p, a.inv, quarter(we) * quarter(1. - wm) * level(E, a.lg) * G.gain, 1.)
    if wm > 0.:
        lo = M.V0 - 2. * M.lead + ms(44)
        w = max(M.V0 - ms(24), lo + ms(40)) - lo
        y = 2. * max(t - q.BT, 0.)
        y = y - flt(trunc(vy_div(y, w + w))) * (w + w)
        j = near(M, g.jm, lo + (w - y if y < w else y - w))
        g.jm = j
        a = ptr(Mark, num(M.m) + (j << 4))
        if a.p > 0.:
            add(M.x, a.m, a.p, a.inv, quarter(wm) * level(M, a.lg) * G.gain, 1.)


def vow(q: Note, g: Singer, k: i, m: f, u: f, w: f):
    r = g.r
    W = ptr(Piece, g.W[k])
    big = 1.
    if r.rnd and r.v[k] != 4 and u - r.r0 < r.r1:         # a W: the mouth itself slides open
        big = big + r.r2 * ease(1. - up(vy_div(u - r.r0, r.r1)))
    if r.grow > 0. and r.v[k] == 2 and m > flt(k):
        big = big * (1. + r.grow * min(m - flt(k), 1.))
    if G.vowl != 0. and k == r.nv - 1:
        shifted(q, g, r.v[k], W, asf(bits(g.J[k]) & 0x7FFFFFFF), w, big)
    else:
        sung(W, W, asf(bits(g.J[k]) & 0x7FFFFFFF), w, big)


def lay(q: Note, g: Singer, Ts: f, Tsi: f, b: f):
    """a pulse's grains, one a piece"""
    i = trunc(g.t) + 1
    fr = flt(i) - g.t
    slot = g.slot
    n = min(G.nL, 3)
    L = ptr(Lay, adr(G.L))
    for k in range(n):
        A = L.G
        if q.grwl > 0. and b < 1.:
            A = A * b
        if A > 0.:
            sz, szi, big = G.size, G.sizei, L.big
            if big != 1.:
                if big == 0.:
                    sz = szi = 1.
                else:
                    sz = sz * big
                    szi = szi * vy_div(1., big)
            step = szi + szi
            h = sz * L.per
            hi = L.inv * szi
            if big != 0. and not h <= K["LIM"] * Ts:
                h = K["LIM"] * Ts
                hi = Tsi * K["LIMI"]
            hi = hi * K["PI"]
            e = hi * hi
            e = e - e * e * K["TW"]
            hs = h * step
            eg = A * e
            left = trunc(h + h - fr)
            p = ptr(Place, g.pl[k])
            o = ptr(Grain, adr(p.g) + (slot << 5))
            if o.left > 0:                                # the old grain is still sounding (a jump up in pitch): leave it
                G.skipped = G.skipped + 1
            else:
                o.pos = L.mk - hs + step * fr
                o.left = left + (i << 16)
                o.w = eg * .5 * fr * fr
                o.d = eg * (fr - .5)
                o.x = L.x
                o.e = e
                o.step = step
                o.eg = eg
                p.rest = max(p.rest, i + left)
                G.pulses = G.pulses + 1
        L = ptr(Lay, num(L) + 24)
    g.slot = (slot + 1) & 3


class Grain:                    # vy_mix (vy_asm.py) reads it
    pos: f
    left: i
    w: f
    d: f
    x: i
    e: f
    step: f
    eg: f


# ---- a voice's sound ----------------------------------------------------------------------------------------------------------------------------------------------------------
def voice(v: i, out: i):
    q = NOTES[v]
    a = adr(G.head[v])
    B = adr(G.buf) + 28
    any, n = q.sang, 0
    if wi(a):
        vy_zero(adr(G.mix), 18)
        n = vy_mix(wi(a), adr(G.mix))
        if n & 1:                                         # some have rung out: out of the list
            while wi(a):
                p = ptr(Place, wi(a))
                if p.rest <= 0 and not p.sings:
                    p.v = 0
                    puti(a, num(p.nxt))
                else:
                    a = adr(p.nxt)
    if q.sang and n & 16:
        vy_env(adr(G.mix), B, q.a, q.da)
    elif any or q.tail or q.shots:
        vy_zero(B, 16)
    if q.sang and (q.tk != 64. or q.lips < 1.):
        tone(q, B)
        q.toned = 1
    else:
        q.toned = 0
    if q.shots:
        any = 1
        s = SHOTS[v << 2]
        for k in range(4):
            if s.n > 0:
                play(s, B)
                if s.n == 0:
                    q.shots = q.shots - 1
            s = ptr(Shot, num(s) + 20)
    if not q.mach:
        q.tail = 0
        vy_zero(adr(q.hist), 7)
        return
    if not any and not q.tail:
        vy_zero(out, 32)
        return
    q.tail = any
    vy_fir(B - 28, out, adr(q.hist))


def play(s: Shot, b: i):
    """a sound played once: every other word of the 48 kHz recording"""
    x, n, k, gain = s.x, s.n, 16, s.g
    if s.wait > 0:
        k = 16 - s.wait
        s.wait = max(s.wait - 16, 0)
        if k <= 0:
            return
        b = b + ((16 - k) << 2)
    k = min(k, n)
    s.n = n - k
    while k > 0:
        y = wf(x)
        if s.fade < 192:
            y = y * wf(SYM["FADE"], s.fade)
            s.fade = s.fade + 1
        putf(b, wf(b) + y * gain)
        x = x + 8
        b = b + 4
        k = k - 1
    s.x = x


def tone(q: Note, b: i):
    """TONE: left of the middle darker, right brighter. Also the lips shutting on a P"""
    k = q.tk
    dark = up((64. - k) * (1 / 8))
    x = min(max(k * .5, 0.), 32.) if k < 64. else 32.
    x = x * q.lips
    if q.lips < 1.:
        dark = 1.
    j = trunc(x)
    a = wf(SYM["TONEA"], j)
    a = a + (wf(SYM["TONEA"], j + 1) - a) * (x - flt(j))
    br = max((k - 64.) * (1.3 / 63), 0.)
    if br > 0. and not dark > 0.:
        a = wf(SYM["TONEA"], 19)
    l1 = l2 = 0.
    if q.toned:
        l1, l2 = q.l1, q.l2
    for n in range(16):
        y = wf(b)
        l1 = l1 + a * (y - l1)
        l2 = l2 + a * (l1 - l2)
        putf(b, y + dark * (l2 - y) if dark > 0. else y + br * (y - l2))
        b = b + 4
    q.l1, q.l2 = l1, l2


def boot():
    """everything empty; once, when the sound has arrived"""
    a = adr(G.now)
    while a < STATE_END:
        puti(a, 0)
        a = a + 4
    vy_zero(num(SHOTS[0]), 320)
    G.rnd = 20264
    for k in range(96):
        FREE[k].x = num(SINGERS[95 - k])
    G.nfree = 96
    for k in range(16):
        NOTES[k].env = -1.
