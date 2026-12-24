"""Digivoice VOX reference model: phoneme targets.

Written for Digivoice (AGPL-3.0-or-later).

Sources (see CREDITS.md):
  PB52  Peterson, G. E. & Barney, H. L. (1952), "Control methods used in a study of
        the vowels", JASA 24(2), 175-184. Average F1-F3 of 33 adult male speakers of
        American English, 10 vowels. Measurement data, used as published.
  TUBE  A uniform 17.5 cm tube closed at one end resonates at 500, 1500, 2500 Hz
        (textbook acoustics); used for schwa.
  EST   Digivoice estimate. Placed between nearby PB52 vowels or from general
        phonetics knowledge, NOT from a measured table. To be replaced when the
        per-language sources are chosen (docs/vox_engine_spec.md section 4).

All values are for an adult male voice at SIZE = 1.0; SIZE scales them.
"""

# ---------------------------------------------------------------- tokenizer
# Same rules as data/banks/build_tables.py, so the engine reads the banks the way
# the bank generator wrote them.
MODS = ("ʲ", "ː")
TILDE = "̃"
MULTI = ["tʃ", "dʒ", "ts", "aɪ", "aʊ", "ɔɪ", "eɪ", "oʊ", "dʱ"]


def tokenize(syl):
    out, i = [], 0
    syl = syl.replace(" ", "")
    while i < len(syl):
        ch = syl[i]
        if ch == TILDE or ch in MODS:
            out[-1] += ch
            i += 1
            continue
        for m in MULTI:
            if syl.startswith(m, i):
                out.append(m)
                i += len(m)
                break
        else:
            out.append(ch)
            i += 1
    return out


def split_token(tok):
    """'mʲ' -> ('m', soft=True, long=False, nasal=False)."""
    soft = "ʲ" in tok
    long_ = "ː" in tok
    nasal = TILDE in tok
    base = tok.replace("ʲ", "").replace("ː", "").replace(TILDE, "")
    return base, soft, long_, nasal


# ---------------------------------------------------------------- vowels
# symbol: (F1, F2, F3, source)
VOWELS = {
    "i": (270, 2290, 3010, "PB52"),
    "ɪ": (390, 1990, 2550, "PB52"),
    "ɛ": (530, 1840, 2480, "PB52"),
    "æ": (660, 1720, 2410, "PB52"),
    "ɑ": (730, 1090, 2440, "PB52"),
    "ɔ": (570, 840, 2410, "PB52"),
    "ʊ": (440, 1020, 2240, "PB52"),
    "u": (300, 870, 2240, "PB52"),
    "ʌ": (640, 1190, 2390, "PB52"),
    "ɚ": (490, 1350, 1690, "PB52"),   # PB52's "er"
    "ə": (500, 1500, 2500, "TUBE"),
    "e": (400, 2100, 2650, "EST"),   # pure e, between i/ɪ and ɛ
    "a": (750, 1300, 2500, "EST"),   # open central a, between æ and ɑ
    "ɒ": (650, 950, 2450, "EST"),
    "o": (450, 800, 2400, "EST"),    # pure o, between ɔ and u
    "y": (280, 1750, 2200, "EST"),   # i with lip rounding: F2/F3 lowered
    "ø": (400, 1500, 2300, "EST"),
    "œ": (550, 1450, 2400, "EST"),
    "ɯ": (330, 1300, 2300, "EST"),
    "ɨ": (320, 1500, 2400, "EST"),
    "ɐ": (650, 1350, 2500, "EST"),   # German vocalic r ("der"), near-open central
}

# ---------------------------------------------------------------- per-language vowels
# LANG uses these in place of the neutral VOWELS above, for the vowels a language has
# measured values for. accents.apply_accent tags such a vowel "a" -> "a@FR" at note start
# (no per-sample cost); the tagged symbols are merged into VOWELS below.
# symbol: (F1, F2, F3, source). Adult male.
#   CAL89  F1, F2: Calliope (1989), La parole et son traitement automatique, Masson;
#          as reproduced in Gendrot & Adda-Decker (2005), Interspeech, Table 3.
#   GAD05  F3: Gendrot & Adda-Decker (2005), Table 5, measured male means (broadcast news).
#   FER78  F1, F2: Ferrero, Magno Caldognetto, Vagges & Lavagnoli (1978), "Some acoustic
#          characteristics of the Italian vowels", Italian Linguistics 4, 87-95; 10
#          Florentine speakers, men and women mixed; as reproduced in Salvadalena (2026),
#          Univ. of Pavia thesis, Table 3.1. No F3 there: F3 kept from the shared table.
#   TIM04  F1, F2: Timberlake (2004), A Reference Grammar of Russian, Cambridge UP,
#          pp. 31, 38; stressed vowels, as charted on Wikimedia Commons
#          (File:Russian_stressed_vowels_F1_F2, CC BY-SA 4.0). Speakers not stated
#          (F1 of /a/ suggests women or mixed). F3 kept from the shared table.
#          "RU" = after a hard consonant (CVC row), "RS" = after a soft one (ÇVC row);
#          accents._tag picks the row from the consonant before the vowel.
#   KAS68  F1, F2, F3: Kasuya, Suzuki & Kido (1968), "Changes in pitch and first three
#          formant frequencies of five Japanese vowels with age and sex of speakers",
#          J. Acoust. Soc. Jpn. 24(6), 355-364, doi:10.20697/jasj.24.6_355, Table 2,
#          adult male means (4 men in their 20s, sustained vowels, mostly Sendai).
#          Japanese u is unrounded [ɯ]; JA maps u -> ɯ, so the value sits under both.
#   HWD95  F1, F2, F3: Heid, Wesenick & Draxler (1995), "Phonetic analysis of vowel
#          segments in the PhonDat database of spoken German", Proc. ICPhS 1995 (Stockholm)
#          vol. 4, 416-419, Table 7: means of 10,629 vowels, 16 speakers (sex not
#          stated; mean F0 ~170 Hz suggests mixed), read train-enquiry sentences.
#          Tense i e a o u y ø use the long vowels (i: e: a: o: u: y: 2:); lax ɪ ɛ ɔ ʊ the
#          short ones (I E O U); œ = 9, ə = @, ɐ = 6.
#   H95    F1, F2, F3: Hillenbrand, Getty, Clark & Wheeler (1995), "Acoustic characteristics
#          of American English vowels", JASA 97(5), 3099-3111, doi:10.1121/1.411872.
#          Men's steady-state means (45 men, Michigan), from the authors' vowdata.ds (data
#          hosted with Hillenbrand's permission, MIT, github.com/santiagobarreda/
#          hillenbrand_et_al_1995). Words: heed hid hayed head had hod hawed hoed hood
#          who'd hud heard. EN "a" (no H95 word) uses "hod", the American "ah".
LANG_VOWELS = {
    "EN": {
        "i": (343, 2323, 3001, "H95"),
        "ɪ": (429, 2034, 2687, "H95"),
        "e": (476, 2090, 2692, "H95"),
        "ɛ": (588, 1803, 2604, "H95"),
        "æ": (591, 1930, 2595, "H95"),
        "ɑ": (756, 1309, 2535, "H95"),
        "a": (756, 1309, 2535, "H95"),     # = ɑ ("hod")
        "ɔ": (656, 1023, 2521, "H95"),
        "o": (498, 910, 2459, "H95"),
        "ʊ": (469, 1123, 2435, "H95"),
        "u": (380, 992, 2355, "H95"),
        "ʌ": (621, 1181, 2548, "H95"),
        "ɚ": (475, 1379, 1711, "H95"),
    },
    "FR": {
        "i": (300, 2050, 2784, "CAL89+GAD05"),
        "y": (300, 1800, 2425, "CAL89+GAD05"),
        "e": (350, 1950, 2545, "CAL89+GAD05"),
        "ɛ": (450, 1700, 2490, "CAL89+GAD05"),
        "a": (650, 1300, 2438, "CAL89+GAD05"),
        "œ": (500, 1450, 2440, "CAL89+GAD05"),
        "ø": (400, 1450, 2405, "CAL89+GAD05"),
        "ɔ": (550, 1050, 2420, "CAL89+GAD05"),
        "o": (400, 900, 2477, "CAL89+GAD05"),
        "u": (350, 850, 2470, "CAL89+GAD05"),
    },
    "IT": {
        "i": (290, 2310, 3010, "FER78"),
        "e": (350, 2050, 2650, "FER78"),
        "ɛ": (490, 1950, 2480, "FER78"),
        "a": (780, 1430, 2500, "FER78"),
        "ɔ": (550, 970, 2410, "FER78"),
        "o": (390, 870, 2400, "FER78"),
        "u": (320, 800, 2240, "FER78"),
    },
    "RU": {                                   # after a hard consonant (or none)
        "ɨ": (392, 1925, 2400, "TIM04"),      # Timberlake's CiC: i after hard C is [ɨ]
        "i": (313, 2121, 3010, "TIM04"),      # [i] only follows soft C: uses the ÇiC value
        "e": (702, 1770, 2650, "TIM04"),
        "a": (941, 1346, 2500, "TIM04"),
        "o": (595, 809, 2400, "TIM04"),
        "u": (401, 555, 2240, "TIM04"),
    },
    "JA": {
        "i": (263, 2263, 3000, "KAS68"),
        "e": (475, 1738, 2400, "KAS68"),
        "a": (775, 1163, 2713, "KAS68"),
        "o": (550, 838, 2625, "KAS68"),
        "ɯ": (363, 1300, 2350, "KAS68"),
        "u": (363, 1300, 2350, "KAS68"),
    },
    "DE": {
        "i": (324, 2071, 2698, "HWD95"),
        "ɪ": (369, 1944, 2698, "HWD95"),
        "e": (383, 2076, 2704, "HWD95"),
        "ɛ": (486, 1784, 2633, "HWD95"),
        "a": (690, 1339, 2533, "HWD95"),
        "ɔ": (529, 1162, 2504, "HWD95"),
        "o": (416, 927, 2497, "HWD95"),
        "ʊ": (413, 1093, 2424, "HWD95"),
        "u": (328, 946, 2416, "HWD95"),
        "y": (341, 1590, 2298, "HWD95"),
        "ø": (395, 1464, 2249, "HWD95"),
        "œ": (477, 1579, 2291, "HWD95"),
        "ə": (449, 1585, 2570, "HWD95"),
        "ɐ": (535, 1366, 2490, "HWD95"),
    },
    "RS": {                                   # Russian after a soft consonant (ÇVC row)
        "i": (313, 2121, 3010, "TIM04"),
        "e": (506, 2000, 2650, "TIM04"),
        "a": (979, 1662, 2500, "TIM04"),
        "o": (571, 1219, 2400, "TIM04"),
        "u": (383, 1295, 2240, "TIM04"),
    },
}
# Male shift (v0.10): IT (mixed sex), RU/RS (speakers not stated) and DE (sex not stated,
# mean F0 ~170 Hz) are taken as half women, half men, and moved to a male voice:
#   male = mixed / ((1 + r) / 2),  r = women's / men's formant for that vowel,
# with r from GAD05 Table 5 (15 men, 15 women, French; above under FR), per vowel where
# French has it, else the mean over its ten vowels. The printed source values stay in
# LANG_VOWELS; set MALE_SHIFT[lang] = 0 to hear them as printed.
_GAD05_MF = {           # vowel: ((F1 m, f), (F2 m, f), (F3 m, f)), Table 5
    "i": ((310, 348), (2005, 2365), (2784, 3130)), "y": ((336, 371), (1803, 2063), (2425, 2745)),
    "e": ((370, 423), (1850, 2176), (2545, 2860)), "ɛ": ((438, 526), (1717, 2016), (2490, 2800)),
    "a": ((557, 685), (1444, 1677), (2438, 2735)), "œ": ((400, 436), (1445, 1643), (2440, 2715)),
    "ø": ((384, 420), (1474, 1693), (2405, 2687)), "ɔ": ((456, 528), (1203, 1347), (2420, 2743)),
    "o": ((397, 438), (1041, 1140), (2477, 2790)), "u": ((371, 404), (1105, 1153), (2470, 2742)),
}
_RATIO = {v: tuple(f / m for m, f in fm) for v, fm in _GAD05_MF.items()}
_RATIO_MEAN = tuple(sum(r[i] for r in _RATIO.values()) / len(_RATIO) for i in range(3))
MALE_SHIFT = {"IT": 0.5, "RU": 0.5, "RS": 0.5, "DE": 0.5}      # share of women assumed


def _male(lang, v, f):
    w = MALE_SHIFT.get(lang, 0.0)
    if w == 0.0:
        return f
    r = _RATIO.get(v, _RATIO_MEAN)
    return tuple(round(f[i] / (1.0 + w * (r[i] - 1.0))) for i in range(3)) + tuple(f[3:])


LANG_TAG = "@"


def merge_lang_vowels():
    """(Re)build the tagged entries ("a@IT") from LANG_VOWELS and MALE_SHIFT."""
    for lang, tab in LANG_VOWELS.items():
        for v, f in tab.items():
            VOWELS[v + LANG_TAG + lang] = _male(lang, v, f)


merge_lang_vowels()


def untag(sym):
    """'a@FR' -> 'a' (for readable output)."""
    if LANG_TAG not in sym:
        return sym
    head, tail = sym.split(LANG_TAG, 1)
    return head + tail[2:]          # keeps any suffix after the 2-letter language code

# Diphthongs: start vowel, end vowel (glide happens inside the nucleus).
DIPHTHONGS = {"aɪ": ("a", "ɪ"), "aʊ": ("a", "ʊ"), "ɔɪ": ("ɔ", "ɪ"),
              "eɪ": ("e", "ɪ"), "oʊ": ("o", "ʊ")}

# Fixed upper formants and bandwidths (Hz). EST.
F4, F5 = 3300.0, 3850.0
BW = (80.0, 100.0, 140.0, 250.0, 300.0)

# ---------------------------------------------------------------- consonants
# Every value below is EST (Digivoice estimate).
# kind: nasal | liquid | glide | fric | plos | affr | trill | h
# f:    formant targets (F1, F2, F3) while the consonant sounds (or its locus)
# voice: voicing amplitude 0..1 during the sound
# fric: (centre Hz, bandwidth Hz, amplitude) of the frication resonator, or None
# ms:   nominal duration at RATE = 0.5
CONSONANTS = {
    # K80 = Klatt (1980), J. Acoust. Soc. Am. 67(3), Table III ("before front vowels"):
    #   f = F1..F3 and bw = B1..B3 as printed. fric (centre, bandwidth) is fitted to his
    #   parallel-branch frication spectrum by klatt_fric_fit.py ("flat" = his bypass
    #   only); fric levels keep v0.9's noise energy (tuned by ear), not his dB values.
    #   K80* nasals: his murmur is the nasal pole (270 Hz, typical bandwidth 100, Table I)
    #   with F1 480 cancelled by the zero at 450; VOX's cascade stands the pole in as F1.
    #   Rows without K80 are not in his table and keep the earlier estimates.
    #   [onset -x dB] (v0.10, 2026-12-10): hiss/burst level turned down so a word's first
    #   consonant sits under its vowel (typical case 4 dB under, worst at least 1 dB under,
    #   A-weighted 10 ms peaks; measured by onset_check.py over every bank slot, RAW + EN).
    # nasals: low F1, damped and quieter
    "m": dict(kind="nasal", f=(270, 1270, 2130), bw=(100, 200, 200), voice=0.35, fric=None, ms=70),  # K80*
    "n": dict(kind="nasal", f=(270, 1340, 2470), bw=(100, 300, 300), voice=0.35, fric=None, ms=65),  # K80*
    "ŋ": dict(kind="nasal", f=(250, 2000, 2600), voice=0.35, fric=None, ms=70),
    "ɲ": dict(kind="nasal", f=(250, 2200, 2900), voice=0.35, fric=None, ms=70),
    # liquids and glides: vowel-like, short
    "l": dict(kind="liquid", f=(310, 1050, 2880), bw=(50, 100, 280), voice=0.425, fric=None, ms=60),  # K80 [onset -3.0 dB]
    "r": dict(kind="liquid", f=(310, 1060, 1380), bw=(70, 100, 120), voice=0.50, fric=None, ms=60),  # K80 (English r) [onset -1.6 dB]
    "j": dict(kind="glide", f=(260, 2070, 3020), bw=(40, 250, 500), voice=0.53, fric=None, ms=45),  # K80 [y] [onset -2.4 dB]
    "w": dict(kind="glide", f=(290, 610, 2150), bw=(50, 80, 60), voice=0.47, fric=None, ms=50),     # K80 [onset -3.4 dB]
    "ɥ": dict(kind="glide", f=(280, 1750, 2200), voice=0.7, fric=None, ms=45),
    # fricatives (voiced ones also voice)
    "f": dict(kind="fric", f=(340, 1100, 2080), bw=(200, 120, 150), voice=0.0, fric=(3000, 12000, 0.123), ms=90),  # K80, flat  [onset -3.3 dB]
    "v": dict(kind="fric", f=(220, 1100, 2080), bw=(60, 90, 120), voice=0.4, fric=(3000, 12000, 0.11), ms=70),  # K80, flat
    "θ": dict(kind="fric", f=(320, 1290, 2540), bw=(200, 90, 200), voice=0.0, fric=(3000, 12000, 0.14), ms=90),  # K80, flat
    "ð": dict(kind="fric", f=(270, 1290, 2540), bw=(60, 80, 170), voice=0.4, fric=(3000, 12000, 0.09), ms=60),  # K80, flat
    "s": dict(kind="fric", f=(320, 1390, 2530), bw=(200, 80, 200), voice=0.0, fric=(5500, 1500, 0.218), ms=100),  # K80; hiss above his 5 kHz: ours  [onset -8.8 dB]
    "z": dict(kind="fric", f=(240, 1390, 2530), bw=(70, 60, 180), voice=0.4, fric=(5500, 1500, 0.223), ms=80),  # K80; hiss above his 5 kHz: ours  [onset -3.9 dB]
    "ʃ": dict(kind="fric", f=(300, 1840, 2750), bw=(200, 100, 300), voice=0.0, fric=(2930, 490, 0.326), ms=100),  # K80  [onset -9.9 dB]
    "ʒ": dict(kind="fric", f=(220, 1840, 2750), bw=(70, 80, 280), voice=0.4, fric=(2930, 490, 0.343), ms=80),  # from K80 [sh] by the s->z change  [onset -4.7 dB]
    "x": dict(kind="fric", f=(300, 1600, 2500), voice=0.0, fric=(1600, 900, 0.45), ms=90),
    "h": dict(kind="h", f=None, voice=0.0, fric=None, ms=60),    # breath through next vowel
    # plosives: closure, then burst. f is the place "locus" the formants come from.
    "p": dict(kind="plos", f=(400, 1100, 2150), bw=(300, 150, 220), voice=0.0, fric=(3000, 12000, 0.193), ms=60, vot=15),  # K80, flat burst  [onset -4.4 dB]
    "b": dict(kind="plos", f=(200, 1100, 2150), bw=(60, 110, 130), voice=0.15, fric=(3000, 12000, 0.144), ms=50, vot=0),  # K80, flat burst  [onset -3.7 dB]
    "t": dict(kind="plos", f=(400, 1600, 2600), bw=(300, 120, 250), voice=0.0, fric=(4720, 1040, 0.358), ms=60, vot=20),  # K80  [onset -7.1 dB]
    "d": dict(kind="plos", f=(200, 1600, 2600), bw=(60, 100, 170), voice=0.15, fric=(3850, 690, 0.366), ms=50, vot=0),  # K80  [onset -5.0 dB]
    "k": dict(kind="plos", f=(300, 1990, 2850), bw=(250, 160, 330), voice=0.0, fric=(3060, 560, 0.370), ms=60, vot=25),  # K80 (before front vowels)  [onset -6.6 dB]
    "g": dict(kind="plos", f=(200, 1990, 2850), bw=(60, 150, 280), voice=0.15, fric=(3060, 520, 0.41), ms=50, vot=0),  # K80 (before front vowels) [onset -2.5 dB]
    "ʔ": dict(kind="plos", f=None, voice=0.0, fric=None, ms=40, vot=0),
    "dʱ": dict(kind="plos", f=(200, 1600, 2600), bw=(60, 100, 170), voice=0.15, fric=(3850, 690, 0.65), ms=50, vot=40),  # K80 [d]
    # affricates: plosive closure + fricative release
    "tʃ": dict(kind="affr", f=(350, 1800, 2820), bw=(200, 90, 300), voice=0.0, fric=(3510, 510, 0.343), ms=60, rel=70),  # K80  [onset -9.3 dB]
    "dʒ": dict(kind="affr", f=(260, 1800, 2820), bw=(60, 80, 270), voice=0.15, fric=(3510, 510, 0.66), ms=50, rel=50),  # K80
    "ts": dict(kind="affr", f=(400, 1600, 2600), bw=(300, 120, 250), voice=0.0, fric=(5500, 1500, 0.218), ms=60, rel=70),  # K80 [t] + our [s]  [onset -8.8 dB]
    # lip trill
    "ʙ": dict(kind="trill", f=(300, 800, 2200), voice=0.6, fric=None, ms=160),
    # accent versions (made by accents.py; not written in the banks). EST.
    "r_trill": dict(kind="trill", f=(400, 1400, 2500), voice=0.6, fric=None, ms=75),   # IT/RU rolled r
    "r_flap": dict(kind="liquid", f=(300, 1700, 2600), voice=0.3, fric=None, ms=22),   # JA flap
    "r_uvular": dict(kind="fric", f=(450, 1200, 2400), voice=0.5, fric=(1300, 900, 0.18), ms=60),  # FR/DE throaty r
    "l_dark": dict(kind="liquid", f=(360, 900, 2600), voice=0.6, fric=None, ms=60),    # RU hard l, EN final l
}

DEVOICED = "_0"    # suffix: a whispered vowel (Japanese "desu" -> "dess")

SOFT_F2 = 2200.0   # palatalised (ʲ) consonants pull F2 up toward this. EST.

# ---------------------------------------------------------------- coarticulation
# Locus idea (Delattre, Liberman & Cooper 1955; locus equations, Sussman et al. 1991):
# where F2/F3 sit during a consonant depends on the neighbouring vowel:
#     F_onset = locus + k * (F_vowel - locus)
# k near 1 = the consonant takes the vowel's shape (velars); k near 0 = fixed locus.
# The k values here are EST, chosen to follow the published pattern by place.
PLACE = {}
for _p, _syms in {
    "labial":   "p b m f v w ʙ",
    "dental":   "t d n s z θ ð l ts dʱ r_trill r_flap",
    "palatal":  "ʃ ʒ tʃ dʒ ɲ j ɥ",
    "velar":    "k g ŋ x",
}.items():
    for _s in _syms.split():
        PLACE[_s] = _p
# Makeup (dB) for a consonant sung on its own, in a slot with no vowel (HUMS "MMM", AIR
# "HHH", BEAT "KICK"): lifts its loudest 100 ms to 6 dB under a sung "ah", at most +20.
# Measured by solo_levels.py (2026-12-10, v0.10 model, after the onset and glide trims);
# Digivoice's own numbers.
SOLO_DB = {
    "m": 17.4, "n": 17.7, "ŋ": 17.4, "ɲ": 17.5, "l": 13.3, "r": 10.8, "j": 15.0, "w": 14.6,
    "ɥ": 12.5, "f": 6.1, "v": 7.3, "θ": 5.0, "ð": 9.7, "s": 6.2, "z": 6.1, "ʃ": 6.4,
    "ʒ": 6.0, "x": 1.8, "h": 20.0, "p": 12.5, "b": 14.0, "t": 14.0, "d": 13.9, "k": 15.6,
    "g": 13.8, "dʱ": 8.8, "tʃ": 7.2, "dʒ": 2.7, "ts": 7.6, "ʙ": 14.5, "r_trill": 6.1, "r_flap": 20.0,
    "r_uvular": 5.6, "l_dark": 4.0,
}                                   # ʔ left out: it is a silence, nothing to lift

LOCUS_K = {"labial": 0.7, "dental": 0.4, "palatal": 0.35, "velar": 0.85}

# Time constants (s, at RATE = 0.5) for the formants to reach the vowel after each
# kind of consonant. Plosive releases are fast, glides slow. EST.
RELEASE_TAU = {"plos": 0.010, "affr": 0.012, "nasal": 0.014, "fric": 0.016,
               "h": 0.010, "liquid": 0.028, "glide": 0.040, "trill": 0.020}


def vowel_formants(sym):
    f1, f2, f3, _ = VOWELS[sym.replace(DEVOICED, "")]
    return (float(f1), float(f2), float(f3))


def is_vowel(base):
    base = base.replace(DEVOICED, "")
    return base in VOWELS or base in DIPHTHONGS
