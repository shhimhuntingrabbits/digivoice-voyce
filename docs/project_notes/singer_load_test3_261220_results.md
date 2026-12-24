# Results: singer load test, version 3 (2026-12-20)

Run by the owner, 10:46 to 11:14, from `singer_load_test3_261220_instructions.md`. Build `Digivoice_singtest_1.11_261220-093611.syx`. Readings: `firmware/hw_tests/singer_load3_261220/`
(not changed). Recorded by Claude in session 34.

**Outcome: all passes. 8 singers a note fit on a four-note chord (39.8 %) and on a full 16-note mid-range chord (63.4 %), with no crackle.** The owner is keeping the build on the unit for now.

| Step | Median load | Peak p99 / worst | Missed frames |
|---|---|---|---|
| FM Tone, 16 notes (control) | 63.5 % | | |
| 3.1 VOX track, nothing playing | 33.4 % | | |
| 3.2 one note, 1 singer | 33.9 % | | |
| 3.3 one note, 8 singers | 35.0 % | | |
| 3.4 one note, 16 singers | 36.4 % | | |
| 3.5 the same on the measuring tone | 36.1 % | | |
| 3.6 one high note (72), 16 singers | 38.7 % | | |
| 3.7 four notes, 4 singers | 36.9 % | | |
| 3.8 16 notes, 1 singer | 39.4 % | 41.5 / 42.9 % | none |
| **3.9 four notes, 8 singers** | **39.8 %** | 41.9 / 54.5 % | none |
| 3.10 four notes, 16 singers | 45.5 % | 47.6 / 56.1 % | none |
| **3.11 16 notes, 8 singers** | **63.4 %** | 65.8 / 67.0 % | none |

| Take-overs, 16 notes | Overruns in 30 s | Longest busy stretch, median / max |
|---|---|---|
| 3.12, 1 singer | 0 | 43.1 / 43.5 % |
| 3.13, 8 singers | 0 | 69.6 / **70.3 %** |

The first 3.3 and 3.4 readings (10:55 and 10:56, both 33.8 %) were taken with SRC still at 0, as the owner said; the 10:58 and 11:00 ones count. One overrun since boot was already on the
counter before 3.12; when it happened is not known. DSP alive at the end, FM Tone plays.

## What the figures say

- **One singer costs about 0.17 points on note 48** ((36.36 - 33.86) / 15), 0.20 on the four-note chord, 0.23 on the 16-note chord, 0.33 on note 72. Higher notes cost more.
- The cycle estimate was close this time: 1.7 + 0.8 points for one note with 16 singers (real 2.9 over silence), 6.7 + 3.1 for four notes (real 12.1).
- **Fetching sound from slow memory is cheap here:** 0.24 points for 16 singers on one note (3.4 minus 3.5).
- **Not measured: high notes on a big chord.** A straight line through notes 48 and 72 predicts the mid-range steps within 2 points and gives about 45 % for four high notes with 8 singers, but
  **75 to 100 % for 16 high notes (72 and up) with 8**. The finished synth needs a limit: fewer singers when many high notes sound.
- These are held vowels only. Syllables, vibrato and the tone filter will add to it.

## What the owner heard

| Heard | Cause, checked on the PC (`tools/vox_hw/singer_load3_261220/low_note_check.py`, exact reference of the chip code) |
|---|---|
| AH sings, no clicks or crackle, "some vibrato" | No vibrato is programmed. The test's recordings are only 0.12 s long and are walked there and back: loudness swings 1.2 to 1.6 dB at 4.8 Hz (notes 48 to 60). The full bank's 0.35 s recordings make it about three times slower |
| Bass OH and OOH gritty and clicky on the lowest notes, better an octave up | **In the method, not a chip fault.** The Bass was recorded at note 49 and one pulse of it lasts two of its own periods. On note 36 and below, each pulse ends before the next starts, so there is full silence inside every period; from note 40 up there is none |
| EH is OOH | as intended |
| 8 singers good, 16 singers good, no crackle at 3.9 and 3.11 | |

The sheet suggested "C2 to D3" for the Bass. If the Digitone calls MIDI note 60 C5, that is notes 24 to 38, below any real bass voice. Not checked on the unit: say MIDI numbers next time.
**The full voice bank has the same limit** lower down: its lowest Bass recording is around note 47, so gaps start below about note 35.

**Owner, same day, on the low Bass grit:** not much of a problem, it sounded somewhat natural; a fix is welcome only if it is not too expensive.
