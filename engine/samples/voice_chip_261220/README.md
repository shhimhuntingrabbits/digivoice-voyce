# Voyce stage 1: the final sounds and the chip-shaped reference (2026-12-20, PC only)

What was found: `docs/voice_synth_stage1_261220.md`. Bank: `data/voice_packs/voice_chip_bank_261220-120445/`. Demos: `engine/reference/renders/261220-121833_chip_shaped_voices/`.
Voice data: VocalSet (Wilkins, Seetharaman, Wahl, Pardo, ISMIR 2018, <https://zenodo.org/records/1442513>, CC BY 4.0). Code: our own, AGPL-3.0-or-later. Sources: `CREDITS.md`.

| File | What | Run (from the project folder, `python -B engine\samples\voice_chip_261220\...`) |
|---|---|---|
| `vc_bank.py` | makes the bank (new folder each run); `load()` reads it back | `vc_bank.py` |
| `vc_codec.py`, `vc_decode.c` | the storage code; format in `FORMAT.md` | |
| `vc_sylls.py` | syllable lists and how each syllable is put together, read from the approved v3 synth | |
| `vc_ref.py` | **the reference for stage 3** | used by the others |
| `check_codec.py BANK` | Python against C, and a ColdFire compile | 10 s |
| `check_held.py` | held notes against `vs_ref.py`, which runs on the unit bit for bit | 15 s |
| `check_sound.py` | 239 clips, today against new: `make`, `judge`, `report` | recognisers take minutes: run in shards |
| `check_moves.py BANK [pool clicks joins bass]` | pool, clicks, joins, low Bass (its part "air" belonged to the removed AIR) | 60 s |
| `load_count.py BANK`, `check_load.py BANK` | load estimate; the same method on the eleven measured chords | 10 s each |
| `demos.py BANK` | the listening files | 60 s |
| `vc_extra.py BANK`, `check_extra.py BANK` | the first try-out of page 3's knobs, on the old reference in `history/` | 15 s each |
| `check_knobs.py BANK`, `demo_knobs.py BANK` | page 3 and the wider SCOP and DRFT (`docs/voyce_knobs_261220.md`) | 45 s, 15 s |
| `make_player.py MP3S OUT.html` | all demos on one page | 1 s |
| `make_page.py` | the same page maker as a function, for later pages | |
| `big_choir_size.py BANK` | Big Choir 20 or 14 singers: demos, singers, load | 30 s |

## What differs on purpose from the approved PC synth (`vsynth3.py`)

1. **The key starts the consonant.** The PC synth puts the vowel on the beat; an instrument cannot look ahead. `Synth(short=60)`, the default since the owner's choice (2026-12-20), limits the consonant to 60 ms by starting later inside its recording; `short=None` keeps it as recorded.
2. **A note does not know its length.** DAY, HEY and WOW move at a fixed speed, and the rest of the movement runs at double speed when the key comes up.
3. **Choirs: one piece of sound per pulse.** Each singer changes from consonant to vowel, or from vowel to vowel, at its own moment. `rule="fade"` is the full cross-fade, for comparison only.
4. **Levels** come from nine stored numbers a recording. The load test's square-root rule could be 10 dB off far from the recorded note.
5. Closing P and T are stored already cleaned. This also cleans Scat's BAP, DAP, BOP and BOOP, which the approved version left alone.
6. Bass clarity and HEY's breath are in the recordings, not filters.
7. Bass mouth grows from note 40 to 15 % at note 33. `mouth=False` turns it off.
8. ~~AIR~~ was tried and removed by the owner (2026-12-20).

## For stage 2

- Parts are 159 to 162 KB; about 185 KB fits an update. They are already compressed: packing them again saves only about 7 % (zlib).
- The decoder is 474 bytes of ColdFire code, compiled but never run on a ColdFire. The decoded bank is 10.4 MB in the sound chip.

## For stage 3

- `Synth.frame()` decides everything once a frame; `render()` then works out the samples for many pieces at once, in the chip's adding order. The chip does both frame by frame and must give the same bits.
- A singer of the pool holds four pieces of sound. A single voice (Scat, Scat F, Bass, Classic) takes three places: a consonant and two vowels. Choir singers take one.
- The first 16 knobs use the slots of the plan's section 5, page 3 those in `docs/voyce_knobs_261220.md`. VDLY rests at 36.
- Try the load of 12 high Choir notes early: see "Load" in the stage 1 note.
