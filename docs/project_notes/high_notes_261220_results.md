# High notes and +Drive size: results (2026-12-20)

Stage 0 of `docs/voice_synth_chip_plan_261220.md`, plus one reading added for Big Choir. Build on the unit: `Digivoice_singtest_1.11_261220-093611.syx`. Outputs: `firmware/hw_tests/high_notes_261220/`.

| Reading | Expected | Measured | Worst moment | Missed frames |
|---|---|---|---|---|
| +Drive size (0x4461B6B0) | `02 e1 a0 00` | **`02 e1 a0 00`** = 48,340,992 sectors, 23 GB; our place (sector 0x700000) is well inside | | |
| 16 notes from 72, 8 singers (128 at once) | 63 to 72 % | **69.9 %** (69.7 to 70.0) | p99 72.2 %, worst 73.6 % | 0 |
| 6 notes from 72, 16 singers (96 at once) | about 59 % | **60.7 %** (60.7 to 60.7) | p99 63.1 %, worst 64.0 % | 0 |

**Owner's ears:** no crackle or clicks in either.

**What it means**
- The limit of 96 singers at once is confirmed for held vowels: about 61 % at the heaviest pitch, which leaves about 9 points under the 70 % budget for syllables, vibrato and note starts.
- 16 high notes with 8 singers are at the budget before any syllable is added, so the limit is needed.
- 20 singers on one note were not measured (this build stops at 16). 4 notes with 20 are 80 singers, fewer than the 96 measured here; estimate 48 to 57 %.
- The load estimate, fitted again with all eleven readings (`tools/vox_cf/fullsynth_plan_261220/load_fit2.py`), is within 1.4 points. The earlier "within 0.5" held only for the nine readings it was fitted to.
