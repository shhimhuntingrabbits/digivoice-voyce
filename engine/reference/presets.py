"""Digivoice VOX: the two proposed presets (docs/vox_presets_proposal.md), and a demo of
each. PROPOSED: the owner confirms or changes them by ear.

VOX       poly, lean: the model's own defaults (knob_defaults), nothing added.
VOX SOLO  mono lead, richest: five formants, one singer (spreads low), delayed vibrato,
          a small scoop and a little more breath and consonant.
VOX IDOL  (2026-12-10, owner's request) J-pop / K-pop synthetic-singer lead, in the style
          of singing synthesizers such as Vocaloid (name not used: Yamaha's trademark).
          Young, bright and very clean: small throat, almost no breath, crisp short
          consonants, fast vowel changes, steady pitch with a light pitch snap, late even
          vibrato. Mono lead; LANG JA for J-pop, EN with ROBO up for a K-pop auto-tune
          sheen (there is no Korean accent yet).

Run:  python engine\\reference\\presets.py
Writes a NEW folder engine\\reference\\renders\\<yymmdd-HHMMSS>_presets\\ each run.
"""
import math
import os
import time

import vox_ref as V

PRESETS = {
    "VOX": {},                                   # = knob_defaults()
    "VOX SOLO": dict(
        qual=5,                                  # 5 resonators: the one voice can afford it
        pspr=0.05, fspr=0.1, tspr=0.0, vspr=0.15,  # one singer: notes differ only slightly
        vib=0.35, vdly=0.45, vrat=0.42,          # vibrato blooms after the note settles
        scop=0.07,                               # a small scoop into each note
        air=V.brth_to_air(0.2), cons=0.533, tens=0.53, res=0.54,   # v0.15: AIR = old BRTH 0.2
        # (scop brth cons tens res re-expressed 2026-12-10 after those knobs were
        #  widened, so the sound the owner approved stays: were 0.12 0.15 0.6 0.55 0.55)
        atk=0.12, glid=0.4, tail=0.5,            # v0.13: HOLD at max (follows the key; was 0.62)
    ),
    "VOX IDOL": dict(
        lang=4,                                  # JA (RAW EN FR IT JA DE RU)
        size=0.8, strk=0.3,                      # small, young throat (formants ~1.19x), a bit smaller up high
        air=0.0,                                 # v0.15 AIR (was BRTH 0, WHSP 0): almost no breath (v0.12: SIZE adds a little for a woman)
        cons=0.45, rate=0.62,                    # crisp, short consonants
        atk=0.05, glid=0.15, tail=0.3,           # quick onsets and vowel changes
        vib=0.18, vrat=0.55, vdly=0.5,           # late, even vibrato (~6 Hz) on long notes
        scop=0.03,                               # a tiny lift into each note
        robo=0.2,                                # light pitch snap and less human wobble
        tens=0.6, tilt=0.63, res=0.58, nasl=0.1, # bright, focused, a touch of nasal edge
        qual=5,
        pspr=0.0, fspr=0.0, tspr=0.0, vspr=0.0, drft=0.08,   # one steady singer
    ),
}


def preset(name, **over):
    """Full knob set for a preset, with any overrides."""
    k = V.knob_defaults()
    k.update(PRESETS[name])
    k.update(over)
    return k


def main():
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "renders",
                       time.strftime("%y%m%d-%H%M%S") + "_presets")
    os.makedirs(out)                             # a new folder every run
    # VOX: four-voice chords on CHOR / POP (pads and backing vocals)
    chords = [(0.0, (48, 55, 60, 64), "CHOR", 1), (1.6, (45, 52, 57, 60), "CHOR", 8),
              (3.2, (41, 48, 53, 57), "POP", 1), (4.8, (43, 50, 55, 59), "POP", 13)]
    notes = [dict(start=t, bank=b, syl=s, note=n, knobs=preset("VOX"), len=0.75)
             for t, ns, b, s in chords for n in ns]           # v0.13: key held 0.75 s
    V.write_wav(os.path.join(out, "VOX_chords.wav"), V.render(notes, 6.8), normalise_to=0.89)
    # VOX SOLO: a lead line on WORD (one voice at a time)
    line = [(0.0, 60, "WORD", 1), (0.7, 62, "WORD", 14), (1.4, 64, "WORD", 15), (2.4, 67, "WORD", 16),
            (3.6, 65, "WORD", 19), (4.3, 64, "WORD", 12), (5.0, 62, "WORD", 8)]
    for name in ("VOX", "VOX SOLO"):
        notes = [dict(start=t, bank=b, syl=s, note=n, knobs=preset(name), len=0.6)
                 for t, n, b, s in line]                      # v0.13: key held 0.6 s
        fn = name.replace(" ", "_") + "_lead.wav"
        V.write_wav(os.path.join(out, fn), V.render(notes, 6.6), normalise_to=0.89)
    # VOX IDOL: an original 4-bar line at 150 bpm on POP syllables, JA; then EN with ROBO
    # up (K-pop auto-tune sheen); then VOX SOLO on the same line for comparison.
    e = 0.2                                      # an eighth note at 150 bpm
    idol = [(76, 11, 1), (78, 11, 1), (80, 13, 2), (83, 7, 2), (80, 13, 1), (78, 11, 1),
            (80, 1, 4), (76, 13, 2), (78, 9, 2),
            (76, 11, 1), (78, 11, 1), (80, 13, 1), (85, 2, 2), (83, 13, 1), (80, 11, 1), (81, 3, 1),
            (80, 2, 6)]                          # (note, POP slot, eighths): NA LA YEAH OOH HEY AAH OH
    for fn, name, over in (("VOX_IDOL_JA.wav", "VOX IDOL", {}),
                           ("VOX_IDOL_EN_autotune.wav", "VOX IDOL", dict(lang=1, robo=0.45)),
                           ("VOX_SOLO_same_line.wav", "VOX SOLO", {})):
        notes, t = [], 0.0
        for n, sl, ln in idol:
            dur = ln * e
            notes.append(dict(start=t, bank="POP", syl=sl, note=n, knobs=preset(name, **over),
                              len=0.9 * dur))                 # v0.13: key up just before the next note
            t += dur
        V.write_wav(os.path.join(out, fn), V.render(notes, t + 0.8), normalise_to=0.89)
    print("Wrote", out)


if __name__ == "__main__":
    main()
