# Voyce stage 1: final sounds and the chip-shaped reference (2026-12-20)

Stage 1 of `docs/voice_synth_chip_plan_261220.md`. PC only: no chip code, no firmware, nothing for the instrument. Nobody has listened yet.

**In short:** the small sound bank and the synth written the way the chip will do it both work on the PC. Speech recognisers understand the new version as well as today's. Two things need attention:
on the instrument a vowel comes up to 0.14 s after the key, and big Choir chords are now estimated right at the 70 % load limit, 5 to 8 points more than the plan said.

## To hear

`engine/reference/renders/261220-121833_chip_shaped_voices/`, 20 short files. `README.txt` there says what to listen for.

## The owner's ears (2026-12-20, afternoon)

| # | Question | Answer |
|---|---|---|
| 1 | Small sounds | **Scat, Bass and Choir sound good.** Scat F and Classic: no comment yet |
| 2 | Bigger mouth for low Bass | **Yes** |
| 3 | Big Choir | **20 sounds better than 8**, but you want more than 4 notes. Asked about 14. **Open:** A/B of 20 against 14 below |
| 4 | Choir joins for the chip | **Accepted**: some changes are abrupt, but it is OK |
| 5 | AIR | **Mostly sounds like noise; you are not sure a breath knob is needed.** **Open:** keep it or remove it |
| 6 | Consonants | **Short (at most 60 ms before the vowel) is OK.** Now the reference's default (`short=60`) |
| | Page 3 knobs | **All fine**, already in the reference (`docs/voyce_knobs_261220.md`) |

**Big Choir already plays more than 4 notes.** Up to 16 notes, with fewer singers on each note as notes are added, because no more than 96 sing at once. 20 and 14 sound different only on chords of up to 6 notes:

| Notes | Singers a note, Big Choir 20 | Big Choir 14 | Load held, 20 / 14 (estimate) |
|---|---|---|---|
| 4 | 20 | 14 | 54.6 / 48.8 |
| 5 | 19 | 14 | |
| 6 | 16 | 14 | 60.9 / 57.7 |
| 8 | 12 | 12 | 63.2 / 63.2 |
| 12 | 8 | 8 | |
| 16 | 6 | 6 | |

To hear: `engine/reference/renders/261220-141539_big_choir_player/big_choir_14_or_20.html` (4-, 6- and 8-note chords; WAVs in `261220-141522_big_choir_14_or_20/`, `big_choir_size.py`, table `checks_261220-a/big_choir_14_or_20.md`).
14 does not let you play more notes. It costs less load on small chords. On big chords both give the same.

**AIR, the options:** (a) **remove it** (my suggestion: the knob and its work go, and the place stays free); (b) keep it as it is; (c) later, breath made from VocalSet's own breathy recordings. That would sound real, but it needs a second set of sounds, about as much storage again for each voice that has it.
HEY's breath and the H are separate from AIR and stay either way.

**Decided later the same afternoon:** **AIR removed** (place 29 free; with AIR at 0 the sound is unchanged, `checks_261220-a/no_air.md`: 1,152,000 samples, 0 differ). **Big Choir keeps 20 singers**, as long as it can be implemented well (stage 3 measures it; 8 stays the fallback).
RATE now also stretches the 60 ms limit: the vowel of NO comes 121, 60 or 30 ms after the key at RATE 0, 64, 127. Still not judged: **Scat F** and **Classic** (page `engine/reference/renders/261220-161255_classic_scatf_player/classic_and_scat_f.html`).

## Before a test build with all voices (2026-12-20, late afternoon)

The four parts do not fit one update, so the order stays as planned:
1. **Stage 2:** a build that stores the four parts on the +Drive and reads them back. It does not sing the new voices yet. Four installs, one per part. Back up your projects first.
2. **Stage 3:** the build that sings Scat, Scat F, Bass, Choir and Big Choir with the 23 knobs, read from the +Drive.

**Owner, 2026-12-20: Scat F and Classic sound fine, so all five voices of the bank are approved; Classic stays in stage 4.** The bank `voice_chip_bank_261220-120445` is final for stage 2.
Defaults unless the owner says otherwise: the two pages no longer used are hidden if the firmware allows, otherwise left blank; VOICE picks the voice but does not yet set the other knobs (that is stage 5).

## Decisions for the owner

| # | Question | Files | My suggestion |
|---|---|---|---|
| 1 | Are the small sounds good enough? | `a1` to `a4` | Yes by the measurements; your ears decide |
| 2 | Bigger mouth for low Bass notes? | `b` | Yes: no real gaps down to about note 35, much smaller ones at 33 |
| 3 | Big Choir with 20 singers or 8? | `c1`, `c2` | 20, if you hear no singers come and go |
| 4 | Is the cheap way of joining choir sounds all right? | `d` | Yes. The full cross-fade costs up to 13 points more at the worst moment |
| 5 | Is AIR right? | `e1`, `e2` | |
| 6 | Consonants as recorded, or at most 60 ms before the vowel? | `f` | 60 ms, if LA, NO and SKEE stay clear |

## What was made

**The bank**, `data/voice_packs/voice_chip_bank_261220-120445/`: four parts of 159 to 162 KB, **643 KB** in all, for Scat, Scat F, Bass, Choir and Classic. No French.

| | Scat | Scat F | Bass | Classic | Choir and Big Choir |
|---|---|---|---|---|---|
| KB | 145 | 149 | 69 | 45 | 235 |
| In part | 1 | 2 | 3 | 3 | all four |

The plan said about 605. The rest is pulse places (three bytes each), headers and the one-shot sounds, which the plan's count left out. The parts still fit: there is room for about 185 KB in an update.
Choir sings only when all four parts are installed.

**The reference**, `engine/samples/voice_chip_261220/vc_ref.py`: all 16 knobs, all six voices, and the pool of 128 singers with at most 96 singing. `README.md` there lists what differs on purpose from the approved synth.

## Measured on the PC

| Check | Result |
|---|---|
| Storage: Python against C | 1,177,076 samples, 0 differ. The C also compiles for the ColdFire (474 bytes); it has not run on one |
| Held notes against the version that runs on the unit | 146,368 samples, 0 differ (from the end of the note's attack on; the attack is a new rule) |
| Storage noise under the voice | middle -37 dB, worst piece -27 |
| Recogniser 1 (also used for tuning): syllables named right, of 239 | today 104, new **112** |
| Recogniser 2 (independent) | today 100, new **101** |
| Level, new against today | middle within 0.1 dB, widest 2.3 (Scat WOW) |
| Pitch | middle 2 to 3 cents off, worst 10 (today: worst 9) |
| Clicks | usually about 10 dB quieter than today. The loudest, in Scat F's SKEE, is the K itself and the same in both |
| Tone against today | middle 0.2 to 1.2 dB, worst tenth 0.5 to 2.9 (low Bass, whose mouth is bigger on purpose) |
| Singers | never more than 96 singing, 126 of 128 places, 16 started a frame; no piece of sound left out |
| Chord changes, largest jump in level between 50 ms pieces | 20 singers 7.4 dB, 8 singers 8.5 dB: 20 are no bumpier than 8 |
| Choir joins, cheap against full | level the same; widest 2.2 dB, WAH 5.6 dB for a moment |
| Low Bass: the hole in each pulse, notes 33, 35, 36, 38 | as now -171, -60, -47, -32 dB; bigger mouth **-55, -37, -35, -30**. Note 31 stays silent between pulses |
| AIR | breath against voice: -21 dB at 0, -6 at 64, 0 at 127 (Scat AH); the level falls 1 to 3.5 dB |

A difference of a few recogniser clips is chance: read it as "nothing lost". The choirs were not judged, because the recognisers cannot follow several singers.

## New: the vowel comes after the key

The PC synth puts the vowel on the beat and lets the consonant start earlier. The instrument only learns of a note when the key goes down, so the consonant starts there and the vowel follows:
Scat BAP 90 ms, DOOT 115, SKEE 132, NO 133; Choir LOO and NO 133 to 138; AH and OOH at once. The reference can limit this (`short=60`): it starts later inside the consonant. That costs nothing on the chip.

## Load: an estimate, not a measurement

`load_count.py` counts the real work of the reference, frame by frame, and prices it with the load test's code and your readings. On the eleven chords you measured the same method is right within 1.4 points (`check_load.py`).
The new parts have no chip code yet, so their price is a guess.

| Chord | Held | Worst moment |
|---|---|---|
| 12 Choir notes from 72, 8 singers each | **70.5** | 71.7 |
| 16 Choir notes from 60, 6 each | 68.9 | 70.1 |
| 16 Choir notes from 60, LA | 66.0 | 70.1 |
| the same with the full cross-fade | 73.6 | **83.0** |
| 4 Big Choir notes, 20 each | 54.6 | 55.7 |
| 4 Big Choir notes, then 4 others | 51.0 | 57.1 |
| the same with 8 singers | 41.2 | 49.6 |
| 16 Scat notes, BOP | 47.2 | 50.3 |
| 16 Bass notes, DOOM | 41.5 | 44.6 |

**Why more than the plan's 60 or so:** the load test used the same few 0.12 s recordings over and over, and most of them stayed in the chip's small fast memory. The real bank has longer recordings, so the chip fetches two and a half times as
much from slow memory: 740 fetches a frame against 283 in the heaviest chord measured. That is 5 points more. This part is also the least certain, because your readings contained little of it.

**What it means:** Big Choir with 20 singers on four notes has plenty of room. Only Choir chords of 12 or more notes sit at the limit. Crackle starts at 100 %, not 70. The first thing to measure in stage 3 is 12 high Choir notes; if it is
over 70 %, the limit of 96 goes down to about 90. That is one number.

## Not known

- How it sounds. I can measure files, not hear them.
- The real load of the new parts, and of the slow-memory fetches.
- Whether the decoder is fast enough on the ColdFire at start-up (1.18 million samples to unpack).
- Whether the last chip version will match the reference bit for bit; that is stage 3's job.

Knob list and possible extra knobs: `docs/voyce_knobs_261220.md`.

## Files

Code, checks and format: `engine/samples/voice_chip_261220/` (`README.md`, `FORMAT.md`). Reports: `checks_261220-a/` and `codec_check_261220-120526/` in it. Nothing existing was changed: the approved bank, `vsynth3.py`, `tuned.json` and `vs_ref.py` are as they were.
Voice data: VocalSet (CC BY 4.0). Credits in `CREDITS.md`.
