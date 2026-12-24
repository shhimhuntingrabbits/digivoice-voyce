"""Digivoice VOX reference model: LANG accents.

Written for Digivoice (AGPL-3.0-or-later). Spec: docs/vox_engine_spec.md, "LANG".

LANG is an accent, not a folder (decided): the banks are written once in neutral
phonemes, and at NOTE START a small table turns each phoneme into this language's
version. Nothing here runs per sample. Every language has a fallback for every
phoneme it lacks, so all 512 entries can be sung in all 7 settings.

The rules are written from general phonetics knowledge of each language (what sounds
it has, and well-known patterns such as English aspiration, Russian vowel reduction,
German and Russian final devoicing, Japanese vowel insertion and devoicing), following
the accent notes in data/banks/phonemes.csv. They are NOT taken from a published
table. Vowel FORMANT values per language are still the shared table in phones.py;
per-language formant tables: phones.LANG_VOWELS (FR so far; sources in docs/formant_sources.md).
"""
from phones import (DEVOICED, DIPHTHONGS, LANG_TAG, LANG_VOWELS, TILDE, VOWELS, is_vowel,
                    split_token, tokenize, untag)

LANGS = ["RAW", "EN", "FR", "IT", "JA", "DE", "RU"]       # LANG 0..6, shown on screen

VOICED_TO_VOICELESS = {"b": "p", "d": "t", "g": "k", "v": "f", "z": "s", "ʒ": "ʃ", "dʒ": "tʃ"}
VOICELESS = {"p", "t", "k", "f", "s", "ʃ", "x", "h", "θ", "tʃ", "ts"}
BACK_VOWELS = {"a", "ɑ", "o", "ɔ", "u", "ʊ", "ɯ", "ə", "ʌ", "ɒ", "aɪ", "aʊ", "oʊ", "ɔɪ"}

# Per language:
#   sub        base phoneme -> list of tokens (fallbacks and accent versions)
#   stressed   extra substitutions in stressed syllables only
#   unstressed extra substitutions in unstressed syllables only (vowel reduction)
#   soft       keep palatalised consonants (Cʲ); otherwise Cʲ -> C (+ j before a, o, u)
#   nasal      keep nasal vowels; otherwise Ṽ -> V + n
#   asp        multiplier on the aspiration after p, t, k
#   u_dur      unstressed vowel length (stressed = 0.2 s at RATE noon)
#   u_mix      how far unstressed vowels lean toward schwa
#   devoice    voiced obstruents become voiceless at the end of a syllable
#   coda       substitutions when the sound closes a syllable (no vowel after it in it)
ACCENTS = {
    "RAW": dict(sub={}, stressed={}, unstressed={}, soft=True, nasal=True, asp=1.0,
                u_dur=0.12, u_mix=0.25, devoice=False, coda={}),
    "EN": dict(
        sub={"x": ["k"], "y": ["u"], "ø": ["ɚ"], "œ": ["ʌ"], "ɨ": ["ɪ"], "ɯ": ["u"],
             "ɲ": ["n", "j"], "ɐ": ["ʌ"]},
        stressed={"e": ["eɪ"], "o": ["oʊ"]},
        unstressed={"a": ["ə"], "ɑ": ["ə"], "ɛ": ["ə"], "e": ["ə"], "ɔ": ["ə"], "o": ["ə"],
                    "ʌ": ["ə"], "æ": ["ə"], "ɒ": ["ə"], "i": ["ɪ"], "u": ["ʊ"]},
        soft=False, nasal=False, asp=2.5, u_dur=0.10, u_mix=0.0, devoice=False,
        coda={"l": ["l_dark"]}),
    "FR": dict(
        sub={"h": [], "θ": ["s"], "ð": ["z"], "ʌ": ["œ"], "æ": ["a"], "ɪ": ["i"], "ʊ": ["u"],
             "ɚ": ["œ", "r_uvular"], "ɨ": ["i"], "ɯ": ["u"], "x": ["r_uvular"], "r": ["r_uvular"],
             "ɑ": ["a"], "ɒ": ["ɔ"], "ɐ": ["a"],
             "aɪ": ["a", "j"], "aʊ": ["a", "w"], "ɔɪ": ["ɔ", "j"], "eɪ": ["e"], "oʊ": ["o"]},
        stressed={}, unstressed={}, soft=False, nasal=True, asp=0.3,
        u_dur=0.19, u_mix=0.0, devoice=False, coda={}),
    "IT": dict(
        sub={"h": [], "θ": ["t"], "ð": ["d"], "ʌ": ["a"], "æ": ["ɛ"], "ɪ": ["i"], "ʊ": ["u"],
             "ə": ["e"], "ɚ": ["e", "r_trill"], "y": ["u"], "ø": ["e"], "œ": ["ɛ"], "ɨ": ["i"],
             "ɯ": ["u"], "x": ["k"], "ʒ": ["dʒ"], "r": ["r_trill"], "ɑ": ["a"], "ɒ": ["ɔ"],
             "ɐ": ["a"], "eɪ": ["e", "i"], "oʊ": ["o"]},
        stressed={}, unstressed={}, soft=False, nasal=False, asp=0.3,
        u_dur=0.17, u_mix=0.0, devoice=False, coda={}),
    "JA": dict(
        sub={"u": ["ɯ"], "ʊ": ["ɯ"], "y": ["ɯ"], "ɨ": ["ɯ"], "l": ["r_flap"], "r": ["r_flap"],
             "θ": ["s"], "ð": ["z"], "v": ["b"], "ʌ": ["a"], "æ": ["a"], "ɑ": ["a"], "ɪ": ["i"],
             "ə": ["a"], "ɚ": ["a"], "ø": ["e"], "œ": ["e"], "ɛ": ["e"], "ɔ": ["o"], "ɒ": ["o"],
             "ɐ": ["a"], "x": ["h"], "ʒ": ["dʒ"], "ŋ": ["n"], "ɲ": ["n", "j"],
             "aɪ": ["a", "i"], "aʊ": ["a", "o"], "ɔɪ": ["o", "i"], "eɪ": ["e", "i"], "oʊ": ["o", "ɯ"]},
        stressed={}, unstressed={}, soft=False, nasal=False, asp=0.5,
        u_dur=0.18, u_mix=0.0, devoice=False, coda={"m": ["n"]}),
    "DE": dict(
        sub={"w": ["v"], "θ": ["s"], "ð": ["z"], "ʌ": ["a"], "æ": ["ɛ"], "ɚ": ["ɐ"], "ɨ": ["i"],
             "ɯ": ["u"], "r": ["r_uvular"], "ɑ": ["a"], "ɒ": ["ɔ"], "eɪ": ["e"], "oʊ": ["o"],
             "ʒ": ["ʃ"], "ɲ": ["n", "j"]},
        stressed={}, unstressed={"e": ["ə"], "ɛ": ["ə"]},
        soft=False, nasal=False, asp=2.0, u_dur=0.12, u_mix=0.15, devoice=True,
        coda={"r_uvular": ["ɐ"]}),
    "RU": dict(
        sub={"h": ["x"], "θ": ["s"], "ð": ["z"], "w": ["v"], "ʌ": ["a"], "æ": ["e"], "ɪ": ["i"],
             "ʊ": ["u"], "ə": ["a"], "ɚ": ["a", "r_trill"], "y": ["u"], "ø": ["e"], "œ": ["e"],
             "ɯ": ["ɨ"], "ɑ": ["a"], "ɒ": ["o"], "ɔ": ["o"], "ɛ": ["e"], "ŋ": ["n"], "ɐ": ["a"],
             "r": ["r_trill"], "l": ["l_dark"],
             "aɪ": ["a", "j"], "ɔɪ": ["o", "j"], "eɪ": ["e", "j"], "aʊ": ["a", "u"], "oʊ": ["o"]},
        stressed={}, unstressed={"o": ["a"], "e": ["i"]},
        soft=True, nasal=False, asp=0.3, u_dur=0.11, u_mix=0.3, devoice=True, coda={}),
}
# Russian soft l is a clear l, not the hard (dark) one.
SOFT_KEEP = {"RU": {"l_dark": "l"}}


def _vowel_base(tok):
    return is_vowel(split_token(tok)[0])


def apply_accent(ipa, stress, lang):
    """Neutral bank entry -> (list of syllables as token lists, stress) in this accent."""
    acc = ACCENTS[lang]
    sylls = [s.strip() for s in ipa.split(".")]
    stress = (stress + "S" * len(sylls))[:len(sylls)]
    out = []
    for si, syl in enumerate(sylls):
        stressed = stress[si] == "S"
        toks = []
        for tok in tokenize(syl):
            b, soft, long_, nasal = split_token(tok)
            extra = acc["stressed"] if stressed else acc["unstressed"]
            rep = extra.get(b, acc["sub"].get(b, [b]))
            if not rep:                                    # dropped (e.g. h in FR/IT)
                continue
            rep = list(rep)
            if soft:
                if acc["soft"]:
                    rep[-1] = SOFT_KEEP.get(lang, {}).get(rep[-1], rep[-1]) + "ʲ"
                else:
                    rep.append("j_soft")                   # Cʲ -> C (+ j before a back vowel, below)
            if nasal:
                if acc["nasal"]:
                    rep[0] = rep[0] + TILDE
                else:
                    rep.append("n")
            if long_:
                rep[-1] = rep[-1] + "ː"
            toks.extend(rep)
        out.append(toks)
    if lang == "RAW":                                      # RAW = exactly as written
        return out, stress

    # context rules over each syllable
    for si, toks in enumerate(out):
        # a softness 'j' is only heard before a back vowel ("svya"); a written j before i/e is not heard
        res = []
        for i, t in enumerate(toks):
            nb = split_token(toks[i + 1])[0] if i + 1 < len(toks) else None
            if t == "j_soft":
                if nb in BACK_VOWELS:
                    res.append("j")
                continue
            if t == "j" and nb in ("i", "ɪ", "e", "ɛ"):
                continue
            res.append(t)
        toks[:] = res
        # coda: a consonant with no vowel after it in the syllable
        last_v = max([i for i, t in enumerate(toks) if _vowel_base(t)], default=-1)
        for i in range(last_v + 1, len(toks)):
            if last_v < 0:
                break
            b = split_token(toks[i])[0]
            if b in acc["coda"]:
                toks[i:i + 1] = acc["coda"][b][:1]
            if acc["devoice"] and i == len(toks) - 1:
                b = split_token(toks[i])[0]
                if b in VOICED_TO_VOICELESS:
                    toks[i] = toks[i].replace(b, VOICED_TO_VOICELESS[b], 1)

    if lang == "JA":
        out = [_japanese(toks) for toks in out]
    if lang in LANG_VOWELS:                                # this language's measured vowels
        out = [[_tag(t, lang, toks[k - 1] if k else "") for k, t in enumerate(toks)]
               for toks in out]
    return out, stress


def _tag(tok, lang, prev=""):
    """'a' -> 'a@FR' when the language has its own value for the vowel (modifiers kept).
    Russian: after a soft consonant (Cʲ or j) the soft-context row "RS" is used."""
    b = split_token(tok)[0]
    core = b.replace(DEVOICED, "")
    if lang == "RU" and ("ʲ" in prev or prev in ("j", "j_soft")) and core in LANG_VOWELS["RS"]:
        lang = "RS"
    if core in DIPHTHONGS or core not in LANG_VOWELS[lang]:
        return tok
    return tok.replace(core, core + LANG_TAG + lang, 1)


# Japanese: consonant + vowel syllables. A consonant not followed by a vowel gets one
# (o after t/d, i after ch/j, else u), except a final n. Some sounds change before i/u.
_JA_BEFORE_I = {"s": "ʃ", "z": "dʒ", "t": "tʃ", "d": "dʒ", "h": "ʃ"}   # si -> shi, ti -> chi ...
_JA_BEFORE_U = {"t": "ts", "d": "z", "h": "f"}                         # tu -> tsu, hu -> fu


def _japanese(toks):
    out = []
    for i, t in enumerate(toks):
        b = split_token(t)[0]
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        nb = split_token(nxt)[0] if nxt else None
        if _vowel_base(t):
            out.append(t)
            continue
        if nb in ("i",) and b in _JA_BEFORE_I:
            t = t.replace(b, _JA_BEFORE_I[b], 1)
        elif nb == "ɯ" and b in _JA_BEFORE_U:
            t = t.replace(b, _JA_BEFORE_U[b], 1)
        out.append(t)
        b = split_token(t)[0]
        if nxt is None or not _vowel_base(nxt):
            if b == "n" and (nxt is None):
                continue                                   # moraic n
            if b in ("n", "j", "w") and nxt is not None:
                continue
            v = "o" if b in ("t", "d") else ("i" if b in ("tʃ", "dʒ") else "ɯ")
            # devoice the added vowel between voiceless sounds or at the end
            nxt_b = split_token(nxt)[0] if nxt else None
            if v in ("ɯ", "i") and b in VOICELESS and (nxt is None or nxt_b in VOICELESS):
                v += "_0"
            out.append(v)
    return out


def describe(ipa, stress, lang):
    """Readable form, for checks and the spec: 'kʲ.ri' -> 'k ɯ . r_flap i'."""
    sylls, _ = apply_accent(ipa, stress, lang)
    return " . ".join(" ".join(untag(t) for t in s) for s in sylls)


assert all(k in ACCENTS for k in LANGS)
_ = (DIPHTHONGS, VOWELS)                                   # inventories the fallbacks map into
