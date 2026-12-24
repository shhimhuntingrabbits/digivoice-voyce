"""Digivoice VOX reference model, v0.17 ("humanized" + P4 ensemble + P5 motion + LANG + RES/NASL/ROBO + smoothed knobs + Klatt consonants + STRK/SLOP/OPEN/WNDR + high band, anti-aliasing, velocity, female/child SIZE + note-off and voice hand-over + live pitch: bend, portamento; note-start budget; harmonic evening + AIR, TYPE + high-note guard every 4th block; v0.17: voiced half every 8th, breath half every 16th).

Written for Digivoice (AGPL-3.0-or-later). Spec: docs/vox_engine_spec.md.
Previous versions: engine/reference/history/.

What this is: the PC-side "golden" version of the VOX voice. It is written the way
the SHARC code will be: 48 kHz, 32-sample blocks, all slow maths (cos, exp, the
resonator coefficients, random drift) once per block through small table/polynomial
helpers, and only table reads, compares and multiply-adds per sample. Each DSP kernel
will later be checked against it.

Ideas used (see CREDITS.md; no code copied):
  - Cascade formant resonators with unity DC gain: Klatt (1980).
  - polyBLEP band-limited steps: Valimaki & Huovilainen (2007); v0.12's 4-point version
    from the integrated cubic B-spline: Valimaki, Pekonen & Nam (2012).
  - polyBLAMP for the glottal pulse's corners (v0.12): Esqueda, Valimaki & Bilbao (2016).
  - High band (v0.12): Klatt's (1980) parallel high formants, standing in for the
    higher-pole correction of Fant (1960).
  - Women's formant pattern for SIZE (v0.12): Gendrot & Adda-Decker (2005), Table 5.
  - Glottal pulse shape: Rosenberg (1971) trigonometric glottal flow model; VOX uses
    its time derivative (flow derivative = what the vocal tract is driven by).
  - Jitter/shimmer, pitch-synchronous breath noise, vibrato irregularity: standard
    voice-science observations (Klatt & Klatt 1990 for aspiration modulated by the
    glottal cycle).
  - Singers' formant tuning (F1 follows a high pitch, vowels converge): Sundberg (1987).
  - Locus-based consonant transitions: Delattre, Liberman & Cooper (1955);
    Sussman, McCaffrey & Matthews (1991). Values: phones.py.
"""
import csv
import math
import os

from accents import ACCENTS, LANGS, apply_accent
from phones import (BW, CONSONANTS, DEVOICED, DIPHTHONGS, F4, F5, LOCUS_K, PLACE, RELEASE_TAU,
                    SOFT_F2, SOLO_DB, is_vowel, split_token, tokenize, vowel_formants)
from phones import _GAD05_MF  # noqa: E402  (women's/men's formants per vowel, GAD05 Table 5)

SR = 48000
BLOCK = 32
TB = BLOCK / SR                      # block period, s
LN2 = math.log(2.0)
HERE = os.path.dirname(os.path.abspath(__file__))
BANK_CSV = os.path.join(HERE, "..", "..", "data", "banks", "syllables.csv")

CASCADE_GAIN = 0.12                  # output trim for the cascade branch
ROBO_STEP_BLOCKS = 36                # ROBO max: formants update every 37 blocks (~25 ms, ~40 Hz steps). EST.
LOUDNESS_EVEN = 0.6                  # share of the vowel loudness differences evened out (0 = off). EST.
LOUD_F1, LOUD_F2 = 6.72, -2.68      # dB per octave of F1 / F2: fitted to the model's own vowels
                                    # (126 cases, A-weighted, 2026-12-10); 500/1500 Hz = 0 dB
SOLO_ON = True                       # slots with no vowel get phones.SOLO_DB makeup (solo_levels.py)
# Silent-voice exit (decided 2026-12-10, silent_exit_check.py). The envelope is applied
# after the filters, so it also fades their ring-out. Levels are measured from where the
# fade began (a note can start fading before ATK has brought it to full). Once a fading
# voice is 66 dB down (FINISH_ENV) the rest of the fade takes FINISH_TIME per 60 dB, however long TAIL is:
# below -60 dB nothing is audible, and a long TAIL would otherwise keep a voice's full
# cost for another third of TAIL. At EXIT_ENV (-80 dB) the voice stops for good: filter
# and source states are cleared once, and each later block costs one flag test.
FINISH_ENV = 5e-4                    # -66 dB (6 dB margin over "inaudible")
FINISH_TIME = 0.03
EXIT_ENV = 1e-4
SMOOTH_TAU = 0.010                   # live knobs glide to a new value with this time constant (s). Set by click test 2026-12-10
RES_LOUDNESS = 0.6                   # RES gain makeup: out *= bandwidth factor ** this (AH/OO/EE within 1.6 dB). EST.
NASAL_POLE = 270.0                   # nasal pole (Hz) and its bandwidth: Klatt (1980) values
NASAL_POLE_BW = 100.0
NASAL_ZERO_SHIFT = 180.0             # nasal zero rises from the pole to 450 Hz at NASL max (Klatt range). EST.
NASAL_F1_BW = 1.5                    # F1 bandwidth grows by this x NASL (nasal coupling damps F1). EST.
NASAL_F1_UP = 50.0                   # F1 rises by this x NASL (Hz). EST.
NASAL_MAKEUP = 0.41                  # +3 dB by NASL 1/3 (nasal "ah" loses ~6 dB, "ee" ~0). EST.
# v0.12 high band. With 3-5 resonances at 48 kHz the cascade falls ~48 dB/octave above
# its last formant; a real tract has a resonance about every 1 kHz, so its spectrum keeps
# falling gently instead (the reason for Fant's "higher-pole correction"). Following
# Klatt's (1980) parallel high formants (R5/R6, A5/A6), the voice source also feeds one
# broad, fixed band-pass at HB_F (scaled by SIZE/STRK per note), added in parallel. Its
# level is set per block to HB_K x the cascade's own level at its highest formant,
# so the hand-over is seamless and the "air" follows the vowel.
HB_ON = True
HB_F = 5200.0
HB_BW = 4000.0
HB_X = 1.0                           # anchor: the highest formant itself
HB_K = 0.3                           # air band about 10 dB under that formant (hpc_fit.py)
BLEP4 = True                         # v0.12: 4-point B-spline polyBLEP (False = 2-point)
GT_MIN_FALL = 6.0                    # v0.12: shortest closing slope, in samples (alias test)
GLOTTAL_BLAMP = True                 # v0.12: round the open-phase corner (anti-aliasing)
GLOTTAL_LEVEL = 1.7                  # +4.6 dB: glottal pulse as loud as the saw (measured, /a/)
SQUARE_LEVEL = 0.63                  # -4.0 dB: square as loud as the saw (measured, /a/)

# Humanizing amounts at ROBO = 0 (all EST, picked from typical published ranges)
JITTER = 0.004                       # +-0.4 % period-to-period pitch variation
JITTER_ONSET = 0.010                 # extra at note start, fading over ONSET_TAU
ONSET_TAU = 0.15
SHIMMER = 0.05                       # +-5 % period-to-period amplitude variation
# slow pitch wander: now the DRFT knob (P4), 0..15 cents, default ~5
VIB_RATE_WANDER = 0.06               # +-6 % vibrato speed wander
VIB_DEPTH_WANDER = 0.20              # +-20 % vibrato depth wander
VIB_AMP_COUPLING = 0.10              # loudness moves 10 % with full vibrato
VIB_FORMANT_COUPLING = 0.012         # F1/F2 move 1.2 % with full vibrato
BREATH_CLOSED = 0.3                  # breath noise level while the glottis is closed
ANTICIPATE = 0.025                   # s: start moving toward the next sound early

# ------------------------------------------------------------------ control-rate maths
# Only these are allowed to do "expensive" maths, and only once per block.
_COS_N = 1024
_COS_TAB = [math.cos(2.0 * math.pi * i / _COS_N) for i in range(_COS_N + 1)]


def ctl_cos(cycles):
    """cos(2*pi*cycles) from a 1024-entry table with linear interpolation."""
    x = (cycles - math.floor(cycles)) * _COS_N
    i = int(x)
    return _COS_TAB[i] + (x - i) * (_COS_TAB[i + 1] - _COS_TAB[i])


def ctl_exp(y):
    """e**y: halve until |y| <= 1/8, 5th-order polynomial, square back."""
    n = 0
    while y > 0.125 or y < -0.125:
        y *= 0.5
        n += 1
    r = 1.0 + y * (1.0 + y * (0.5 + y * (1.0 / 6 + y * (1.0 / 24 + y * (1.0 / 120)))))
    for _ in range(n):
        r *= r
    return r


def anti_coefs(f, bw):
    """Two-zero antiresonator (Klatt): y = A*x + B*x1 + C*x2, the exact inverse of
    reso_coefs at the same f and bw. Coefficients once per note."""
    a, b, c, _ = reso_coefs(f, bw)
    ia = 1.0 / a
    return (ia, -b * ia, -c * ia)


def reso_coefs(f, bw):
    """Two-pole resonator: y = A*x + B*y1 + C*y2 (Klatt form, unity gain at DC)."""
    f = min(f, 0.45 * SR)
    r = ctl_exp(-math.pi * bw / SR)
    b = 2.0 * r * ctl_cos(f / SR)
    c = -r * r
    return (1.0 - b - c, b, c, r)


def _breakpoints(points, t):
    """Model helper: the value at time t on a list of (t, value) points, straight lines."""
    if t <= points[0][0]:
        return points[0][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t < t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return points[-1][1]


def blep4_x(x):
    """v0.12: 4-point polyBLEP residual from the integrated cubic B-spline (Valimaki &
    Huovilainen 2007; Valimaki, Pekonen & Nam 2012), for a step of +2 (same scale as the 2-point
    one). x = samples since the step, -2..2 (0 outside)."""
    if x >= 0.0:
        if x >= 2.0:
            return 0.0
        if x >= 1.0:
            u = 2.0 - x
            return -u * u * u * u * (1.0 / 12.0)                  # 2 * (I(x) - 1)
        x2 = x * x
        return -2.0 * (0.5 - (4.0 * x - 2.0 * x2 * x + 0.75 * x2 * x2) * (1.0 / 6.0))
    x = -x
    if x >= 2.0:
        return 0.0
    if x >= 1.0:
        u = 2.0 - x
        return u * u * u * u * (1.0 / 12.0)                        # 2 * I(-x)
    x2 = x * x
    return 2.0 * (0.5 - (4.0 * x - 2.0 * x2 * x + 0.75 * x2 * x2) * (1.0 / 6.0))


def blamp4_y(y):
    """v0.12: 4-point polyBLAMP residual (the B-spline BLEP integrated once more), for a
    slope change of +1 per sample; even in y = samples from the corner, 0..2."""
    if y >= 2.0:
        return 0.0
    if y >= 1.0:
        u = 2.0 - y
        return u * u * u * u * u * (1.0 / 120.0)
    y2 = y * y
    return 7.0 / 30.0 - 0.5 * y + y2 * (1.0 / 3.0) - y2 * y2 * (1.0 / 12.0) + y2 * y2 * y * (1.0 / 40.0)


# Slow random wander: one-pole low-passed uniform noise, scaled to about unit std.
DRIFT_G = 1.0 - math.exp(-TB / 0.25)
DRIFT_NORM = 1.0 / (math.sqrt(1.0 / 3.0) * math.sqrt(DRIFT_G / (2.0 - DRIFT_G)))
# WNDR (P5): slow random wander of F1-F3, same kind of smoothed noise as the pitch drift
WNDR_G = 1.0 - math.exp(-TB / 0.4)
WNDR_NORM = 1.0 / (math.sqrt(1.0 / 3.0) * math.sqrt(WNDR_G / (2.0 - WNDR_G)))

# ------------------------------------------------------------------ glottal source
GT_N = 256


def glottal_table(oq):
    """One open phase of the Rosenberg flow derivative, normalised so the closing
    peak is -1. Indexed by phase/oq; the glottis is closed (0) for phase >= oq.
    The closure is a step from -1 to 0, band-limited with polyBLEP at run time.
    Built when the voice's open quotient changes (note start), never per sample."""
    tp, tn = 0.72 * oq, 0.28 * oq
    scale = 2.0 * tn / math.pi
    tab = []
    for i in range(GT_N + 1):
        t = oq * i / GT_N
        if t < tp:
            v = 0.5 * math.pi / tp * math.sin(math.pi * t / tp)
        else:
            v = -math.pi / (2.0 * tn) * math.sin(math.pi * (t - tp) / (2.0 * tn))
        tab.append(v * scale)
    return tab


# ------------------------------------------------------------------ knobs
def knob_defaults():
    """Every knob is 0..1 like a Digitone knob (0..127), except QUAL (3/4/5).
    `_human` is a test switch (not a knob): 0 turns every random wobble off."""
    return dict(rate=0.5, size=0.5, brth=0.1, cons=0.5, air=AIR_DEF, type=TYPE_DEF,
                atk=0.15, glid=0.35, tail=0.45, hold=1.0,
                vib=0.25, vrat=0.45, vdly=0.35, scop=0.0,
                lang=0, velo=0.5, ptch=0.5,
                src=0.0, robo=0.0, tens=0.5, tilt=0.5, res=0.5, nasl=0.0, whsp=0.0, qual=4,
                pspr=0.2, fspr=0.2, tspr=0.15, vspr=0.3, age=0.0, drft=0.33, strk=0.0, slop=0.0,
                scan=0.0, vowl=0.5, loop=0.0, rand=0.0, fry=0.0, grwl=0.0, open=0.0, wndr=0.0,
                _human=1.0)


# ---- AIR = BRTH + WHSP in one knob (v0.15, owner 2026-12-10) ---------------------------
# Left half: clean to very breathy (the old BRTH range; the default sits where BRTH's did);
# right half: breathy to full whisper (the old WHSP). The engine keeps breath and whisper
# apart inside; AIR only sets both. Renders that set brth/whsp directly still work as before.
AIR_DEF = 6.0 / 127.0


def air_split(a):
    """AIR (0..1) -> (old BRTH knob, old WHSP knob)."""
    if a <= AIR_DEF:
        b = 0.1 * (a / AIR_DEF)
    elif a <= 0.5:
        b = 0.1 + 0.9 * (a - AIR_DEF) / (0.5 - AIR_DEF)
    else:
        b = 1.0
    return b, max(0.0, (a - 0.5) * 2.0)


def brth_to_air(b):
    """The AIR position that gives an old BRTH value (no whisper): for re-expressing sounds."""
    if b <= 0.1:
        return AIR_DEF * b / 0.1
    return AIR_DEF + (b - 0.1) / 0.9 * (0.5 - AIR_DEF)


# ---- TYPE: voice types (v0.15, owner's request 2026-12-10) ------------------------------
# One stepped knob on P1. It doesn't move the other knobs: it sets the singer they start
# from. Each type is a list of knob targets; with every knob at its default you hear the
# type, and turning a knob moves away from it by as much as it would from the defaults.
# At note start only (a ~40-entry table on the chip, a few adds per note).
# Targets are 0..1 knob positions (x 127 for the panel). Unlisted knobs keep defaults.
TYPE_DEF = 1
VOICE_TYPES = [
    ("DEEP", dict(size=0.36, tens=0.45, tilt=0.44, res=0.55, vib=0.22, vrat=0.38,
                  fry=0.12, air=0.035)),                  # a bass: bigger throat, darker, a little creak
    ("MALE", dict()),                                     # the defaults: a baritone
    ("FEM", dict(size=91 / 127, tens=0.52, tilt=0.53, vib=0.30, vrat=0.52,
                 air=0.09)),                              # a woman (GAD05 ratios), a touch breathier
    ("HIGH", dict(size=0.75, tens=0.58, tilt=0.56, res=0.56, vib=0.40, vrat=0.55,
                  vdly=0.25, air=0.07)),                  # a soprano: brighter, ringing, more vibrato
    ("CHLD", dict(size=1.0, tens=0.52, tilt=0.55, vib=0.08, vrat=0.50, drft=0.45,
                  slop=0.15, rate=0.55, air=0.11)),       # a child: small, little vibrato, less steady
    ("CHOR", dict(pspr=0.45, fspr=0.45, tspr=0.35, vspr=0.60, drft=0.45, vib=0.30,
                  atk=0.25, tail=0.55, wndr=0.25, air=0.09)),   # a section: every voice its own singer
]
TYPE_NAMES = [n for n, _ in VOICE_TYPES]

# HOLD is off the panel (v0.15, owner 2026-12-10): a note's length (the trig's LEN, or the
# key) ends the vowel. The model keeps `hold` only for its own timed renders with no note-off.

KNOB_DEF = knob_defaults()

# Knob curves widened after the owner's review (2026-12-10: RATE, BRTH, CONS, SCOP, TENS
# too subtle, RES a little). Each keeps its default's sound exactly; only the ends moved.
BRTH_MAX = 0.1 * 43.0                # breath amount at BRTH max (about 2 dB under the voice)


# ---- female and child voices (v0.12, 2026-12-10) ---------------------------------------
# Above noon, SIZE no longer scales every formant alike. Women's formants differ from
# men's by a ratio that depends on the vowel and the formant (open vowels' F1 rises most,
# back vowels' F2 least): GAD05 Table 5. The ratio is looked up per block from the current
# (male) F1/F2 in a small 2-D table (bilinear, 9 x 9), so glides, SCAN, VOWL and consonant
# loci all get it. SIZE reaches "woman" at FEM_KNOB, then scales on uniformly toward a
# child (max: about 1.14x a woman's formants, as Peterson & Barney's children vs women).
# A woman's voice also gets a slightly longer open phase, a little breath and somewhat
# wider formant bandwidths (higher pitch, shorter tract). Noon and below: as before.
_FEM_PTS = [(math.log2(m[0][0]), math.log2(m[1][0]), tuple(f / mm for mm, f in m))
            for m in _GAD05_MF.values()]
FEM_U = 2.0 ** (sum(math.log2(r) for p in _FEM_PTS for r in p[2]) / (3 * len(_FEM_PTS)))
FEM_X = math.log2(FEM_U) / (0.83 * 0.5)         # SIZE above noon (0..1) where "woman" sits
FEM_KNOB = 0.5 + 0.5 * FEM_X
FEM_OQ = 0.05                                   # longer open phase (women's voices)
FEM_BRTH = 0.03                                 # breath amount added
FEM_BW = 0.15                                   # wider formant bandwidths
_FG_N = 9
_FG_L1 = (math.log2(250.0), math.log2(850.0))
_FG_L2 = (math.log2(700.0), math.log2(2500.0))


def _fem_grid():
    """Ratio table on a log F1 x log F2 grid, inverse-distance (4th power) weighted from the ten
    GAD05 vowels (built once; in the DSP a 9 x 9 x 3 table, 243 floats)."""
    g = []
    for i in range(_FG_N):
        l1 = _FG_L1[0] + (_FG_L1[1] - _FG_L1[0]) * i / (_FG_N - 1)
        row = []
        for j in range(_FG_N):
            l2 = _FG_L2[0] + (_FG_L2[1] - _FG_L2[0]) * j / (_FG_N - 1)
            w = [1.0 / (((l1 - a) ** 2 * 4.0 + (l2 - b) ** 2) ** 2 + 1e-7) for a, b, _ in _FEM_PTS]
            row.append(tuple(sum(wi * p[2][k] for wi, p in zip(w, _FEM_PTS)) / sum(w) for k in range(3)))
        g.append(row)
    return g


FEM_GRID = _fem_grid()


def fem_ratio(f1, f2):
    """Women's/men's ratio (F1, F2, F3) for a male-space formant position: bilinear."""
    x = (math.log2(max(f1, 1.0)) - _FG_L1[0]) / (_FG_L1[1] - _FG_L1[0]) * (_FG_N - 1)
    y = (math.log2(max(f2, 1.0)) - _FG_L2[0]) / (_FG_L2[1] - _FG_L2[0]) * (_FG_N - 1)
    x = min(_FG_N - 1.0001, max(0.0, x))
    y = min(_FG_N - 1.0001, max(0.0, y))
    i, j = int(x), int(y)
    fx, fy = x - i, y - j
    a, b, c, e = FEM_GRID[i][j], FEM_GRID[i][j + 1], FEM_GRID[i + 1][j], FEM_GRID[i + 1][j + 1]
    return tuple((a[k] * (1 - fy) + b[k] * fy) * (1 - fx) + (c[k] * (1 - fy) + e[k] * fy) * fx
                 for k in range(3))


def size_fem(v):
    """SIZE knob -> how far toward a woman's formant pattern (0 at noon and below, 1 at
    FEM_KNOB and above)."""
    return 0.0 if v <= 0.5 else min(1.0, (v - 0.5) / (0.5 * FEM_X))


# ---- harmonic evening (v0.14, vowel evenness) -------------------------------------------
# A vowel is loud when a harmonic of the pitch lands on F1's peak and quieter when F1 sits
# between two (up to ~5 dB on low notes, ~10 dB on high ones, where harmonics are far
# apart). Per block: how much of F1's peak the harmonics catch, against what an evenly
# spread spectrum would; the shortfall (or surplus) is made up in gain: HARM_EVEN of it in
# dB, at most HARM_EVEN_MAX, smoothed over HARM_EVEN_TAU. F1 is taken as a Lorentzian near
# its peak and the source as falling 6 dB/oct; only harmonics within 2.5 spacings count.
# Measured on vowels only (in a consonant F1 means something else): a word-start consonant
# takes the gain its coming vowel will get, later consonants keep the last vowel's.
# (Moving F1 onto a harmonic, as singers do, was tried first and evened less: 2026-12-10,
# history/v0.14_261210/vox_ref_c_with_f1tune_trial.py.) 0 = off (as before).
HARM_EVEN = 0.8
HARM_EVEN_MAX = 8.0
HARM_EVEN_TAU = 0.03        # s
HARM_EVEN_G = 1.0 - math.exp(-TB / HARM_EVEN_TAU)

# ---- pitch range and high-note guard (v0.15, found in the 2026-12-10 audit) -------------
# The final pitch (note + bend/portamento + PTCH + scoop + vibrato) stays within notes 0..127:
# PTCH's +-64 semitones could otherwise ask for pitches the filters can't hold (they blew up).
F0_MIN = 440.0 * 2.0 ** ((0 - 69) / 12.0)
F0_MAX = 440.0 * 2.0 ** ((127 - 69) / 12.0)
# Very high notes (about C7-G#7) put the fundamental or its octave right on a narrow formant
# (F3 near 2.5 kHz): up to ~28 dB louder than a normal note (there since v0.11; the old
# extremes check never played that high). Above HG_F0, per block: the cascade's level (and
# the high band's) at f0 and 2 f0 (the source falls 6 dB/oct) is measured, and anything
# above the ceiling is taken off the output gain, smoothed like the harmonic evening. The
# ceiling eases in: HG_CEIL x (HG_F1 / f0)^3 below HG_F1, so there is no step between notes
# and nothing below ~G4 changes. Below HG_F0: one compare. 0 = off (as before).
HG_F0 = 350.0
HG_F1 = 1400.0   # below ~F6 the ceiling rises fast: the approved presets (up to C#6) are untouched
HG_CEIL = 8.0    # 18 dB over a flat response; worst note +46 -> +24 dB vs C4 (audit 2026-12-10)
# v0.16 (2026-12-11, C port work count): the guard was a third of a high voice's DSP work. Its
# two halves now look again only every HG_EVERY blocks, on different blocks (the noise half two
# blocks after the voiced half), and each voice slot on its own block of the four, so 16 voices
# never all do it in one frame. In between, the gains keep recovering toward the last answer;
# a note's first block always looks. 1 = every block.
# But a guard that waits misses fast moves: a full-depth PTCH LFO sweeping into the high notes
# overshot up to 5x (stress check). So each half also looks at once when the pitch or F1-F3 has
# moved by more than HG_MOVE since its last look (a few compares and multiplies a block):
# held notes and vibrato rest, sweeps and jumps are caught in the same block.
# v0.17 (2026-12-13, owner chose option B by ear, guard_rate_demo.py "B sounds the same"): on the
# DSP the guard was still the biggest part of a high breathy voice's control step, so the voiced
# half now looks every HG_EVERY = 8th block and the breath/whisper half every HG_EVERY_N = 16th
# (a note's first block and the HG_MOVE rule unchanged). Each voice slot takes its own block of
# max(HG_EVERY, HG_EVERY_N); the breath half's turn is HG_EVERY_N // 2 blocks after the slot's.
HG_EVERY = 8
HG_EVERY_N = 16
HG_MOVE = 0.03

# ---- note-start budget (v0.14, chord-start spike; docs/vox_load_estimate.md) ----------
# A note start costs several blocks' worth of control work (knobs -> singer, syllable
# fetch from DDR, segments, coefficients). Sixteen in one frame would overrun it, so at
# most START_PER_FRAME voices are set up per frame; the rest start one to three frames
# (0.67-2 ms) later, in voice order. None = no limit (the sound before this rule).
START_PER_FRAME = 4

# ---- hidden pitch target (v0.14, owner's choice 2026-12-10) ---------------------------
# PTCH is on no page: it exists only as an LFO (or other modulator) destination, so an
# LFO can bend VOX's pitch like any machine's tune knob. Centre = no change; one knob
# step (1/127) = one semitone, as a tune knob. Read every frame, not smoothed.
PTCH_ST = 127.0

# ---- note-off and voice reuse (v0.13) --------------------------------------------------
# The DSP frame carries a per-voice note-off mask (docs/findings.md Q3). The final vowel
# now sings until the note-off (or for HOLD, if HOLD is under max and shorter), then the
# word's last consonants play and TAIL fades. HOLD's default is max ("until released").
# In this model a note without a note-off time and without an explicit HOLD sings its
# vowel for LEGACY_HOLD (v0.12's default), so every older test sound is unchanged.
LEGACY_HOLD = 0.55
MIN_HELD = 0.05            # a vowel released early still sounds at least this long (s)
# The voice allocator hands each note the next voice, so a note can land on a voice still
# fading. That voice is faded out over STEAL_BLOCKS blocks (2.7 ms), then the new note
# starts: no click, no second voice rendered at once.
STEAL_BLOCKS = 4

# ---- velocity (v0.12) ------------------------------------------------------------------
# Velocity (0..1 = MIDI 0..127) per note: harder = louder, brighter, more pressed, stronger
# consonants. VELO sets how much (0 = ignored, noon = as below, max = double). At velocity
# VEL_REF (100, the Elektron default) nothing changes. Whether the DSP sees velocity is
# still to be checked on the instrument (frame census).
VEL_REF = 100.0 / 127.0
VEL_DB = 24.0           # dB per unit velocity: 127 = +5 dB, 64 = -6.8 dB, 1 = -18.6 dB
VEL_TILT_OCT = 1.5      # TILT corner moves this many octaves per unit velocity
VEL_OQ = 0.12           # open phase shortens (pressed) as velocity rises
VEL_CONS = 0.6          # consonant strength follows


def brth_amount(v):
    """BRTH knob -> breath amount. Up to the default 0.1: as before (amount = knob);
    above: even dB steps up to BRTH_MAX (was 1.0, about 15 dB under the voice)."""
    if v <= 0.1:
        return v
    return 0.1 * 43.0 ** ((min(v, 1.0) - 0.1) / 0.9)


def res_bw(v):
    """RES knob -> bandwidth multiplier. Noon = 1; 0 = 2.5x wider; max = 1/4 the width
    (was 2x and 1/3)."""
    return 2.5 ** ((0.5 - v) * 2.0) if v <= 0.5 else 4.0 ** (1.0 - 2.0 * v)


def cons_amount(v):
    """CONS knob -> consonant strength. 0 = vowels only, noon = 1, max = 4 (+12 dB; was 2)."""
    return (2.0 * v) ** 2 if v <= 0.5 else 1.0 + 6.0 * (v - 0.5)


def derived(k):
    """Turn 0..1 knobs into physical values (proposed mappings, see spec)."""
    d = {}
    d["ratef"] = 4.0 ** ((0.5 - k["rate"]) * 2.0)            # 4x slower .. 4x faster
    d["size"] = 2.0 ** ((k["size"] - 0.5) * 0.83)              # 0.75x .. 1.33x formants
    d["fem"] = size_fem(k["size"])                            # v0.12: woman's pattern
    d["velo"] = 2.0 * k["velo"]                               # velocity depth, 1 at noon
    d["cons"] = cons_amount(k["cons"])                        # consonant level, 1.0 at noon
    d["atk"] = 0.002 * 1000.0 ** k["atk"]                     # 2 ms .. 2 s
    d["glid"] = 0.02 * 50.0 ** k["glid"]                      # 20 ms .. 1 s
    d["tail"] = 0.02 * 200.0 ** k["tail"]                     # 20 ms .. 4 s
    d["hold"] = math.inf if k["hold"] >= 1.0 else 0.05 * 120.0 ** k["hold"]   # 50 ms .. 6 s, max = forever
    d["vib"] = 100.0 * k["vib"]                               # cents
    d["vrat"] = 2.0 + 7.0 * k["vrat"]                         # Hz
    d["vdly"] = 1.5 * k["vdly"]                               # s
    d["scop"] = 7.0 * k["scop"]                               # semitones below (up to a fifth)
    d["scop_t"] = 0.06 + 0.14 * k["scop"]                     # slide time 60 .. 200 ms
    d["src"] = k["src"]
    d["bwmul"] = 2.0 ** ((0.5 - k["tens"]) * 2.5)             # tense = narrow peaks (2.4x .. 0.42x)
    d["oq"] = 0.6 - 0.5 * (k["tens"] - 0.5)                   # tense = shorter open phase (0.85 .. 0.35)
    d["tiltfc"] = 200.0 * 60.0 ** k["tilt"]                   # 200 Hz .. 12 kHz
    # RES: formant bandwidths only (TENS also changes the glottal pulse). Noon = no change;
    # 0 = 2.5x wider (soft, muffled peaks), max = 1/4 the width (sharp, ringing peaks).
    d["resbw"] = res_bw(k["res"])
    d["resgain"] = d["resbw"] ** RES_LOUDNESS                  # keeps loudness about even
    # NASL: nasal colour on every vowel (Klatt-style nasal pole + zero, and a wider,
    # slightly higher F1). 0 = off: the nasal stage is skipped entirely (no cost).
    d["nasl"] = k["nasl"]
    d["naslgain"] = 1.0 + NASAL_MAKEUP * min(1.0, 3.0 * k["nasl"])   # loudness makeup
    d["whsp"] = k["whsp"]
    d["brth"] = brth_amount(k["brth"])
    d["nres"] = int(min(5, max(3, k["qual"])))
    d["human"] = max(0.0, 1.0 - k["robo"]) * k["_human"]      # ROBO removes the wobble
    # ROBO also pulls the pitch onto exact semitones (full snap at max) and makes the
    # formants move in held steps instead of smoothly (step length grows with ROBO).
    d["robo"] = k["robo"]
    d["robo_hold"] = 1 + int(ROBO_STEP_BLOCKS * k["robo"] ** 2 + 0.5) if k["robo"] > 0.0 else 0
    # P4 ENSEMBLE: how far each voice may differ from the "average singer"
    d["pspr"] = 30.0 * k["pspr"]                              # +- cents of fixed detune
    d["fspr"] = 0.12 * k["fspr"]                              # +- octaves of tract size (~ +-8.7 %)
    d["tspr"] = 0.08 * k["tspr"]                              # 0..80 ms late start
    d["tspr_rate"] = 0.15 * k["tspr"]                         # +-15 % syllable timing
    d["vspr"] = k["vspr"]                                     # vibrato rate/depth/phase spread
    a = k["age"]                                              # older singer
    d["age"] = a
    d["drift_cents"] = 15.0 * k["drft"]                       # slow pitch wander, ~1 std
    # STRK (2026-12-10): throat size follows the note, like basses vs sopranos. At max,
    # formants move 0.35 octave per 2 octaves of pitch from C4 (clamped +-0.4 octave).
    d["strk"] = 0.35 * k["strk"]
    # SLOP (2026-12-10): each note lands off pitch (up to +-60 cents, random per voice)
    # and settles in 60-300 ms, keeping a small leftover error (up to +-8 cents).
    d["slop_c"] = 60.0 * k["slop"]
    d["slop_t"] = 0.06 + 0.24 * k["slop"]
    d["slop_res"] = 8.0 * k["slop"]
    # P5 MOTION (SCAN and VOWL are read live each block, so LFOs can move them)
    d["loop"] = math.inf if k["loop"] <= 0.0 else 2.0 * 0.04 ** k["loop"]   # off, 2 s .. 80 ms
    d["rand"] = 31.0 * k["rand"]                              # slots above SYL a note may pick
    d["fry"] = k["fry"]
    d["grwl"] = k["grwl"]
    # OPEN (2026-12-10): each note starts leaning toward "oo" (closed, dark) and opens to
    # its own vowel: lean up to 80 %, opening time constant 80 .. 600 ms (both grow with
    # OPEN; mostly open after three time constants).
    d["open_a"] = 0.8 * min(1.0, 2.0 * k["open"])
    d["open_t"] = 0.08 + 0.52 * k["open"]
    # WNDR (2026-12-10): F1-F3 each wander slowly and randomly, up to ~+-8 % (1 std)
    d["wndr"] = 0.115 * k["wndr"]
    # LANG (P1): an accent, applied to the phonemes at note start
    d["lang"] = LANGS[int(min(len(LANGS) - 1, max(0, k["lang"])))]
    acc = ACCENTS[d["lang"]]
    d["asp"], d["u_dur"], d["u_mix"] = acc["asp"], acc["u_dur"], acc["u_mix"]
    return d


def held_vowel(sylls):
    """Formants of the vowel an (accented) entry ends on (what SCAN morphs between)."""
    last = None
    for t in [t for s in sylls for t in s]:
        b = split_token(t)[0]
        if is_vowel(b):
            last = b
    if last is None:
        return SCHWA
    if last in DIPHTHONGS:
        last = DIPHTHONGS[last][1]
    return vowel_formants(last)


# Live knobs: read every block (the hardware sends knob and LFO values every frame) and
# smoothed, so a knob turned in 128 steps, or an LFO, never clicks. Each entry recomputes
# what derived() and singer() made of that knob at note start, with the same formula, so
# a knob that doesn't move leaves the sound exactly as before. The other knobs are read
# once, at note start. Per block only: no per-sample cost.
SMOOTH_G = 1.0 - math.exp(-TB / SMOOTH_TAU)


def _live_res(d, v):
    d["resbw"] = res_bw(v)
    d["resgain"] = d["resbw"] ** RES_LOUDNESS


LIVE = {
    "size": lambda d, v: (d.__setitem__("size", 2.0 ** ((v - 0.5) * 0.83)),
                          d.__setitem__("fem", size_fem(v))),
    "brth": lambda d, v: d.__setitem__("brth", min(BRTH_MAX, brth_amount(v) + 0.25 * d["age"])),
    "tilt": lambda d, v: d.__setitem__("tiltfc", 200.0 * 60.0 ** v),
    "whsp": lambda d, v: d.__setitem__("whsp", v),
    "src": lambda d, v: d.__setitem__("src", v),
    "res": _live_res,
    "vib": lambda d, v: d.__setitem__("vib", 100.0 * v * d["vib_mul"] + 20.0 * d["age"]),
    "vrat": lambda d, v: d.__setitem__("vrat", (2.0 + 7.0 * v) * d["vrat_mul"]),
    "scan": None,                                         # read through self.scan_now
    "vowl": None,                                         # read through self.vowl_now
}


def solo_gain(sylls):
    """A slot made only of consonants (HUMS "MMM", AIR "HHH", BEAT "KICK") is lifted by
    its loudest consonant's SOLO_DB makeup; any slot with a vowel gets 1.0. Worked out
    with the per-bank table, so a note start only reads it."""
    if not SOLO_ON:
        return 1.0
    bases = [split_token(t)[0] for s in sylls for t in s]
    if not bases or any(is_vowel(b) for b in bases):
        return 1.0
    db = min((SOLO_DB[b] for b in bases if b in SOLO_DB), default=0.0)   # loudest one sets it
    return 10.0 ** (db / 20.0)


def vowel_gain(f1, f2):
    """Even out vowel loudness: closed vowels (low F1, e.g. 'ee', 'oo') come out quieter
    than open ones through the cascade. Per block in the DSP (a short polynomial in
    log2 F1, log2 F2); its result rides on the output gain that already glides per sample."""
    if LOUDNESS_EVEN == 0.0:
        return 1.0
    db = -LOUDNESS_EVEN * (LOUD_F1 * math.log2(f1 / 500.0) + LOUD_F2 * math.log2(f2 / 1500.0))
    return 10.0 ** (max(-8.0, min(8.0, db)) / 20.0)


def singer(d, rnd):
    """Note start: draw this voice's own 'singer' and fold it into d (a copy).
    rnd() returns uniform -1..1. Runs once per note; nothing here touches samples."""
    d = dict(d)
    a = d["age"]
    d["f0_cents"] = d["pspr"] * rnd() - 15.0 * a              # AGE sings a little flat
    tract = d["fspr"] * rnd()
    d["fmul"] = tuple(2.0 ** (tract + 0.33 * d["fspr"] * rnd()) for _ in range(3))
    d["delay"] = d["tspr"] * 0.5 * (1.0 + rnd())
    d["ratef"] *= 1.0 + d["tspr_rate"] * rnd()
    v = d["vspr"]
    d["vrat_mul"] = (1.0 + 0.2 * v * rnd()) * (1.0 - 0.3 * a)  # AGE: slower ...
    d["vrat"] *= d["vrat_mul"]
    d["vib_mul"] = 1.0 + 0.4 * v * rnd()
    d["vib"] = d["vib"] * d["vib_mul"] + 20.0 * a             # ... and wider vibrato
    d["vphase0"] = 0.5 * v * rnd()
    d["jit_mul"] = 1.0 + 3.0 * a                              # AGE: rougher
    d["shim_mul"] = 1.0 + 2.0 * a
    d["brth"] = min(BRTH_MAX, d["brth"] + 0.25 * a)           # AGE: breathier
    d["bwmul"] *= 1.0 + 0.5 * a                               # AGE: softer formants
    return d


# ------------------------------------------------------------------ syllable -> segments
class Seg:
    __slots__ = ("dur", "f", "trans", "voice", "asp", "fric", "trill", "atrans", "label", "vowel", "bw")

    def __init__(self, dur, f, trans, voice=0.0, asp=0.0, fric=None, trill=False,
                 atrans=0.004, label="", vowel=False, bw=None):
        self.dur, self.f, self.trans = dur, f, trans
        self.bw = bw                    # B1..B3 (Hz) for a consonant; None = the vowel values
        self.voice, self.asp, self.fric, self.trill = voice, asp, fric, trill
        self.atrans, self.label, self.vowel = atrans, label, vowel

    def __repr__(self):
        f = "-" if self.f is None else "/".join(str(int(x)) for x in self.f)
        return f"<{self.label} {self.dur*1000:.0f}ms F={f} tau={self.trans*1000:.0f}ms>"


SCHWA = (500.0, 1500.0, 2500.0)
VOWL_DARK = vowel_formants("u")      # VOWL fully left: everything leans to "oo"
VOWL_BRIGHT = vowel_formants("i")    # VOWL fully right: everything leans to "ee"


def _mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def build_segments(ipa, stress, d):
    """Turn one bank entry ('a . u', 'SS'), or an accented one (a list of syllables,
    each a list of tokens, from accents.apply_accent), into a list of timed segments.

    Returns (segs, fade_index): the fade (TAIL) starts when segment fade_index begins.
    """
    if isinstance(ipa, str):
        sylls = [tokenize(s.strip()) for s in ipa.split(".")]
    else:
        sylls = ipa
    stress = (stress + "S" * len(sylls))[:len(sylls)]
    rf, cons = d["ratef"], d["cons"]
    u_dur, u_mix, asp_mul = d.get("u_dur", 0.12), d.get("u_mix", 0.25), d.get("asp", 1.0)

    toks = [(t, si) for si, s in enumerate(sylls) for t in s]
    bases = [split_token(t)[0] for t, _ in toks]
    # Each consonant's neighbour vowel: the next one, or (word-final) the previous one.
    nxt, prv = [None] * len(toks), [None] * len(toks)
    last = None
    for i in range(len(toks) - 1, -1, -1):
        if is_vowel(bases[i]):
            last = bases[i]
        nxt[i] = last
    last = None
    for i in range(len(toks)):
        prv[i] = last
        if is_vowel(bases[i]):
            last = bases[i]
    final_v = max([i for i, b in enumerate(bases) if is_vowel(b)], default=None)

    def vf(b):
        if b is None:
            return SCHWA
        if b in DIPHTHONGS:
            return vowel_formants(DIPHTHONGS[b][0])
        return vowel_formants(b)

    segs = []
    prev_kind = None                                   # "vowel", a consonant kind, or None
    for i, (tok, si) in enumerate(toks):
        b, soft, long_, nasal = split_token(tok)
        lng = 1.8 if long_ else 1.0
        if is_vowel(b):
            unstressed = stress[si] == "U"
            whisper = b.endswith(DEVOICED)                    # e.g. Japanese final "su"
            parts = list(DIPHTHONGS[b]) if b in DIPHTHONGS else [b]
            for pi, pv in enumerate(parts):
                f = vowel_formants(pv)
                if unstressed and u_mix > 0.0:
                    f = _mix(f, SCHWA, u_mix)
                if nasal:
                    f = (f[0] + 60.0, f[1], f[2])
                if prev_kind == "vowel" or pi > 0:
                    trans = d["glid"]
                elif prev_kind is None:
                    trans = 0.02
                else:
                    trans = RELEASE_TAU.get(prev_kind, 0.02) * rf
                last_part = pi == len(parts) - 1
                if i == final_v and last_part:
                    dur = d["hold"]
                elif whisper:
                    dur = 0.07 * rf * lng
                elif len(parts) > 1 and not last_part:
                    dur = 0.15 * rf * lng
                else:
                    dur = (u_dur if unstressed else 0.2) * rf * lng
                if whisper:
                    segs.append(Seg(dur, f, trans, voice=0.0, asp=0.45, label=pv, vowel=True))
                else:
                    segs.append(Seg(dur, f, trans, voice=0.8 if nasal else 1.0, label=pv, vowel=True))
                prev_kind = "vowel"
            continue

        if cons <= 0.0:
            continue                                   # CONS at 0: vowels only
        c = CONSONANTS[b]
        kind = c["kind"]
        n_before = len(segs)
        dscale = (0.5 + 0.5 * min(cons, 3.0)) * rf * lng       # up to 2x longer
        neighbour = vf(nxt[i] if nxt[i] is not None else prv[i])
        f = c["f"]
        if f is not None and b in PLACE:               # coarticulation (locus idea)
            k = LOCUS_K[PLACE[b]]
            f = (f[0], f[1] + k * (neighbour[1] - f[1]), f[2] + 0.5 * k * (neighbour[2] - f[2]))
        if soft and f is not None:
            f = (f[0], SOFT_F2, f[2])
        vnext = vf(nxt[i])
        fr = c["fric"]
        fric = None if fr is None else (fr[0], fr[1], min(4.0, fr[2] * cons))
        cv = min(1.0, c["voice"] * (0.5 + 0.5 * cons))
        close = 0.012 * rf                             # formants into a consonant

        if kind in ("nasal", "liquid", "glide"):
            segs.append(Seg(c["ms"] / 1000 * dscale, f, close, voice=cv, label=b))
        elif kind == "fric":
            segs.append(Seg(c["ms"] / 1000 * dscale, f, close, voice=cv, fric=fric, label=b))
        elif kind == "h":
            segs.append(Seg(c["ms"] / 1000 * dscale, vnext, 0.01, asp=min(2.0, 0.6 * cons), label=b))
        elif kind in ("plos", "affr"):
            locus = f if f is not None else (segs[-1].f if segs else vnext)
            segs.append(Seg(c["ms"] / 1000 * dscale, locus, close, voice=cv, label=b + "-closure"))
            if fric is not None:
                if kind == "affr":
                    segs.append(Seg(c["rel"] / 1000 * dscale, locus, 0.01, fric=fric,
                                    voice=cv, atrans=0.002, label=b + "-release"))
                else:
                    segs.append(Seg(0.008, locus, 0.01, fric=fric, atrans=0.001, label=b + "-burst"))
                    if c.get("vot", 0) > 0:
                        segs.append(Seg(c["vot"] * asp_mul / 1000 * dscale, vnext, RELEASE_TAU["plos"] * rf,
                                        asp=min(2.0, 0.5 * cons), label=b + "-asp"))
        elif kind == "trill":
            segs.append(Seg(c["ms"] / 1000 * dscale, f, close, voice=cv, trill=True, label=b))
        if c.get("bw") is not None:                   # Klatt 1980 bandwidths for this consonant
            for sg in segs[n_before:]:
                if sg.label in (b, b + "-closure", b + "-release", b + "-burst"):
                    sg.bw = c["bw"]
        if soft:
            segs.append(Seg(0.025 * rf, (270.0, 2250.0, 3000.0), 0.01, voice=0.7, label="ʲ"))
        prev_kind = kind

    if not segs:                                       # e.g. CONS = 0 on a consonant-only entry
        segs.append(Seg(d["hold"], SCHWA, 0.02, voice=0.0, label="silence"))
    lastf = next((s.f for s in reversed(segs) if s.f is not None), SCHWA)
    tail_voice = segs[-1].voice if segs[-1].fric is None else 0.0
    segs.append(Seg(math.inf, lastf, 0.03, voice=tail_voice, label="sustain"))
    return segs, len(segs) - 1


# ------------------------------------------------------------------ per-bank tables
# Built once per BANK + LANG pair, shared by every voice (on the chip: rebuilt when BANK
# or LANG changes, outside the audio frame), so a chord's note starts only look things
# up: no accent rules run per note. Each holds the 32 slots with the accent applied, and
# the SCAN table (each slot's held vowel).
_BANK_TABLES = {}
BANK_TABLE_BUILDS = [0]                                   # counter, for the checks


def bank_table(bank, lang):
    key = (bank, lang)
    t = _BANK_TABLES.get(key)
    if t is None:
        slots = [apply_accent(*entry(bank, s)[2:], lang) for s in range(1, 33)]
        t = (slots, [held_vowel(ipa) for ipa, _ in slots], [solo_gain(ipa) for ipa, _ in slots])
        _BANK_TABLES[key] = t
        BANK_TABLE_BUILDS[0] += 1
    return t


# ------------------------------------------------------------------ the voice
class Voice:
    def __init__(self, ipa, stress, note, knobs, seed=0x1234567, bank=None, syl=None, lfo=None,
                 vel=None, off=None, steal=None, pitch=None, slot=0):
        """Give either ipa+stress, or bank+syl (needed for RAND and SCAN).
        lfo: {knob: (rate_hz, depth)} sine LFOs for scan, vowl, size, brth (demo stand-in
        for the Digitone's own LFOs).
        off: note-off time in s after the note-on (None = none; note_off() also works).
        steal: time in s after the note-on when this voice is handed to a new note.
        pitch: [(t_s, note), ...] the frame's note word over time (pitch bend and
        portamento, both folded in by the ColdFire; v0.14), straight lines between.
        slot: the voice slot (0..15) playing the note; picks which block of HG_EVERY the
        high-note guard looks on (v0.16)."""
        self.k = dict(knob_defaults(), **knobs)
        # v0.15: AIR sets breath and whisper, unless a render sets those two directly
        self.air_mode = not any(n in knobs or n in (lfo or {}) for n in ("brth", "whsp"))
        self.toff = {}                                       # v0.15: TYPE's offsets
        for name, tgt in VOICE_TYPES[int(self.k["type"])][1].items():
            if name == "air" and not self.air_mode:
                continue
            self.toff[name] = tgt - KNOB_DEF[name]
            self.k[name] = min(1.0, max(0.0, self.k[name] + self.toff[name]))
        if self.air_mode:
            self.k["brth"], self.k["whsp"] = air_split(self.k["air"])
        if off is None and "hold" not in knobs:
            self.k["hold"] = LEGACY_HOLD                     # model only: no note-off given
        self.off, self.steal = off, steal
        self.released, self.rel_si, self.rel_st = False, None, 0.0
        self.age = 0                                         # blocks since the note-on
        self.note0, self.pitch, self.pbend = note, pitch, 0.0  # v0.14: live note word
        self.steal_left = None
        self.noise = seed & 0xFFFFFFFF or 1
        self.cnoise = (seed * 0x2545F491) & 0xFFFFFFFF or 7  # control-rate random
        self.d = singer(derived(self.k), self._crand)        # this voice's own singer
        d0 = self.d                                          # v0.12, note start only:
        fem0 = d0["fem"]
        if fem0 > 0.0:                                       # a woman's (or child's) source
            d0["oq"] = min(0.9, d0["oq"] + FEM_OQ * fem0)
            d0["brth"] = min(BRTH_MAX, d0["brth"] + FEM_BRTH * fem0)
        dv = d0["velo"] * ((VEL_REF if vel is None else vel) - VEL_REF)
        d0["vel_gain"], d0["vel_tilt"] = 1.0, 1.0
        if dv != 0.0:                                        # velocity
            d0["vel_gain"] = 10.0 ** (VEL_DB * dv / 20.0)
            d0["vel_tilt"] = 2.0 ** (VEL_TILT_OCT * dv)
            d0["oq"] = min(0.9, max(0.3, d0["oq"] - VEL_OQ * dv))
            d0["cons"] *= max(0.0, 1.0 + VEL_CONS * dv)
        self.lfo = lfo or {}
        self.scan_tab = None
        self.syl = syl
        if bank is not None:
            if self.d["rand"] > 0.0:                         # RAND: pick a nearby slot
                off = int((self._crand() + 1.0) * 0.5 * self.d["rand"] + 0.5)
                self.syl = (syl - 1 + off) % 32 + 1
            slots, self.scan_tab, gains = bank_table(bank, self.d["lang"])   # lookups only
            ipa, stress = slots[self.syl - 1]
            self.sg = gains[self.syl - 1]
        elif isinstance(ipa, str):                           # ipa given directly: accent it here
            ipa, stress = apply_accent(ipa, stress, self.d["lang"])
        if bank is None:
            self.sg = solo_gain(ipa if not isinstance(ipa, str) else [tokenize(ipa)])
        self.sg *= self.d["vel_gain"]                        # velocity loudness (per note)
        self.segs, self.fade_index = build_segments(ipa, stress, self.d)
        self.held = max([i for i, s in enumerate(self.segs) if s.vowel], default=None)
        self.hold_si = self.held if self.held is not None else (
            0 if self.segs[0].label == "silence" else None)  # the segment HOLD / note-off ends
        self.loop_t, self.loops = 0.0, 0
        self.odd = False                                     # GRWL: alternate periods
        self.robo_count = 0
        self.og = None                                        # last block's output gain                                  # ROBO: blocks until the next formant step
        self.rough = 1.0
        self.scan_now = self.k["scan"]
        self.vowl_now = self.k["vowl"]
        self.sm = {name: self.k[name] for name in LIVE}      # smoothed live knob values
        self.f0 = 440.0 * 2.0 ** ((note - 69) / 12.0)        # once per note
        # STRK, SLOP, WNDR draw from their own random stream, so the older knobs' random
        # draws (and every sound with these four at 0) stay exactly as before.
        x = (seed ^ 0x5BD1E995) & 0xFFFFFFFF                # scramble the seed (murmur3
        x = ((x ^ (x >> 16)) * 0x85EBCA6B) & 0xFFFFFFFF      # finaliser), so nearby seeds
        x = ((x ^ (x >> 13)) * 0xC2B2AE35) & 0xFFFFFFFF      # give unrelated draws
        self.xnoise = (x ^ (x >> 16)) or 13
        oct_ = max(-0.4, min(0.4, self.d["strk"] * (note - 60) / 24.0))
        self.d["strk_mul"] = 2.0 ** oct_                     # once per note
        self.slop0 = self.d["slop_c"] * self._xrand()        # SLOP: starting error, cents
        self.slop_res = self.d["slop_res"] * self._xrand()   #       and what stays
        w0 = 1.0 / (WNDR_NORM * math.sqrt(1.0 / 3.0))        # WNDR: start mid-wander
        self.wnd = [w0 * self._xrand() for _ in range(3)]
        self.f0 *= ctl_exp(self.d["f0_cents"] / 1200.0 * LN2)
        self.f0_now = self.f0
        self.heg, self.he_first = 1.0, True                  # v0.14: harmonic evening gain
        self.hg = None                                       # v0.15: high-note guard gain
        self.ng = None                                       # v0.15: its noise half
        self.hg_n, self.hg_phase = 0, slot % max(1, HG_EVERY, HG_EVERY_N)    # v0.16/v0.17: this slot's block of the cycle
        self.hg_want = self.ng_want = 1.0
        self.hg_ref = self.ng_ref = None                         # pitch, F1-F3 at the last look
        self.delay = int(self.d["delay"] / TB)               # TSPR: blocks of silence first
        self.si, self.st, self.t = 0, 0.0, 0.0
        self.phase = 0.0
        self.vphase = self.d["vphase0"]
        self.trill_phase = 0.0
        self.drift = [0.0, 0.0, 0.0]                          # pitch, vib rate, vib depth
        self.jf, self.sf, self.wprev = 1.0, 1.0, 0.0          # jitter/shimmer factors
        self.tilt_y = 0.0
        self.hbs = [0.0, 0.0, 0.0, 0.0]                       # high band state
        self.hbg = None                                       # high band level, last block
        self.env = 0.0
        self.vamp = 1.0                                       # vibrato loudness coupling
        self.fading = False
        self.done = False
        self.env_top = None                 # envelope when the fade began (exit thresholds)
        # v0.12: on very high notes the closing slope (0.28 x open phase) must last at least
        # GT_MIN_FALL samples, or it aliases; so the open phase gets a floor there (only
        # above about E6 at default TENS; high voices do open longer in head voice).
        f0n = 440.0 * 2.0 ** ((note - 69) / 12.0)
        self.d["oq"] = min(0.9, max(self.d["oq"], GT_MIN_FALL * f0n / (0.28 * SR)))
        self.gtab = glottal_table(self.d["oq"])
        self.gslope = (self.gtab[1] - self.gtab[0]) * GT_N / self.d["oq"]   # per unit phase
        # v0.12: at the flow peak (phase 0.72 x oq) the opening and closing curves meet with
        # different slopes; that corner gets a polyBLAMP too (slope jump, per unit phase).
        oq_ = self.d["oq"]
        tp_, tn_ = 0.72 * oq_, 0.28 * oq_
        self.gtp = tp_
        self.gkink = (-(math.pi ** 2) / (4.0 * tn_ * tn_) + 0.5 * math.pi ** 2 / (tp_ * tp_)) * (2.0 * tn_ / math.pi)
        first = next((s.f for s in self.segs if s.f is not None), SCHWA)
        self.F = list(first)
        self.B = list(BW[:3])                                # B1..B3 now (consonants change them)
        fv = next((s.f for s in self.segs if s.vowel), None)
        self.vg = vowel_gain(fv[0], fv[1]) if fv is not None else 1.0   # LOUDNESS_EVEN
        firstb = next((s for s in self.segs if s.f is not None), None)
        if firstb is not None and firstb.bw is not None:
            self.B = list(firstb.bw)
        self.vibn = 0.0
        self.amp = [0.0, 0.0, 0.0]                           # voice, asp, fric
        self.fric_f = (4000.0, 2000.0)
        n = self.d["nres"]
        self.coef = [c[:3] for c in self._all_coefs()]
        self.he_v0 = None
        if fv is not None:                                   # the first vowel's F1, as the
            f1v = fv[0] * self.d["size"] * self.d["strk_mul"]   # block's F1 rule makes it
            self.he_v0 = (max(f1v, 1.15 * self.f0), BW[0] * self._b1mul)
        self.ys = [[0.0, 0.0] for _ in range(n)]
        self.fx = [0.0, 0.0]
        self.fy = [0.0, 0.0]
        self.fcoef = self._fric_coefs()
        hf = HB_F * self.d["size"] * self.d["strk_mul"]      # high band, fixed per note
        hpa, hpb, hpc_, hr = reso_coefs(hf, HB_BW)
        self.hbc = ((1.0 - hr * hr) * 0.5, hpb, hpc_)
        self.hb_f = hf
        # NASL: nasal pole + zero, fixed per note (scaled with this singer's SIZE)
        self.nasal = None
        if self.d["nasl"] > 0.0:
            sz = self.d["size"]
            pa, pb, pc, _ = reso_coefs(NASAL_POLE * sz, NASAL_POLE_BW)
            za, zb, zc = anti_coefs((NASAL_POLE + NASAL_ZERO_SHIFT * self.d["nasl"]) * sz, NASAL_POLE_BW)
            self.nasal = (pa, pb, pc, za, zb, zc)
            self.nst = [0.0, 0.0, 0.0, 0.0]                  # zero x1, x2; pole y1, y2

    def _xrand(self):
        x = self.xnoise
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.xnoise = x
        return x * (1.0 / 2147483648.0) - 1.0

    def _open_lean(self):
        """OPEN: how far this block's formants lean toward 'oo' (0 = not at all)."""
        a = self.d["open_a"]
        return a * ctl_exp(-self.t / self.d["open_t"]) if a else 0.0

    def _crand(self):
        x = self.cnoise
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.cnoise = x
        return x * (1.0 / 2147483648.0) - 1.0

    # -- per block
    def _formants_hz(self, pitch_rules=True):
        """Current F1..F5 after SIZE, singer's formant tuning and vibrato coupling."""
        d = self.d
        s = d["size"] * d["strk_mul"]                         # SIZE, and STRK per note
        f1, f2, f3 = self.F[0] * s, self.F[1] * s, self.F[2] * s
        v = self.vowl_now - 0.5                               # VOWL: centre = no change
        if v != 0.0:
            tgt = VOWL_DARK if v < 0.0 else VOWL_BRIGHT
            a = 2.0 * abs(v)
            f1 += a * (tgt[0] * s - f1)
            f2 += a * (tgt[1] * s - f2)
            f3 += a * (tgt[2] * s - f3)
        a = self._open_lean()                                 # OPEN: closed at note start
        if a:
            f1 += a * (VOWL_DARK[0] * s - f1)
            f2 += a * (VOWL_DARK[1] * s - f2)
            f3 += a * (VOWL_DARK[2] * s - f3)
        if d["wndr"]:                                         # WNDR: slow random wander
            g = d["wndr"] * d["human"] * WNDR_NORM * LN2
            f1 *= ctl_exp(g * self.wnd[0])
            f2 *= ctl_exp(g * self.wnd[1])
            f3 *= ctl_exp(g * self.wnd[2])
        fem = d["fem"]
        if fem > 0.0:                                         # v0.12: woman's / child's pattern
            r = fem_ratio(f1 / s, f2 / s)
            f1 *= (r[0] / FEM_U) ** fem                       # (a small power table in the DSP)
            f2 *= (r[1] / FEM_U) ** fem
            f3 *= (r[2] / FEM_U) ** fem
        f0 = self.f0_now
        # High notes: vowels converge toward neutral, and F1 never sits below the pitch.
        m = min(0.6, max(0.0, (f0 - 350.0) * (1.0 / 700.0)))
        vz = 1.0 - d["whsp"] if pitch_rules else 0.0          # v0.15: a whisper has no pitch,
        if vz < 1.0:                                          # so these two pitch rules fade out
            m *= vz                                           # with it (they made a high-note
            f1 = f1 + vz * max(0.0, 1.15 * f0 - f1)           # whisper ring at F1 ~ f0)
        if m > 0.0:
            f2 += m * (1500.0 * s - f2)
        if vz == 1.0:
            f1 = max(f1, 1.15 * f0)
        vc = 1.0 + VIB_FORMANT_COUPLING * self.vibn
        m1, m2, m3 = d["fmul"]                                # FSPR: this singer's tract
        f1 += NASAL_F1_UP * d["nasl"] * s                    # NASL: F1 a little higher
        return (f1 * vc * m1, f2 * vc * m2, f3 * m3, F4 * s * m3, F5 * s * m3)

    def cascade_level(self, coefs, f):
        """|H(f)| of the formant cascade (model helper; on the chip ~10 instructions a formant)."""
        w = 2.0 * math.pi * f / SR
        cw, sw, c2, s2 = math.cos(w), math.sin(w), math.cos(2 * w), math.sin(2 * w)
        mag = 1.0
        for a, b, c in coefs:
            re, im = 1.0 - b * cw - c * c2, b * sw + c * s2
            mag *= abs(a) / math.sqrt(re * re + im * im)
        return mag

    def _hb_bp(self, f):
        """The high band's band-pass level at f."""
        w = 2.0 * math.pi * f / SR
        cw, sw, c2, s2 = math.cos(w), math.sin(w), math.cos(2 * w), math.sin(2 * w)
        ga, gb, gc = self.hbc
        re, im = 1.0 - gb * cw - gc * c2, gb * sw + gc * s2
        return abs(ga) * math.sqrt((1.0 - c2) ** 2 + s2 * s2) / math.sqrt(re * re + im * im)

    def _hi_guard(self, coefs):
        """High-note guard, once per block (see HG_CEIL)."""
        f0 = self.f0_now
        n, self.hg_n = self.hg_n, self.hg_n + 1
        every, every_n = max(1, HG_EVERY), max(1, HG_EVERY_N)
        now = (f0, *(fb[0] for fb in self._fb[:3]))

        def moved(ref):                                       # |x - r| > HG_MOVE r: no division
            return ref is None or any(abs(x - r) > HG_MOVE * r for x, r in zip(now, ref))
        look_v = self.hg is None or (n + self.hg_phase) % every == 0 or moved(self.hg_ref)
        look_n = self.ng is None or (n + self.hg_phase + every_n // 2) % every_n == 0 or moved(self.ng_ref)
        if look_v:
            self.hg_ref = now
        if look_n:
            self.ng_ref = now
        want = self.hg_want if not look_v else 1.0
        if look_v and f0 > HG_F0:
            hbl = self._hb_level(coefs) if HB_ON else 0.0     # the high band adds on top
            g = max((self.cascade_level(coefs, k * f0) + hbl * self._hb_bp(k * f0)) / k
                    for k in (1, 2) if k * f0 < 0.45 * SR)
            ceil = HG_CEIL * (HG_F1 / f0) ** 3 if f0 < HG_F1 else HG_CEIL   # (a small table on the chip)
            if g > ceil:
                want = ceil / g
        self.hg_want = want
        if self.hg is None or want < self.hg:                 # cut at once, recover smoothly
            self.hg = want
        else:
            self.hg += HARM_EVEN_G * (want - self.hg)
        # the noise half (breath, whisper): its level through the formants now, against the
        # formants without the pitch rules (where a whisper's would be); only ever cut
        nwant = self.ng_want if not look_n else 1.0
        if look_n and f0 > HG_F0 and (self.d["whsp"] > 0.0 or self.d["brth"] > 0.0):
            keep = (self._fb, self._f_top, self._f1b1, self._b1mul)   # _all_coefs sets these
            ref = [c[:3] for c in self._all_coefs(self._formants_hz(pitch_rules=False))]
            fb_ref = self._fb
            self._fb, self._f_top, self._f1b1, self._b1mul = keep
            fb_now = self._fb
            p_now = sum(self.cascade_level(coefs, f) ** 2 * b for f, b in fb_now)
            p_ref = sum(self.cascade_level(ref, f) ** 2 * b for f, b in fb_ref)
            if p_now > p_ref:
                nwant = math.sqrt(p_ref / p_now)
        self.ng_want = nwant
        if self.ng is None or nwant < self.ng:
            self.ng = nwant
        else:
            self.ng += HARM_EVEN_G * (nwant - self.ng)

    def _harm_even(self):
        """Harmonic evening, once per block (see HARM_EVEN): ~5 harmonics x (subtract,
        multiply, add, reciprocal) and one log/exp polynomial on the chip."""
        if self.segs[self.si].vowel:
            f1, b1 = self._f1b1                               # last block's F1 and its bandwidth
        elif self.he_first and self.he_v0 is not None:        # a word-start consonant: take the
            f1, b1 = self.he_v0                               # gain its coming vowel will get
        else:
            return                                            # other consonants: keep the gain
        f0 = self.f0_now
        x, hb = f1 / f0, 0.5 * b1
        tot = 0.0
        for k in range(max(1, int(x - 2.5) + 1), int(x + 2.5) + 1):
            u = (k * f0 - f1) / hb
            tot += 1.0 / ((1.0 + u * u) * k * k)
        dense = math.pi * hb / (f0 * x * x)                   # the same, spread evenly
        db = 10.0 * math.log10(dense / max(tot, 1e-9)) * HARM_EVEN
        db = min(HARM_EVEN_MAX, max(-HARM_EVEN_MAX, db))
        if self.d["whsp"] > 0.0:                              # v0.15: a whisper has no harmonics
            db *= 1.0 - self.d["whsp"]
        want = 10.0 ** (db / 20.0)
        self.heg = want if self.he_first else self.heg + HARM_EVEN_G * (want - self.heg)
        self.he_first = False                                 # first block: no glide in

    def _all_coefs(self, fs=None):
        fs = self._formants_hz() if fs is None else fs
        self._f_top = fs[self.d["nres"] - 1]                  # highest formant in use (high band)
        bwm = self.d["bwmul"] * self.d["resbw"]               # TENS and RES
        bw1 = 1.0 + NASAL_F1_BW * self.d["nasl"]              # NASL widens F1
        bws = (self.B[0], self.B[1], self.B[2], BW[3], BW[4])
        if self.d["fem"] > 0.0:                               # v0.12: wider for a woman/child
            bwm *= 1.0 + FEM_BW * self.d["fem"]
        self._f1b1 = (fs[0], bws[0] * bwm * bw1)              # v0.14: for HARM_EVEN
        self._b1mul = bwm * bw1
        self._fb = [(fs[i], bws[i] * bwm * (bw1 if i == 0 else 1.0)) for i in range(self.d["nres"])]
        return [reso_coefs(fs[i], bws[i] * bwm * (bw1 if i == 0 else 1.0))
                for i in range(self.d["nres"])]

    def _hb_level(self, coefs):
        """High-band gain for this block: HB_K x the cascade's level at HB_X x its highest
        formant, divided by the band-pass's own level there. Per block: one complex
        evaluation of the cascade (a few dozen flops), no per-sample cost."""
        fx = min(0.4 * SR, HB_X * self._f_top)
        w = 2.0 * math.pi * fx / SR
        cw, sw, c2, s2 = math.cos(w), math.sin(w), math.cos(2 * w), math.sin(2 * w)
        mag = 1.0
        for a, b, c in coefs:                                 # |A / (1 - B z^-1 - C z^-2)|
            re, im = 1.0 - b * cw - c * c2, b * sw + c * s2
            mag *= abs(a) / math.sqrt(re * re + im * im)
        ga, gb, gc = self.hbc
        re, im = 1.0 - gb * cw - gc * c2, gb * sw + gc * s2
        bp = abs(ga) * math.sqrt((1.0 - c2) ** 2 + s2 * s2) / math.sqrt(re * re + im * im)
        return HB_K * mag / bp

    def _fric_coefs(self):
        f, bw = self.fric_f
        a, b, c, r = reso_coefs(f * self.d["size"] * self.d["strk_mul"], bw)
        return ((1.0 - r * r) * 0.5, b, c)

    def set_knob(self, name, value):
        """A knob turned while the note plays (as a new frame would bring it). Live knobs
        follow, smoothed; the others keep their note-start value until the next note."""
        if name in self.toff:                                # v0.15: TYPE's offset stays on
            value = min(1.0, max(0.0, value + self.toff[name]))
        self.k[name] = value

    def _knob(self, name):
        """A knob's value this block, with the demo LFO (if any) added."""
        if self.air_mode and name in ("brth", "whsp"):        # v0.15: both from AIR
            return air_split(self._knob("air"))[name == "whsp"]
        v = self.k[name]
        if name in self.lfo:
            rate, depth = self.lfo[name]
            v += depth * ctl_cos(rate * self.t - 0.25)
        return min(1.0, max(0.0, v))

    def _control(self):
        d = self.d
        h = d["human"]
        # 0. live knobs (+ LFO), smoothed; recomputed only when they move
        for name, apply in LIVE.items():
            tgt = self._knob(name)
            sm = self.sm[name]
            if sm != tgt:
                sm += SMOOTH_G * (tgt - sm)
                if abs(tgt - sm) < 1e-5:
                    sm = tgt
                self.sm[name] = sm
                if apply:
                    apply(d, sm)
        self.scan_now = self.sm["scan"]
        self.vowl_now = self.sm["vowl"]
        # 1. timeline (LOOP restarts the syllable; with LOOP on, HOLD is the note length)
        self.st += TB
        self.loop_t += TB
        if self.loop_t >= d["loop"] and not self.fading:
            self.loop_t -= d["loop"]
            self.si, self.st = 0, 0.0
            self.env *= 0.25                                  # re-articulate, ATK brings it back
            self.loops += 1
        while self.si < len(self.segs) - 1 and self.st >= self._seg_dur(self.si):
            self.st -= self._seg_dur(self.si)
            self.si += 1
        seg = self.segs[self.si]
        if d["loop"] == math.inf:
            if self.si >= self.fade_index:
                self.fading = True
        elif self.t >= d["hold"] or self.released:
            self.fading = True
        # 2. formants glide toward the target; near the end of a segment, start
        #    moving toward the next one already (anticipation)
        target, tau, btgt = seg.f, seg.trans, seg.bw
        if self.si + 1 < len(self.segs) and seg.dur - self.st < ANTICIPATE * d["ratef"]:
            nxt = self.segs[self.si + 1]
            if nxt.f is not None and not (seg.vowel and nxt.vowel):
                target, tau, btgt = nxt.f, nxt.trans, nxt.bw
        # SCAN: the held vowel morphs through the bank's vowels (slot order)
        if (self.scan_now > 0.0 and self.scan_tab is not None and self.held is not None
                and self.si >= self.held):
            pos = (self.syl - 1) + self.scan_now * 31.0
            i0 = int(pos)
            fr = pos - i0
            a, b = self.scan_tab[i0 % 32], self.scan_tab[(i0 + 1) % 32]
            target = (a[0] + fr * (b[0] - a[0]), a[1] + fr * (b[1] - a[1]), a[2] + fr * (b[2] - a[2]))
            tau, btgt = 0.03, None
        if target is not None:
            g = 1.0 - ctl_exp(-TB / max(tau, TB))
            for i in range(3):
                self.F[i] += g * (target[i] - self.F[i])
            bt = BW if btgt is None else btgt                 # bandwidths glide with the formants
            for i in range(3):
                if self.B[i] != bt[i]:
                    self.B[i] += g * (bt[i] - self.B[i])
                    if abs(bt[i] - self.B[i]) < 1e-6:
                        self.B[i] = bt[i]
        # vowel loudness: follows the vowel (glides, SCAN, VOWL), held through consonants
        if seg.vowel or (self.scan_now > 0.0 and self.held is not None and self.si >= self.held):
            f1, f2 = self.F[0], self.F[1]
            v = self.vowl_now - 0.5
            if v != 0.0:
                tgt = VOWL_DARK if v < 0.0 else VOWL_BRIGHT
                f1 += 2.0 * abs(v) * (tgt[0] - f1)
                f2 += 2.0 * abs(v) * (tgt[1] - f2)
            a = self._open_lean()
            if a:
                f1 += a * (VOWL_DARK[0] - f1)
                f2 += a * (VOWL_DARK[1] - f2)
            self.vg = vowel_gain(f1, f2)
        # 3. source amplitudes
        ga = 1.0 - ctl_exp(-TB / seg.atrans)
        tv = seg.voice
        if seg.trill:
            self.trill_phase += 28.0 * TB
            tv *= 0.5 + 0.5 * ctl_cos(self.trill_phase)
        targets = (tv, seg.asp, seg.fric[2] if seg.fric else 0.0)
        for i in range(3):
            self.amp[i] += ga * (targets[i] - self.amp[i])
        if seg.fric:
            self.fric_f = (seg.fric[0], seg.fric[1])
        # 4. envelope
        if self.fading:
            if self.env_top is None:
                self.env_top = self.env                       # level the fade starts from
            fall = 6.9 / d["tail"]                            # -60 dB over TAIL
            if FINISH_ENV and self.env < FINISH_ENV * self.env_top:
                fall = max(fall, 6.9 / FINISH_TIME)           # inaudible part: finish fast
            self.env *= ctl_exp(-TB * fall)
            if self.env < EXIT_ENV * self.env_top:
                self.done = True
                self._clear()
        else:
            self.env = min(1.0, self.env + TB / d["atk"])
        # 5. slow random wander (pitch, vibrato rate, vibrato depth)
        for i in range(3):
            self.drift[i] += DRIFT_G * (self._crand() - self.drift[i])
        dn = [x * DRIFT_NORM * h for x in self.drift]
        if d["wndr"]:                                         # WNDR: formant wander
            for i in range(3):
                self.wnd[i] += WNDR_G * (self._xrand() - self.wnd[i])
        # 6. pitch: drift + irregular vibrato + scoop
        self.t += TB
        depth = 0.0
        if self.t > d["vdly"]:
            depth = d["vib"] * min(1.0, (self.t - d["vdly"]) / 0.3)
        depth *= max(0.0, 1.0 + VIB_DEPTH_WANDER * dn[2])
        self.vphase += d["vrat"] * (1.0 + VIB_RATE_WANDER * dn[1]) * TB
        sinv = ctl_cos(self.vphase - 0.25)
        cents = depth * sinv + d["drift_cents"] * dn[0]
        if d["slop_c"]:                                       # SLOP: lands off, settles in
            cents += self.slop0 * ctl_exp(-self.t / d["slop_t"]) + self.slop_res
        semis = -d["scop"] * ctl_exp(-self.t / d["scop_t"]) + self.pbend   # v0.14: bend/glide
        semis += PTCH_ST * (self._knob("ptch") - 0.5)        # v0.14: hidden LFO pitch target
        if d["robo"] > 0.0:                                   # ROBO: snap toward exact semitones
            off = semis + (cents + d["f0_cents"]) * 0.01      # semitones from the played note
            snap = float(math.floor(off + 0.5))               # a round, no log: cheap
            semis += d["robo"] * (snap - off)                 # (f0_cents is already in self.f0)
        ratio = ctl_exp((cents / 1200.0 + semis / 12.0) * LN2)
        self.f0_now = min(F0_MAX, max(F0_MIN, self.f0 * ratio))   # v0.15: notes 0..127
        # vibrato also nudges loudness and F1/F2 (only as much as there is vibrato)
        self.vibn = sinv * min(1.0, depth / 50.0) * h
        self.vamp = 1.0 + VIB_AMP_COUPLING * self.vibn
        if d["grwl"] > 0.0:                                   # GRWL: rough, fast loudness flutter
            self.vamp *= 1.0 + 0.35 * d["grwl"] * self._crand()
        if HARM_EVEN:
            self._harm_even()
        # 7. new coefficients (interpolated across the block). ROBO: held, then jump.
        if d["robo_hold"]:
            if self.robo_count > 0:
                self.robo_count -= 1
                new = self.coef                               # hold: no new coefficients
            else:
                self.robo_count = d["robo_hold"] - 1
                new = [c[:3] for c in self._all_coefs()]
                self.coef = new                               # jump: no interpolation
        else:
            new = [c[:3] for c in self._all_coefs()]
        if HG_CEIL:
            self._hi_guard(new)
        self.fcoef = self._fric_coefs()
        onset = ctl_exp(-self.t / ONSET_TAU)
        jit = h * (JITTER + JITTER_ONSET * onset) * d["jit_mul"]
        return self.f0_now / SR, new, jit, h * SHIMMER * d["shim_mul"]

    def _clear(self):
        """Voice finished: zero the filter and source states once, so the voice's next
        note starts clean (and IIR0-style states hold no stale energy)."""
        for st in self.ys:
            st[0] = st[1] = 0.0
        self.fx, self.fy = [0.0, 0.0], [0.0, 0.0]
        self.tilt_y = 0.0
        self.hbs = [0.0, 0.0, 0.0, 0.0]
        if self.nasal:
            self.nst = [0.0, 0.0, 0.0, 0.0]

    # -- the block render: only table reads, compares and multiply-adds per sample
    def _seg_dur(self, i):
        """A segment's length; the held vowel ends at the note-off (v0.13)."""
        dur = self.segs[i].dur
        if self.released and i == self.hold_si:
            if self.rel_si is not None and self.rel_si > i:
                return dur
            cut = max(MIN_HELD, self.rel_st) if self.rel_si == i else MIN_HELD
            dur = min(dur, cut)
        return dur

    def set_note(self, note_now):
        """The frame's note word for this voice, read every frame (v0.14): pitch bend and
        portamento arrive in it while the note holds (docs/findings.md Q5)."""
        self.pbend = note_now - self.note0

    def note_off(self):
        """The key is released (the frame's note-off bit for this voice)."""
        if not self.released:
            self.released = True
            self.rel_si, self.rel_st = self.si, self.st

    def render_block(self):
        if self.done:
            return None                                       # silent voice: cheap exit
        if self.off is not None or self.steal is not None or self.pitch:   # model: timed events
            self.age += 1
            if self.pitch:
                self.set_note(_breakpoints(self.pitch, self.age * TB))
            if self.off is not None and not self.released and self.age * TB > self.off:
                self.note_off()
            if self.steal is not None and self.steal_left is None and self.age * TB > self.steal:
                self.steal_left = STEAL_BLOCKS
        if self.steal_left is not None:                       # handed to a new note: fade out
            k0 = self.steal_left / STEAL_BLOCKS
            self.steal_left -= 1
            k1 = self.steal_left / STEAL_BLOCKS
            blk = self._render_audio(k0, k1)
            if self.steal_left <= 0:
                self.done = True
                self._clear()
            return blk
        return self._render_audio(1.0, 1.0)

    def _render_audio(self, k0, k1):
        if self.delay > 0:                                    # TSPR: not started yet, cheap
            self.delay -= 1
            return [0.0] * BLOCK
        env0 = self.env * self.sg * self.vg * self.heg * (self.hg or 1.0) * k0              # sg: solo makeup (per note);
        inc, new, jit, shim = self._control()                 # vg: vowel loudness (per block),
        env1 = self.env * self.sg * self.vg * self.heg * (self.hg or 1.0) * k1              # on voice and hiss alike; k: hand-over
        d = self.d
        old = self.coef
        n = len(old)
        steps = [tuple((nw[j] - od[j]) * (1.0 / BLOCK) for j in range(3)) for od, nw in zip(old, new)]
        # Coefficient glide: each sample's value is worked out from the block start
        # (old + k * step), never by adding the step 32 times: in the SHARC's 32-bit
        # floats the running sum drifts and snaps back each block (precision_check.py).
        inv_base = 1.0 / inc                                  # once per block
        jf, sf, wprev = self.jf, self.sf, self.wprev
        dt = inc * jf
        inv_dt = inv_base / jf                                # once per block
        s = d["src"]
        if s < 0.5:
            wg, ws, wq = 1.0 - 2.0 * s, 2.0 * s, 0.0          # glottal -> saw
        else:
            wg, ws, wq = 0.0, 2.0 - 2.0 * s, 2.0 * s - 1.0    # saw -> square
        wg *= GLOTTAL_LEVEL                                   # equal loudness across SRC
        wq *= SQUARE_LEVEL
        oq = d["oq"]
        gtab = self.gtab
        gscale = GT_N / oq                                    # once per note in the DSP
        # v0.12: the open phase starts with a corner (slope 0 -> gslope). PolyBLAMP rounds
        # it off like polyBLEP does the closing step, so high notes don't alias.
        gslope = self.gslope
        gtp, gkink = self.gtp, self.gkink                     # the flow-peak corner
        ta = 1.0 - ctl_exp(-2.0 * math.pi * min(20000.0, d["tiltfc"] * d["vel_tilt"]) / SR)
        av, aa, af = self.amp
        wh = d["whsp"]
        voiced_g = av * (1.0 - wh) * self.vamp
        fry, grwl = d["fry"], d["grwl"]
        fry_p = 0.5 * fry                                     # chance a period is a long "creak"
        g_amp = 1.0 - 0.7 * grwl                              # GRWL: every other period quieter
        g_len = 0.1 * grwl                                    #       and alternately long/short
        odd = self.odd
        breath_open = av * (d["brth"] * 0.3 + wh * 0.5) * (1.0 + 2.0 * grwl) * (self.ng or 1.0)
        breath_closed = breath_open * BREATH_CLOSED
        asp_g = aa * 0.5
        fg, fb, fc = self.fcoef
        denv = (env1 - env0) * (1.0 / BLOCK)
        env = env0
        out = [0.0] * BLOCK
        ph, ty, nz = self.phase, self.tilt_y, self.noise
        ys = self.ys
        fx1, fx2 = self.fx
        fy1, fy2 = self.fy
        nasal = self.nasal
        if nasal:
            npa, npb, npc, nza, nzb, nzc = nasal
            nx1, nx2, ny1, ny2 = self.nst
        og1 = CASCADE_GAIN * d["resgain"] * d["naslgain"]     # per block (RES is live)
        hb = HB_ON
        if hb:                                                # high band: per-block level
            hg0, hg1 = self.hbg, self._hb_level(new)
            if hg0 is None:
                hg0 = hg1
            dhg = (hg1 - hg0) * (1.0 / BLOCK)
            self.hbg = hg1
            ha, hb_b, hb_c = self.hbc
            hx1, hx2, hy1, hy2 = self.hbs
        og0 = og1 if self.og is None else self.og
        dog = (og1 - og0) * (1.0 / BLOCK)                     # glides like the coefficients
        self.og = og1

        dt2 = 2.0 * dt

        def blep2(t):                                     # v0.11: 2-point polyBLEP
            if t < dt:
                t *= inv_dt
                return t + t - t * t - 1.0
            if t > 1.0 - dt:
                t = (t - 1.0) * inv_dt
                return t * t + t + t + 1.0
            return 0.0

        def blep4(t):                                     # v0.12: see blep4_x()
            if t < dt2:
                return blep4_x(t * inv_dt)
            if t > 1.0 - dt2:
                return blep4_x((t - 1.0) * inv_dt)
            return 0.0

        blep = blep4 if BLEP4 else blep2

        def blamp2(t):                                    # times dt: in waveform units
            if t < dt:
                x = 1.0 - t * inv_dt
                return x * x * x * (1.0 / 6.0)
            if t > 1.0 - dt:
                x = 1.0 - (1.0 - t) * inv_dt
                return x * x * x * (1.0 / 6.0)
            return 0.0

        def blamp4(t):                                    # v0.12: see blamp4_y()
            if t < dt2:
                return blamp4_y(t * inv_dt)
            if t > 1.0 - dt2:
                return blamp4_y((1.0 - t) * inv_dt)
            return 0.0

        blamp = blamp4 if BLEP4 else blamp2

        for n_ in range(BLOCK):
            # noise: xorshift32
            nz ^= (nz << 13) & 0xFFFFFFFF
            nz ^= nz >> 17
            nz ^= (nz << 5) & 0xFFFFFFFF
            wn = nz * (1.0 / 2147483648.0) - 1.0
            ph += dt
            if ph >= 1.0:                                     # new glottal period:
                ph -= 1.0                                     # pick its jitter and shimmer
                jf = 1.0 + jit * wn
                sf = 1.0 + shim * wprev
                if fry > 0.0:                                 # FRY: some periods 1.6-2.5x long
                    nz ^= (nz << 13) & 0xFFFFFFFF
                    nz ^= nz >> 17
                    nz ^= (nz << 5) & 0xFFFFFFFF
                    u = nz * (1.0 / 4294967296.0)
                    if u < fry_p:
                        jf *= 0.4 + 0.25 * (u / fry_p)
                        sf *= 1.0 + 0.6 * fry
                if grwl > 0.0:                                # GRWL: period-doubling (sub-octave)
                    odd = not odd
                    if odd:
                        sf *= g_amp
                        jf *= 1.0 - g_len
                    else:
                        jf *= 1.0 + g_len
                dt = inc * jf
                dt2 = dt + dt
                inv_dt = inv_base / jf                        # one reciprocal per period
            wprev = wn
            src = 0.0
            if wg:
                if ph < oq:
                    x_ = ph * gscale
                    i_ = int(x_)
                    g_ = gtab[i_] + (x_ - i_) * (gtab[i_ + 1] - gtab[i_])
                    p2 = ph - oq + 1.0
                else:
                    g_ = 0.0
                    p2 = ph - oq
                src += wg * (g_ + 0.5 * blep(p2))             # closure step, band-limited
                if GLOTTAL_BLAMP:
                    src += wg * gslope * dt * blamp(ph)       # opening corner, band-limited
                    tt = ph - gtp                             # flow-peak corner (slopes differ)
                    if tt < 0.0:
                        tt += 1.0
                    src += wg * gkink * dt * blamp(tt)
            if ws:
                # falling saw: in phase with the square, so SRC morphs never cancel
                src += ws * (1.0 - 2.0 * ph + blep(ph))
            if wq:
                p2 = ph + 0.5 if ph < 0.5 else ph - 0.5
                src += wq * ((1.0 if ph < 0.5 else -1.0) + blep(ph) - blep(p2))
            ty += ta * (src - ty)
            nb = breath_open if ph < oq else breath_closed    # breath pulses with the glottis
            x = voiced_g * sf * ty + (nb + asp_g) * wn
            if nasal:                                         # NASL: zero then pole (6 MACs)
                z = nza * x + nzb * nx1 + nzc * nx2
                nx2, nx1 = nx1, x
                x = npa * z + npb * ny1 + npc * ny2
                ny2, ny1 = ny1, x
            xin = x                                           # source, for the high band
            ks = float(n_)                                    # sample index in the block
            for i in range(n):
                c = old[i]
                sp = steps[i]
                st = ys[i]
                y = ((c[0] + ks * sp[0]) * x + (c[1] + ks * sp[1]) * st[0]
                     + (c[2] + ks * sp[2]) * st[1])
                st[1] = st[0]
                st[0] = y
                x = y
            fin = af * wn
            fy = fg * (fin - fx2) + fb * fy1 + fc * fy2
            fx2, fx1 = fx1, fin
            fy2, fy1 = fy1, fy
            env += denv
            if hb:                                        # high band (4 MACs + 1)
                hy = ha * (xin - hx2) + hb_b * hy1 + hb_c * hy2
                hx2, hx1 = hx1, xin
                hy2, hy1 = hy1, hy
                x += (hg0 + n_ * dhg) * hy
            out[n_] = (x * (og0 + n_ * dog) + fy) * env
        if hb:
            self.hbs = [hx1, hx2, hy1, hy2]
        self.phase, self.tilt_y, self.noise = ph, ty, nz
        self.jf, self.sf, self.wprev = jf, sf, wprev
        self.odd = odd
        self.fx, self.fy = [fx1, fx2], [fy1, fy2]
        if nasal:
            self.nst = [nx1, nx2, ny1, ny2]
        self.coef = new
        return out


# ------------------------------------------------------------------ banks and rendering
_BANKS = None


def load_banks():
    global _BANKS
    if _BANKS is None:
        _BANKS = {}
        with open(BANK_CSV, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                num, name = row["Bank"].split(" ", 1)
                key = (int(num), int(row["SYL"]))
                entry = (name, row["Display"], row["Phonemes (neutral IPA)"], row["Stress"])
                _BANKS[key] = entry
                _BANKS[(name, int(row["SYL"]))] = entry
    return _BANKS


def entry(bank, syl):
    return load_banks()[(bank, syl)]


def render(notes, seconds, knobs=None, voices=None):
    """notes: list of dicts with start (s), bank, syl, note (MIDI), and optional knobs,
    lfo ({knob: (rate_hz, depth)}), vel (0..1, MIDI velocity / 127; default 100/127) and
    len (s until the note-off; v0.13) and pitch ([(t, note), ...]: the note word over
    time, for pitch bend / portamento; v0.14). voices: None = a fresh voice per note (as before);
    N = the Digitone's allocator, each note on the next of N voices, a note landing on a
    voice still sounding hands it over (STEAL_BLOCKS fade, then the new note).
    Returns a list of float samples (mono, 48 kHz)."""
    knobs = knobs or {}
    total = int(seconds * SR) // BLOCK * BLOCK
    out = [0.0] * total
    starts = [int(nt["start"] * SR) // BLOCK * BLOCK for nt in notes]
    slot = {}
    steal_at = [None] * len(notes)
    if voices:
        order = sorted(range(len(notes)), key=lambda i: starts[i])
        for n_, i in enumerate(order):
            slot[i] = n_ % voices
        for a, b in zip(order, order[voices:]):
            steal_at[a] = (starts[b] - starts[a]) / SR      # the next note on the same voice
    busy_until = {}                                         # voice -> sample where it went quiet
    started = {}                                            # block -> voices set up in it
    for vi, nt in enumerate(notes):
        pos = starts[vi]
        if voices and busy_until.get(slot[vi], 0) > pos:    # handed over: start after the fade
            pos = busy_until[slot[vi]]
        late = 0.0
        if START_PER_FRAME:                                 # note-start budget (v0.14)
            p0 = pos
            while started.get(pos, 0) >= START_PER_FRAME:
                pos += BLOCK
            started[pos] = started.get(pos, 0) + 1
            late = (pos - p0) / SR                          # the note-off etc. stay where they were
        off, st_at, pitch = nt.get("len"), steal_at[vi], nt.get("pitch")
        if late:
            off = None if off is None else max(0.0, off - late)
            st_at = None if st_at is None else max(0.0, st_at - late)
            pitch = None if pitch is None else [(t - late, n) for t, n in pitch]
        v = Voice(None, None, nt["note"], dict(knobs, **nt.get("knobs", {})),
                  seed=0x9E3779B1 * (vi + 1), bank=nt["bank"], syl=nt["syl"], lfo=nt.get("lfo"),
                  vel=nt.get("vel"), off=off, steal=st_at, pitch=pitch,
                  slot=slot[vi] if voices else vi)
        while pos < total:
            blk = v.render_block()
            if blk is None:
                break
            for j in range(BLOCK):
                out[pos + j] += blk[j]
            pos += BLOCK
        if voices:
            busy_until[slot[vi]] = pos
    return out


def write_wav(path, samples, normalise_to=None):
    """16-bit mono WAV. Returns (raw peak, gain applied)."""
    import wave
    peak = max(1e-9, max(abs(x) for x in samples))
    gain = 1.0 if normalise_to is None else normalise_to / peak
    if normalise_to is None and peak > 1.0:
        gain = 0.99 / peak                                    # never clip a file
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(b"".join(int(max(-32767, min(32767, x * gain * 32767))).to_bytes(2, "little", signed=True)
                               for x in samples))
    return peak, gain
