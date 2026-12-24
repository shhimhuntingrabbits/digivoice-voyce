# Putting the full voice synth on the Digitone II: the plan (2026-12-20)

**The name: this new engine is "Voyce" (owner, 2026-12-20). "VOX" is the first, abandoned engine.** Where this plan says VOX for the new synth (pages, tracks, sounds), read Voyce.

**Decided by the owner on 2026-12-20. Stages 0 and 1 are done; nothing is built for the instrument yet.**

**Stage 1 changed some numbers here** (`docs/voice_synth_stage1_261220.md`): the bank is 643 KB, not 605; 12 Choir notes from 72 with 8 singers are estimated at about 70 % held, not 60.

**In short:** the sounds live on the Digitone's own storage (the +Drive), delivered by four ordinary updates installed once. The first build with real syllables has **Scat, Scat F, Bass and Choir**
(stage 3). Big Choir comes with it, because it uses Choir's sounds. There is no French.

## What you decided

| # | Question | Your answer, 2026-12-20 |
|---|---|---|
| 1 | Where do the sounds live? | **The +Drive** |
| 2 | Which voices first? | **Scat, Scat F, Bass and Choir. No French at all** |
| 3 | May Choir thin out on very big chords? | **Yes:** 8 singers a note up to 12 notes, 7 on 13, 6 on 14 to 16 |
| 4 | Low Bass notes (**heard and confirmed 2026-12-20**) | **Yes to the slightly bigger mouth** (cheap, low priority). Some grit stays below about note 33 |
| 5 | Big Choir | **After listening (2026-12-20): 20 singers, as long as it can be implemented well** (`docs/voice_synth_stage1_261220.md`). Before: **20 singers if the chip can take it, else 8.** It looks possible on chords of up to 4 notes (section 3) |
| 6 | Two readings with the build that is on the unit now | **Done the same day, all good** (`docs/test_sheets/high_notes_261220_results.md`): 96 singers at once 60.7 %, no crackle; the +Drive is the expected size |

## Stages

| Stage | What is made | Checked by | You |
|---|---|---|---|
| **0. Readings** | Nothing new. The build on the unit now | Two load readings, one read-only look at the +Drive's size | **Done 2026-12-20** |
| **1. Final sounds, on the PC** | The cut and 4-bit sound bank; the synth rewritten in exactly the steps the chip will do; the shared limit on singers | The two speech recognisers against today's bank; level and pitch checks; A/B files | **Made 2026-12-20; listen on the PC** (`docs/voice_synth_stage1_261220.md`): storage, low Bass, Big Choir with 20 growing and shrinking as chords change |
| **2. The +Drive, carefully** | The store: first a read-only look, then one part written and read back, then all four. It still sings the load test's AH, but with only a few of its singers, to make room for the parts | Emulator: the whole storage image compared before and after; power cut in mid-write; damaged data. Then on the unit | Back up, install the four parts, check your projects |
| **3. First voices on the chip** | Scat, Scat F, Bass, Choir and Big Choir: consonants, closings, vowel movement, vibrato, tone, the limit on singers. Two new knob pages with the right names | Chip code against the PC version bit for bit; every PC gate used for the load test; load counted; big chords | **Install and hear syllables on the instrument.** Load readings |
| **4. Classic** | The sixth voice, its sounds already stored in stage 2 | As stage 3 | Accepted as it is for now, 2026-12-23; listening test to finish later |
| **5. The VOICE knob** | Turning VOICE sets the other knobs | Emulator tests of the prototype again, on the real pages | Real step locks, copy and paste, save and load |
| **6. Finish** | Ready-made presets, full tests | A long run with every voice, knobs moving, all tracks | Final listening; then talk to dnfw's owner |

Each build follows house rule 4: `dnfw check`, boot from reset in the emulator, then your install with a written sheet. Each stage ends with your decision before the next starts.
**If stage 3 loads the chip more than planned, we stop and fix that before stages 4 and 5.**

**Why the +Drive now comes before the first syllables:** Scat and Bass alone would have fitted in one update. All four voices do not: about 560 KB, or 209 KB even in the roughest form, with room for 185 (`four_voices.py`).
So you hear syllables on the instrument one stage later than before, but four voices and Big Choir at once, in their final quality. Inside stage 3 the voices are still built and tested one after the other, Scat first.

---

## 1. Where the sounds live

**Room in an update: about 185 KB** (the load test build holds 129 KB of packed sound and has 54 KB left). That build is 2,042,792 bytes and your unit took it. dnfw's limit is 2,097,152.

**The bank is bigger than it needs to be.** Much of the 1.76 MB is never heard: the consonant recordings run on long after the hand-over, and some consonants no syllable uses
(`tools/vox_cf/fullsynth_plan_261220/bank_sizes.py`):

| | Size |
|---|---|
| Bank today, 8 bits | 1,763 KB |
| Only what is heard, 8 bits | 1,166 KB |
| **The same at 4 bits, Classic kept at 8** | **about 605 KB** (plus about 10 KB of pulse places) |
| **Scat, Scat F, Bass and Choir at 4 bits, no French** | **about 560 KB** (Scat 131, Scat F 132, Bass 65, Choir with Big Choir 249, some shared) |
| 4 bits, one recorded note a vowel, 0.18 s | 277 KB |
| 4 bits, one recorded note a vowel, 0.12 s | 237 KB |

So even the harshest of these does not fit an update with all voices as they are.

| | A. Tiny bank in the update | B. Harder compression alone | **C. +Drive (chosen)** |
|---|---|---|---|
| Size | 182 KB: leads with one recorded note a vowel (0.18 s), Classic, a Choir of 4 recorded singers without their own consonants | about 605 KB: over three times too big | 605 KB in four updates of about 150 KB; room to grow |
| Risk to your projects | None: nothing is written | None | Small, see below |
| Work | Small | Medium, and needed for C as well | Medium: a small writer and a reader |
| What you would hear | Voices right near the middle of their range, duller or odd further out; held notes wobble faster; a thinner Choir | Nearly the same as today | Nearly the same as today |
| Sound change measured | tone 3.2 dB off, worst tenth 4.9 | tone 0.6 dB off, worst tenth 2.2 | as B |
| Syllables an independent recogniser names right (today's bank: 59 of 138) | 52 | 56, and 59 with 3 recorded notes a vowel | as B |

These are medians over 138 clips of Scat, Scat F and Bass (`small_banks.py`); a few clips either way is chance. The consonants were squeezed but not yet trimmed; stage 1 checks that. File 2 of the demos is the bank
with 3 recorded notes a vowel, file 3 the tiny one. I have measured the files, not listened to them.
4 bits adds a faint noise about 35 dB under the voice. Classic suffers more (10 dB), so it stays at 8 bits.

**Why the +Drive can be trusted, from dnfw's documents:**
- It has no file system. Elektron's firmware uses fixed places that end at 2.2 GB of 23 GB, and its own write routine refuses anything beyond (`drive-storage-research.md`, read from the code).
- Waverider stores its tables past that point. On a real Digitone II a table was stored, read back identical and played (`waverider-store.md`, 2026-10-05), and Waverider is
  confirmed on hardware (README, 2026-10-14).
- Its loader already sends large amounts to the sound chip: 5.76 MB in 25 s, before its queue was made longer (`csrc/waverider/loader.c`). Our own loader is a copy of it and has run on your unit.

**What could go wrong:** the low-level write routine does not know what is a project. One wrong address could damage one. So:
- Our place is 3.5 GB in (sector 0x700000, 4 MB long), past Elektron's slots and past Waverider's (they end at 3.1 GB). Only one routine may write, and it refuses any other address.
- It writes only when a part is missing or older, then reads it back. The "this part is good" mark goes last, so a power cut leaves the part missing, never half good.
- You back up first. Stage 3 compares your project list before and after.
- Not proven by anyone yet: that the area survives an OS update. If it did not, VOX would show no sounds until you install the parts again. Projects are not involved.
- Going back to stock leaves the sounds unused. FORMAT +DRIVE and factory reset do not touch them. A later Elektron OS could reuse the space.

**How the sounds get there:** each of the four updates is the same firmware with a different quarter of the sounds. Install them one after the other; each leaves a working instrument.
dnfw's own route is a program on the computer that sends files over USB. It is nicer when sounds change often, but needs more code. It can come later.

Not chosen: sending the sounds from the computer after every switch-on (needs a computer each time), and Waverider's own store with its DNX program (another project's format and tool).

## 2. What must be ported, in order

Measured on the unit: silent 33.4 %, about 0.16 points a note, and **0.21 points a singer** on the 16-note mid chord. One thousand chip instructions a frame cost about 0.23 points
(readings against the estimate, section 3). Loads below are for 16 notes at once.

| Order | Part | What it needs on the chip | Scat, Bass, Classic (1 singer) | Choir (6 to 8 singers) |
|---|---|---|---|---|
| 1 | **Syllable lists** per voice | A small table read when the note starts. The start code roughly doubles | about +2, only in the busiest frame | about +4, only in the busiest frame |
| 2 | **Consonant joins** | A second recording read beside the vowel, faded over | +5 for up to 0.25 s | **+0** with the rule below, +20 to +27 without it |
| 3 | **Closings**: mouth shuts, then only the T's or P's own burst; M hums on | A recording read backwards, then a short one-shot | +5, then +0.5 | none: Choir has no closed syllables |
| 4 | **Vowel movement** (WAH, WOW, DAY) | Two vowels read and blended | up to +10 (DWAH, BOP) | +0 with the rule below |
| 5 | **Vibrato, scoop, drift** | A little arithmetic a singer | +0.1 | +0.5 |
| 6 | **Tone filter** | One filter a note, not a singer | +0.7 | +0.7 |
| 7 | Loudness shape, breath (AIR), more sound in memory | | +2 | +2 |
| | **Together, 16 notes** | | **42 % held, about 56 % at the worst moment** | **59 to 66 % held with 6 singers, 66 to 73 % at the worst moment** |

The joins and movements come from counting how many pieces of sound the PC synth lays down for every syllable (`feature_work.py`): 2 to 2.5 times a held vowel at most starts, 3.4 for BOP, 4 for DWAH.
The rest are instruction counts, not measurements. The formant VOX cost 3.5 to 4 times its estimate; the singers cost 1.3 to 1.5 times theirs, and that is already included.
Crackle starts only at 100 %; if stage 3 shows more than 70 % held, the 96 in section 3 comes down.

**The rule for choirs: one piece of sound per pulse.** A single singer fades from consonant to vowel by playing both for a moment. With 8 singers that doubles the work just when a chord starts.
Instead each choir singer switches from one to the other at a slightly different moment. It costs nothing, and the crowd hides the switch. Stage 1 gives you an A/B of it.

**Things the PC synth does that the chip should not do.** Two are filters over a whole finished note. They are put into the recordings beforehand: the Bass's extra clarity and
the breath of HEY. The closing T and P are stored already cleaned, so the returning voice (the DOOT hiccup) cannot come back. **AIR has no PC model yet:** stage 1 designs it and you hear it there.

**Room in the chip's fast memory:** 3,264 bytes are free today, too little. Today every note keeps room for 16 singers, 256 in all.
One shared pool of 128 (96 singing, 32 fading out) frees roughly 15 KB, which pays for all the parts above, and lets one note have 20 singers. Today each note owns its singers, so the pool is new work for stages 1 and 3.

## 3. A limit on singers

**The old estimate was too high.** "75 to 100 %" for 16 high notes came from a straight line through two notes. The chip never lets a piece of sound last longer than three periods, so the cost levels off.
I ran the load estimate on the same chords you measured; with two correction factors it matches all eleven readings taken with singers within 1.4 points (`load_fit2.py`). It then gives:

| Held vowels | 16 notes from 48 | from 60 | from 72 |
|---|---|---|---|
| 8 singers (128 at once) | **63.4 measured** | 69 | **69.9 measured** |
| 6 singers (96 at once) | 58 | 61 | 62 |
| 12 notes with 8 singers (96 at once) | 56 | 60 | 60 |
| 6 notes with 16 singers (96 at once) | | | **60.7 measured** |

So 16 high notes with 8 singers use the whole 70 % before any syllable is added. At 96 singers about 9 points are left; syllables need about 3, note starts a few more.

**The rule:** never more than **96 singers at once**. Each note gets the smaller of its voice's number and 96 divided by the notes sounding, rounded down. Notes fading out count too.

| Notes sounding | 1 to 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11, 12 | 13 | 14 to 16 |
|---|---|---|---|---|---|---|---|---|---|---|
| Choir, singers a note | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 7 | 6 |
| **Big Choir, singers a note** | **20** | 19 | 16 | 13 | 12 | 10 | 9 | 8 | 7 | 6 |

**Big Choir with 20 singers** (16 plus 4 low men, the same share when it shrinks). Estimated load of held notes, same method as above (`load_fit2.py`, `big_choir_load.py`):

| | from note 48 | from 60 | from 72 |
|---|---|---|---|
| 1 note with 20 | 37 | 38 | 40 |
| **4 notes with 20** | **48** | **53** | **56** |
| 5 notes with 19 | 52 | 57 | 61 |
| 8 notes with 12 | 53 | 58 | 60 |

That is no more than Choir with 12 notes, because the total is what counts. You measured 45.5 % for four notes with 16 singers, and 60.7 % for six high notes with 16, which is exactly the limit. Syllables add about 3 points, note starts a few more.
What could still spoil it is the ear: when a chord changes, the old notes fade while the new ones start, so for a moment there are many notes. Notes fading out therefore give up their singers first.
If singers coming and going can be heard, or the load is too high on the unit, Big Choir gets 8 (6 plus 2 low men), as you allowed. Stage 1 lets you hear chord changes both ways.

- Pitch does not enter, because cost hardly depends on it above note 60.
- Singers that must leave finish their last sound and the note keeps its loudness. This already runs on your unit: it is what turning SRC down does.
- It counts all VOX tracks together. A VOX note with 8 singers costs about what a stock FM Tone note does (63.4 against 63.5 % for 16 notes), so mixing machines needs no extra rule.
- At most 16 singers are started in a frame (two notes of Choir), so a 16-note Choir chord spreads over about 5 ms and a 4-note Big Choir chord over about 3 ms.
- 96 is one number. Stage 0 confirmed it for held vowels; the readings of stage 3 can still raise or lower it.

## 4. Low Bass notes

How deep the hole inside each pulse period is, in dB, for the lowest recordings (`bass_low.py`). The singer's own recordings have holes of 8 to 20 dB, so about -20 is natural; under -50 is silence.

| Note | 31 | 33 | 35 | 36 | 38 | 40 | 43 |
|---|---|---|---|---|---|---|---|
| As now | silence | silence | silence | -48 | -32 | -24 | -20 |
| **Mouth 15 % bigger** | silence | silence | -35 | -32 | -21 | -23 | -21 |
| Pulse rung out to its natural end | -36 | -32 | -28 | -29 | -24 | -24 | -21 |
| Three periods a pulse | -29 | -23 | -23 | -22 | -19 | -19 | -14 |

| Way | Load | What you would hear | Verdict |
|---|---|---|---|
| A lowest note | none | Notes below it play the wrong pitch, or jump an octave | No |
| Longer pulses (three or four periods) | a little | Each pulse carries a ghost of its neighbour, 12 dB down with three periods and 6 dB with four: rough, or heard at the recorded pitch | No |
| Lower recordings | none | The right fix. **VocalSet has none:** five of its low men were searched and the lowest steady note is 46.5. The bank already starts at 47 | Only with another source, or your own voice |
| **Bigger mouth, growing from note 40 down to 15 % at 33** | almost none | A slightly deeper man; clean to about 35 | **Yes** |
| Pulse rung out | a little, plus a few KB | The smoothest, but made by calculation, so nearer to Classic | Keep as a reserve |

**Low priority.** You said the grit sounds somewhat natural and a fix is welcome only if it is cheap. The bigger mouth is the only cheap one:

| Cost of the bigger mouth | |
|---|---|
| DSP load | about +0.01 points for one low note, +0.07 for sixteen (`bass_mouth_cost.py`), plus at most about 0.15 for working out the slope |
| Sound storage | none |
| Work | small: the chip already does this for the SIZE knob. One rule in the PC version, about ten instructions, one more check |

It rides along with stages 1 and 3 and **delays nothing**: if you don't like it in stage 1, or it causes any trouble, the grit stays as it is. Nothing dearer is recommended.

**You can try it now, no install:** on the build that is on the unit, set SYL to EE or EH on the screen (there they sing the Bass's OH and OOH), play MIDI notes 33 to 40, and turn **SIZE from 64 to about 104** (15 % bigger). The gaps start a few notes higher there than in the full bank.

## 5. VOICE knob, 16 knobs and snapping

**Built on the PC 2026-12-22: `docs/voyce_stage3_261222.md`. 24 knobs in the owner's new order, with SING at place 29; list in `docs/voyce_knobs_261220.md`, first section. The limit is 90 singers, not 96.**

**Stage 1 approved by the owner (2026-12-20): all five voices of the bank, bigger Bass mouth, Big Choir 20, short consonants, AIR removed; Classic stays in stage 4. Stage 2 goes to session 37.**

**23 knobs now (AIR removed 2026-12-20): the owner added a third page (RAND RATE VRAT VDLY STRK OPEN GRWL ROBO) and wider SCOP and DRFT on 2026-12-20. Full list with ranges and places: `docs/voyce_knobs_261220.md`. Stages 3 and 5 below still count 16.**

**The 16 knobs you approved, on two pages. Each keeps or takes a place the pages already have, so no new saved data:**

| Page 1 | VOICE | SYL | SIZE | TONE | AIR | CONS | VELO | PTCH |
|---|---|---|---|---|---|---|---|---|
| place | 25 (was LANG) | 27 | 49 | 55 (was TILT) | 29 | 51 | 52 | 48 |
| **Page 2** | **ATK** | **GLID** | **TAIL** | **SCOP** | **VIB** | **DRFT** | **SPRD** | **VOWL** |
| place | 30 | 31 | 32 | 35 | 33 | 45 | 41 (was PSPR) | 50 |

All sixteen can be LFO targets. Old test projects with VOX tracks will sound different, because the knobs mean other things.

- **Stage 3 brings the two pages and the right names.** SYL shows the list of the chosen voice, so no more "EE" that sings OH. Removing the three spare pages is still to be worked out.
- **Stage 5 adds snapping, from `tools/vox_cf/snap_proto_261219/`.** Kept as it is: the place where it hooks in (a plain hand turn only), Elektron's own routine for setting a knob, one redraw, and the tests.
  Changed: VOICE instead of TYPE, six voices, 15 values instead of 39, real values instead of made-up ones.
- **VOICE sits on knob 1**, because page + YES left knob 1 alone in all three tries. Why is not known yet; stage 5 reads that code.
- **The hidden part** (number of singers, their timing and tuning, vibrato speed) sits beside the syllable table on the chip and is looked up from VOICE when a note starts. It needs no knob and cannot disagree with VOICE.
- **Suggested exception:** snapping leaves PTCH alone, so changing voice does not undo your tuning.
- **VOWL in Choir costs nothing:** half-way between two vowels, half of the singers sing one and half the other.
- Until a part of the sounds is installed, its voices show "-" and stay silent.

Only the unit can show: real step locks, copy and paste, save and load, MIDI, several tracks turned together.

---

## What is not known

- Whether the new code costs what is estimated. Only stage 3 tells.
- The state of your +Drive at our place (its size is as expected); stage 2 looks first, before any write.
- Whether the cut bank and the one-piece rule sound right: nobody has listened yet.
- How long the sounds take to load after switch-on: about 10 MB goes to the sound chip. Waverider's rate would make that 40 seconds; the longer queue should be several times faster.
- dnfw's owner has not been asked about the +Drive place. Needed before VOX goes into dnfw, not for your own unit.

## Stage 0: the two readings (done 2026-12-20; kept for the record)

Set up the two windows as in Part 0 of `docs/test_sheets/singer_load_test3_261220_instructions.md`, VOX on track 1, **SYL on the first name (AH)**, volume low. Then, in the PROBE window:

```powershell
$o = "firmware\hw_tests\high_notes_261220"
```

```powershell
New-Item -ItemType Directory -Force $o | Out-Null
```

**1. The +Drive's size (only reads).** PROBE window. `02 e1 a0 00` is the expected answer; copy whatever it shows:

```powershell
python $t\dn2probe.py peek 0x4461b6b0 4 | tee -Append -FilePath "$o\probe_log.txt"
```

**2. Sixteen high notes.** Set **SRC to 56** (8 singers). NOTES window:

```powershell
python tools\vox_hw\vox_notes.py hold --port $p --set high
```

PROBE window, after 5 seconds:

```powershell
python $t\dn2sharc_load.py high16-s8 --idle --n 10 --csv "$o\sharc-load.csv" | tee -Append -FilePath "$o\probe_log.txt"
```

Then, PROBE window:

```powershell
python $t\dn2sharc_load.py high16-s8-peak --peak --for 30 --csv "$o\sharc-load.csv" | tee -Append -FilePath "$o\probe_log.txt"
```

NOTES window:

```powershell
python tools\vox_hw\vox_notes.py release --port $p
```

**Good:** the median is 72 % or less and no crackle. **Higher:** not a fault; the number 96 comes down. Crackle stops when you release the notes.

## For the sessions that build it

- **Stage 1:** the new reference starts from `tools/vox_cf/vs_ref.py` (float32, step for step) and must be compared with `vsynth3.py` + `tuned.json`, not replace them. The 4-bit format: fixed linear prediction of order 8 a piece,
  in whole numbers, with a step that follows the sound (`adpcm()` in `bank_sizes.py` is a floating-point sketch: the ColdFire version must be integer and match Python bit for bit).
- **Stage 3:** grow `vs_gen.py` in the order of section 2, one scene of `vs_check.py` per part, `vs_cycles.py` after each. A shared pool of 128 singers (about 60 words each; today 16 a voice of 46 words), the rest of `vs_engine.py`'s L1 layout as it is. No L2, no MDMA.
  The load loop in `vs_load.c` unpacks everything into ColdFire memory before sending; with about 10 MB it must unpack and send in slices.
- **Stage 2:** stock routines 0x4012C59A (read) and 0x4012C780 (write), only from the screen's task, never from the audio interrupt. Two copies of the header with a version and hash, the valid newer one wins, as Waverider's store.
  Emulator: digikit's `panel_drive --card-extent`, as dnfw's `scripts/emu_waverider_pool.py`. It does not model erasing.
- **The singers limit** (stage 3) goes where `vs_frame` reads SRC now (`n`), so singers ring out by the code that has already run on the unit.
- **Stage 5:** the hook at 0x400677B6, setter 0x40037326, redraw 0x4011C7BA, tests `snap_test.py`.
- Old sources are copied before each change; builds and reports get new names.

## Sources

dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later, commit 3e0a73f931): `docs/drive-storage-research.md`, `waverider-store.md`, `drive-load-command.md`, `waverider-feasibility.md`, `usbprobe.md`, `csrc/waverider/loader.c`,
`src/dnfw/firmware/safety.py`. Our own: `docs/test_sheets/singer_load_test3_261220_results.md`, `docs/singer_load_review_261220.md`, `docs/voice_synth_plan_261219.md`. Scripts for this plan:
`tools/vox_cf/fullsynth_plan_261220/`. Voice data: VocalSet (CC BY 4.0). Credits in `CREDITS.md`.
