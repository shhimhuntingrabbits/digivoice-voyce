# How Voyce was built

This is the story of the engine, from the first attempt to the version that sings on a Digitone II. It covers December 9 to 22, 2026. The original working notes, with every measurement, are in [`project_notes/`](project_notes/).

The code and documents were written with Claude, Anthropic's AI model. The owner of this repository directed the work, judged the sound by ear and ran every test on the instrument.

## In short

1. The first engine, **VOX**, made voices from pure maths. It ran on the instrument, but the words were hard to understand and it used too much of the sound chip.
2. **Voyce** starts from recordings of real singers instead. It takes them apart into single vocal-cord pulses and rebuilds them at the pitch you play.
3. It was finished on the PC first. That version became the reference, and the chip code had to give exactly the same samples.
4. The sounds were too big for a firmware update, so they moved to the Digitone's own storage, the +Drive.
5. On December 22 it passed its test on the instrument, with the heaviest ordinary chord at 64.2 % of the sound chip.

## 1. The first engine, and why it was dropped

VOX was a formant synthesizer: a buzzing source sent through filters that imitate the mouth. It was written in Python, then in C, then as hand-written code for the Digitone's sound chip.

Two things ended it:

- **The words weren't clear.** A speech recogniser had to pick the right word out of 32. It got 17 from VOX, and all 32 from an ordinary computer voice.
- **It was too heavy.** The emulator had suggested 16 notes would fit. On the instrument one note took about 8.8 % of the sound chip, 3.5 to 4 times the estimate.

Much of VOX's surroundings carried over: the machine slot, the pages, the loader, the build steps and the tests. The lesson carried over too. **Measure on the real chip early, before building everything on an estimate.**

## 2. The idea behind Voyce

When you sing, your vocal cords open and close many times a second, and each pulse rings through your mouth. The speed of the pulses is the pitch. The ringing is the vowel.

Voyce keeps short recordings of vowels and consonants, and the place of every pulse in them. For a note it:

1. works out when the next pulse is due at the pitch you played;
2. finds the nearest pulse in the recording;
3. takes a short slice around it, fades it in and out, and adds it to the sound.

The slices are the singer's own, so the mouth keeps its shape while the pitch moves freely. That is why a high note doesn't sound like a sped-up tape. The method is called **PSOLA** (pitch-synchronous overlap-add), published by Moulines and Charpentier in 1990.

A **syllable** is a consonant handed over to a vowel, sometimes a second vowel, and sometimes a closing sound. DOOT is a D, an OO and a T. A **choir** is the same process run for several singers at once, each slightly off in pitch and time.

## 3. The voices

The recordings come from **VocalSet**, a public collection of trained singers. Voyce uses eleven of its singers: three for the leads and the bass, and eight for the choirs. Classic is made differently. It is synthetic, built from the mouth shapes of two of the singers.

The syllables were tuned by ear and by machine. Two speech recognisers listened to 239 test clips. They named 112 and 101 correctly, against 104 and 100 for the version already approved by ear. That is best read as "nothing was lost" when the sounds were made smaller. The numbers look low because single sung syllables are hard for recognisers. An earlier test gave 47 % on recordings of the real singers.

## 4. Making the sounds small enough

The first sound bank was 1,763 KB. An update file had room for about 185 KB.

- Cutting everything that is never heard brought it to about 1,166 KB.
- Storing 4 bits a sample instead of 8 brought the finished bank to **643 KB**. The code predicts each sample from the ones before it and stores only the difference. Classic stays at 8 bits because it suffered more.

That still didn't fit, so the bank was split into four parts. Four ordinary updates each carry one part and write it to the +Drive. [The format is documented](../engine/samples/voice_chip_261220/FORMAT.md).

## 5. Writing to the +Drive without risking projects

The +Drive has no file system. The low-level write routine will write anywhere it is told, including over a project. So the design is strict:

- Voyce's place is 3.5 GB in. Elektron's data ends at 2.2 GB, and dnfw's Waverider stores its tables in between.
- One routine may write, and it refuses any address outside Voyce's 4 MB.
- A part is written, read back and compared. Only then is it marked good. A power cut leaves a part missing, never half good.
- The first build of the five only looks. It contains no write code at all.
- The final Voyce firmware can't write to the +Drive either. It only reads.

The emulator compared the whole storage before and after, cut the power in the middle of writes, and damaged the data on purpose. All 76 checks passed. They also found a real fault: the C compiler had removed one of the safety tests, because it could see that no caller in that file needed it. The test only came to light because the guard was tried directly with bad addresses.

## 6. One engine for the PC and the chip

The Digitone II has two processors that matter here:

| Processor | What it does for Voyce |
|---|---|
| Main processor (ColdFire) | Knob pages, names, reading the +Drive, sending the sounds to the sound chip |
| Sound chip (SHARC+) | Singing |

VOX had been written several times over, in Python, C and chip code, and each copy could differ. Voyce's engine is written **once**, in [`vy_eng.py`](../engine/voyce/vy_eng.py), in a small language based on Python. A compiler made for this project ([`vy_cc.py`](../engine/voyce/vy_cc.py)) turns it into C for the PC and into code for the sound chip. Only the innermost loops are written by hand.

```mermaid
flowchart LR
  A["Recordings<br>(VocalSet)"] --> B["Sound bank<br>643 KB, four parts"]
  B --> C["Four installs"] --> D["+Drive"]
  E["Engine source<br>vy_eng.py"] --> F["C for the PC"]
  E --> G["Sound chip code"]
  R["Reference synth<br>approved by ear"] -. "same samples?" .-> F
  F -. "same samples?" .-> G
  G --> H["Voyce firmware"]
  P["Pages and loader"] --> H
  M["dnfw and seven mods"] --> H
  O["Your OS 1.11 file"] --> H
  D -- "read at start-up" --> H
```

**What happens when you play a note.** Every 32 samples, 1,500 times a second, the main processor sends the sound chip a block of data with notes, velocities and knob positions. Voyce's engine reads it, starts and ends notes, shares out the singers, places the pulses that are due, adds them up and writes the result to the track. The Digitone's own filter, amp and effects take it from there.

**What happens at start-up.** Five seconds after the main processor starts, it sends Voyce's tables to the sound chip. Then it reads the four parts from the +Drive, checks each one, unpacks it and sends it in small pieces between the audio blocks. Voyce stays silent until the last piece has arrived.

## 7. Keeping the load down

The limit for this project is **70 %** of the sound chip in the worst case. For comparison, 16 notes of the stock FM Tone machine measured about 63 %.

- **At most 90 singers at once.** The plan was 96, but the estimate for big, high chords then went over 70 %. Above the limit each note gets fewer singers, and no note is left out.
- **One slice per pulse in choirs.** Fading from consonant to vowel normally needs two sounds at once. With many singers, each one simply switches at its own moment and the crowd hides it.
- **The part that runs most sits in the fastest memory.** The rest is in slower memory next to it.

Measured on the instrument on 2026-12-22:

| What plays | Sound chip load |
|---|---|
| Stock FM Tone, 16 notes (for comparison) | 63.8 % |
| Voyce, nothing playing | 33.7 % |
| Scat, 16 notes | 41.3 % |
| Choir, 4 notes | 43.1 % |
| Big Choir, 4 notes | 50.5 % |
| Choir, 16 notes | 57.0 % |
| Choir, 12 high notes | 64.2 % |
| The same with OPEN and GRWL at full | 65.7 % |

## 8. How it was tested

Nothing went onto the instrument until it had passed on the PC. For the finished build:

| Check | Result |
|---|---|
| The engine on the PC against the Python reference, 69 scenes | no sample differs |
| The sound chip code against the PC, the same 69 scenes | no sample differs |
| The whole sound chip image, with stock machines beside Voyce | 14 of 14 |
| The main processor: loading, damaged sounds, knobs, pages, names | pass |
| Every kind of chip instruction had already run on a real Digitone II | yes |
| The finished file against Elektron's, byte by byte | every change accounted for |
| Cold start in the emulator | no fault |

Then came the instrument. The sounds loaded, every syllable name sounded good, step locks worked, and a saved project came back with the same sounds after switching off. One short test run missed 3 of 45,010 frames. The repeat missed none, and the cause isn't known.

**What the last review caught.** Reading every line again before the first install turned up faults no test had covered:

- After a restart the sound chip's memory could still hold old sounds, which Voyce might have used before the new ones arrived.
- An LFO on PTCH moved in audible steps.
- A note held for more than three hours would never have ended.
- Earlier, key velocity turned out to be read on the wrong scale. The PC version had agreed with itself, but not with the instrument.

## 9. What is still open

- Whether the sounds survive an Elektron OS update.
- Turning VOICE does not set the other knobs. Ready-made settings for each voice are planned.
- Classic has been accepted as it is for now. Its full listening test is still to be done.
- It has run on one instrument only.

## Working notes

These are the original notes from the project, kept as they were written. Some file paths in them point to folders that aren't published here, such as test logs and firmware builds.

| Note | About |
|---|---|
| [The plan](project_notes/voice_synth_chip_plan_261220.md) | Why the +Drive, what to port, the limit on singers |
| [Stage 1](project_notes/voice_synth_stage1_261220.md) | The final sounds and the PC reference |
| [Stage 2](project_notes/voyce_store_stage2_261220.md) | The store on the +Drive |
| [Stage 3](project_notes/voyce_stage3_261222.md) | The chip engine, the loader and the pages |
| [Knobs](project_notes/voyce_knobs_261220.md) | Every knob, and what was left out |
| [First voices, results](project_notes/voyce_first_voices_261222_results.md) | The test on the instrument |
| [High notes](project_notes/high_notes_261220_results.md) and [singer load](project_notes/singer_load_test3_261220_results.md) | The early load measurements |
