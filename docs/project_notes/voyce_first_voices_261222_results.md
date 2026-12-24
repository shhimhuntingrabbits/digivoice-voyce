# Results: Voyce's first voices, stage 3 (2026-12-22)

Run by the owner, about 15:35 to 16:23 (New York), from `voyce_first_voices_261222_instructions.md`. Build `Digivoice_voyce_1.11_261222-132450.syx`. Readings: `firmware/hw_tests/voyce_voices_261222/` (not changed). Recorded by Claude.

**Outcome: all passes. Voyce sings on the unit, and steps 4.1 to 4.6 are all under 70 %. Stage 3 is done.**

| Step | Median load | Estimate | Peak p99 / worst | Missed frames |
|---|---|---|---|---|
| 1d FM Tone, 16 notes (control) | 63.8 % | 63 | | |
| 4.1 Voyce, nothing playing | 33.7 % | 34.4 | | |
| 4.2 Scat, 16 notes, DOO | 41.3 % | 42.0 | 43.4 / 55.8 % | 3 of 45,010 in the first run, 0 in the repeat |
| 4.3 Choir, 4 notes, AH (`choir-4-again`) | 43.1 % | 42.1 | not read | |
| 4.4 Big Choir, 4 notes, AH (`big-4-again`) | 50.5 % | 56.4 | not read | |
| 4.5 Choir, 16 notes, LA (`choir-16-again`) | 57.0 % | 62.5 | not read | |
| **4.6 Choir, 12 high notes, AH** (second run) | **64.2 %** | 67.1 | 66.4 / 67.8 % | none |
| **4.7 the same, OPEN and GRWL 127** | **65.7 %** | 71.8 to 72.3 | 68.0 / 74.2 % (one 4-frame window) | none |

4.8 take-overs, Choir: 0 overruns in 30 s; longest busy stretch median 62.6, max 64.7 %. One overrun since boot was already on the counter; when it happened is not known (earlier builds showed the same 1). 4.9: DSP alive.

**Do not use** the readings labelled `choir-4`, `big-4`, `choir-16`, their `-peak` readings, or the first `high12` and `high12-peak` (16:12 to 16:13). The owner said VOICE and SYL were not set for the first 4.6; the other numbers match one singer a note (Scat), so they were read again at 16:21 to 16:23, medians only.
The cause of the 3 missed frames in the first 4.2 peak run is not known. The load was low, and the repeat missed none.

## What the owner reported

- Sounds arrived (1c ALL PASS); everything before the LA question passed.
- LA fade (TAIL 76) fine. Loudness next to FM Tone OK.
- All SYL names sounded good; no clicks. SING on the choirs behaves as described and sounds good.
- All knobs seem to work. Step locks on SYL and VOICE in one pattern work. The project loaded back after power-off with the same sounds and locks.
- Tests after 4.6 went well.
