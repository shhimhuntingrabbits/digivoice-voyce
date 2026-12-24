# Voyce's knobs: the 16 it has, and what VOX could lend it (2026-12-20)

Voyce is the new synth; VOX is the first, abandoned engine. Asked for by the owner on 2026-12-20. **The first section is what you decided. Parts 1 and 2 are the list and the proposal you chose from.**

**In short:** all 16 knobs work in the PC version. You added a third page with eight VOX knobs (RAND, RATE, VRAT, VDLY, STRK, OPEN, GRWL, ROBO), and SCOP and DRFT reach further. That makes 24 knobs; 16 of the machine's 40 places stay free. By estimate the new ones add almost no load.

## Decided by the owner, 2026-12-22: the order on the pages, and SING

**This is what is built (stage 3).** 24 knobs. Only the places on the screen changed: every knob keeps its saved place, range, rest and meaning. Where the sections below show another order, this one counts.

| Page | Top row | Bottom row |
|---|---|---|
| 1 | VOICE, SYL, SIZE, TONE | RAND, CONS, VOWL, PTCH |
| 2 | ATK, GLID, TAIL, SPRD | SING, RATE, SCOP, VELO |
| 3 | VIB, VRAT, VDLY, DRFT | STRK, OPEN, GRWL, ROBO |

**SING** (place 29, AIR's old one): how many of a choir sing the note. 0 one singer, 64 about half, 127 all of them, where it rests. Read when a note starts. Choir and Big Choir only. Page + YES on page 1 now also turns RAND and VOWL, and no longer VELO.

## Decided by the owner, 2026-12-20

**All eight knobs go on page 3, and SCOP and DRFT reach further.** Voyce now has 24 knobs on three pages (23 since AIR was removed later the same day). All are in the PC reference; nothing is on the chip. Where the two parts below say "now" or "suggestion", they show the state before this.

| Page 3 | Place | 0 | Rest | 127 |
|---|---|---|---|---|
| **RAND** | 36 | always SYL | 0 | any name in the voice's list |
| **RATE** | 53 | consonants half as fast, and up to 120 ms before the vowel | 64 (60 ms) | twice as fast, up to 30 ms |
| **VRAT** | 34 | about 3 swings a second | 64 (about 5) | about 9 |
| **VDLY** | 57 | vibrato at once | 36 (0.45 s) | 1.6 s |
| **STRK** | 46 | off | 0 | mouth 12 % bigger or smaller an octave |
| **OPEN** | 60 | off | 0 | from OO to the vowel in 0.6 s |
| **GRWL** | 59 | off | 0 | full growl |
| **ROBO** | 38 | off | 0 | steady pitch, frozen mouth |

- **SCOP:** 0 to 64 as before; from 64 on it grows to 7 semitones, and takes longer to arrive. The top half also works in Classic.
- **DRFT:** 0 to 64 as before (3 cents); from 64 on it grows to 20 cents.
- RAND and RATE are read when a note starts; the others can move while it sounds. The places are VOX's own for the same knobs; STRK sits at 46 instead of 62, because 62 to 64 cannot be LFO targets.

**Checked** (`checks_261220-a/page3_knobs.md`): with page 3 at rest and SCOP and DRFT at 64 or below, the sound is the same as before, 1,440,000 samples, 0 differ. Every new knob measured or counted to do its job; no new clicks (-52 dB or quieter). With every knob jumping at random on
16 notes nothing breaks. Estimated load: at most 0.7 points more on 16 notes, OPEN 2 to 4 on single voices while it opens.
**To hear:** `engine/reference/renders/261220-134542_voyce_player/voyce_demos.html` (one page with all demos), or the WAVs in `261220-134242_voyce_page3/`.

## Part 1: the 16 knobs

All are in the PC reference (`engine/samples/voice_chip_261220/vc_ref.py`), none on the chip yet. Every knob runs 0 to 127. "Rest" is where it changes nothing.
**Not decided yet:** the value each ready-made voice gives to the other 15 knobs when you turn VOICE (stage 5).

### Page 1

| Knob | What it does | Range | Rest | Voices |
|---|---|---|---|---|
| **VOICE** | Who sings: Classic, Scat, Scat F, Bass, Choir, Big Choir. Will set the other knobs too (stage 5) | 6 names | | |
| **SYL** | The syllable. Each voice has its own list | Scat and Scat F 28 names, Bass 13, Choir, Big Choir and Classic 16 | | all |
| **SIZE** | Size of the mouth. Left smaller and brighter, right bigger and deeper (VOX turned the other way) | 20 % smaller to 24 % bigger | 64 | all |
| **TONE** | Left darker, right brighter | darker: down to about 250 Hz; brighter: up to about 7 dB more top | 64 | all |
| **AIR** | **Removed by the owner, 2026-12-20 (sounded mostly like noise). Place 29 is free.** Was: breath. First half adds breath, second half takes the voice away until it whispers | none to whisper | 0 | all. New in stage 1; you have not heard it yet |
| **CONS** | How loud the consonants are | 16 dB softer to 16 dB louder | 64 | all; nothing on AH, OOH and the like |
| **VELO** | How much key velocity changes the loudness | 0: not at all; 64: velocity 1 is 12 dB softer than 100; 127: twice that | 0 | all |
| **PTCH** | Tuning; also the target for an LFO on pitch | 12 semitones down to 12 up | 64 | all |

### Page 2

| Knob | What it does | Range | Rest | Voices |
|---|---|---|---|---|
| **ATK** | Fade-in | as recorded, then 4 ms to 1 s | 0 | all |
| **GLID** | How fast the mouth moves inside a syllable. Not a slide between notes; that is the Digitone's portamento | 4 times faster to 4 times slower | 64 | syllables that move: WAH, WOW, DAY, HEY, DOOWAH |
| **TAIL** | Fade-out after the key comes up | almost nothing to 2.7 s; 70 ms in the middle, 140 ms at 76 | 76 since 2026-12-22 (was 64). Voyce also sets the AMP page's REL to 100 and SUS to 127 | all, but not syllables that close (BOP, DOOT, DOOM) |
| **SCOP** | The note starts a little low and slides up | 0 to 40 or 50 cents (half a semitone) | 0 | all but Classic, where it does nothing now |
| **VIB** | Vibrato depth; begins after 0.45 s | 0 to 50 cents | 0 | all; choirs always have a little (10 cents) |
| **DRFT** | Slow wandering of the pitch | 0 to 6 cents | 0 | all; the singers' own small wobble stays |
| **SPRD** | How far apart the singers are in pitch and time | 0 to twice as designed (at 64: up to 26 cents and 40 ms) | 64 = as designed | Choir and Big Choir only |
| **VOWL** | Leans the vowel: left towards EE, right towards OO (VOX turned the other way) | two steps along EE EH AH OH OO | 64 | all. Bass has no EE or EH, so left stops at AH |

The approved sound has SCOP, DRFT, VELO and SPRD at 64.

**Two ranges I would widen, with no new knob:**
- **SCOP.** In VOX you found 4 semitones too subtle and went to 7. Voyce's whole knob reaches half a semitone. Suggestion: the left half as now, the right half up to 7 semitones, and make it work in Classic. Demo `SCOP`.
- **DRFT.** VOX reached about 15 cents, Voyce 6. Suggestion: the right half up to 20.

## Part 2: what VOX could lend

**Space.** The machine has 5 pages of 8, all 40 places saved and reaching the chip (checked for VOX on 2026-12-15). The panel uses 16, so 24 are free. What really limits us: load at 96 singers, and a panel you can still read. So I suggest **one** page, not three.

### Suggested page 3

Load is what a 16-note chord gains by my estimate (`vc_extra.py`), not a measurement. Best first.

| Knob | What it would do in Voyce | Load | Why |
|---|---|---|---|
| **RAND** | Each note picks a syllable at random, from SYL up to so many names further | none | The most useful for scat: a line of notes sings by itself |
| **RATE** | Speed of the consonants, half to double. Faster also brings the vowel closer to the key: NO from 133 ms to 67 | none while held | Could answer stage 1's question about late vowels, and let each track choose. It does not change SHOO, SKEE, HEY and the closing P and T |
| **VRAT** | Vibrato speed, about 3 to 9 a second | none | Vibrato is fixed at about 5 a second now |
| **VDLY** | When the vibrato begins, 0 to 1.5 s | none | Short notes get no vibrato at all now |
| **STRK** | The mouth follows the note: low notes a bigger singer, high notes a smaller one | at most 0.2 points | Chords sound like different people, and one voice carries further up and down |
| **GRWL** | Growl: every other pulse weaker, so an octave below rumbles along | about 0.1 | A strong new colour. It suits the method very well |
| **OPEN** | Each note opens from OO to its own vowel | Choir none; Scat 2 to 4 while it opens | Good for pads. An LFO cannot start again with every note of a chord |
| **ROBO** | Dead steady pitch and one frozen mouth | about 0.2 | A robot from real voices. Classic is near it already, so it is the first to drop |

**The memory** they need is a few numbers a note or a singer, with about 15 KB expected to come free (plan, section 2). **The real cost** is more code to write and check in stage 3, eight more values in each ready-made voice, and one more page on the screen.

### Possible, but I would leave them out

| Knob | Why not |
|---|---|
| **FRY** (creak) | Cheap and works (demo). Only good on low notes, and close to GRWL |
| **LOOP** (repeats the syllable) | Possible, but every repeat starts all singers again, the dearest moment. Notes in the sequencer do the same |
| **SLOP** (notes land off pitch) | Cheap. A wider SCOP and DRFT cover most of it |
| **NASL** (through the nose) | One more filter a note, about 0.7 points for 16 notes. The recordings have real M and N already |
| **AGE** (old singer) | A mix of vibrato, breath and drift. VRAT, VIB, AIR and DRFT get you there |
| **WNDR** (wandering mouth) | The recordings wander by themselves |
| **SCAN** (walks through the vowels) | VOWL with an LFO does this |
| **FSPR, TSPR, VSPR** (sizes, timing, vibrato of the singers) | Timing is in SPRD. Sizes and vibrato differ already in the voice's hidden part |

### Do not fit

| Knob | Why |
|---|---|
| **SRC** (saw, square) | There is no sound source to swap: the voice itself is the recording |
| **TENS, RES** (tense voice, ringing mouth) | These change how the voice is built up inside. In a recording that is already fixed. TONE does a small part of it |
| **LANG, BANK** | You decided: no French, and each voice has its own list |
| **TYPE** | Became VOICE |
| **QUAL** | Counted VOX's filters. Voyce has none. Its quality against load is the number of singers, and that belongs to the voice |

The other VOX knobs (SYL, SIZE, AIR, CONS, VELO, ATK, GLID, TAIL, SCOP, VIB, TILT as TONE, PTCH, DRFT, PSPR as SPRD, VOWL) are in the 16 already.

## Hear them

`engine/reference/renders/261220-122703_voyce_extra_knobs/`: ten short files, one a knob; `README.txt` says what plays when. Nobody has listened yet.

**Checked on the PC** (`engine/samples/voice_chip_261220/checks_261220-a/extra_knobs.md`): with all of them at rest the sound is the same, sample for sample, in all ten scenes. Measured to do what they say: vibrato 3.2, 5.3 and 8.5 a second; vibrato delay; vowel 266, 133 and 67 ms after
the key; growl's lower octave from -46 to -3 dB; STRK and OPEN move the tone the right way. RAND, FRY, ROBO and the wide SCOP only ran without faults.

## Your choices

Answered: see the top. The sounds in the bank do not change.

Sources: chip plan section 5, `docs/voice_synth_plan_261219.md` "Panel", `docs/vox_engine_spec.md`, `docs/knob_review.md`, `docs/test_sheets/high_notes_261220_results.md`. Code: `engine/samples/voice_chip_261220/vc_extra.py`, `check_extra.py`. Voice data: VocalSet (CC BY 4.0).
