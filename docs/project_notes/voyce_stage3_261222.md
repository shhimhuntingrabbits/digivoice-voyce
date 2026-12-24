# Voyce stage 3: the first voices on the sound chip (2026-12-22)

**What this is.** Stage 3 of `docs/voice_synth_chip_plan_261220.md`: the approved PC synth (stage 1) as chip code, its sounds read from the +Drive (stage 2), and the three knob pages. **Installed and PASSED on the unit, 2026-12-22: `docs/test_sheets/voyce_first_voices_261222_results.md`; its readings replace the estimates below.** It was installed with
`docs/test_sheets/voyce_first_voices_261222_instructions.md`, after the +Drive sheet (`docs/test_sheets/voyce_store_test_261220_instructions.md`).

**Build:** `firmware/builds/Digivoice_voyce_1.11_261222-132450.syx`: the build of the final check (120529, section below) plus starting values for REL, SUS and TAIL (next two sections). It replaces 130435, 120529 and 090624.

## In plain words

- **Voices.** Scat, Scat F, Bass, Choir and Big Choir, with consonants, closings, moving vowels, vibrato, tone and all 24 knobs. Classic is in too: the same engine plays it, so leaving it out would have been the extra work. Its listening round stays in stage 4.
- **The same sound as on the PC.** The chip code gives the PC synth's samples bit for bit in the emulator. The PC synth is the approved stage 1 one with six small rules a chip needs and the owner's SING knob (`engine/voyce/vy_ref.py`, top).
- **90 singers at once, not 96.** With 96 the estimate for 12 high Choir notes went over 70 %. The plan allowed for this step down. Notes over the limit get fewer singers each; none is left out.
- **Knobs.** The owner's order of 2026-12-22 and SING (frame place 29, rests at 127 = the whole choir, 0 = one singer, read when a note starts). `docs/voyce_knobs_261220.md`, first section.
- **The sounds take time.** Five seconds after start-up the build begins to send them, about 8 seconds' worth by count. Until the last piece is there Voyce is silent; other machines play as always.
- **A part that is missing or damaged** is silent; the rest sings. This build cannot write to the +Drive: it has no write call.

## Every other knob's starting value (build 132450, owner's request, 2026-12-22)

**One more value changed: the AMP page's SUS starts at 127** (stock: 96). At 96 the amp lowers every held note, by 0.9 dB after 0.1 s and 2.3 dB after 0.5 s (`engine/voyce/vy_level.py`, `checks/261222-131723_level/report.txt`). The approved sound has no such sag.
Same rules as REL: set when Voyce is picked (only if SUS is at stock's 96) or cleared, put back when you leave. REL carries a hidden mark (its lowest bit, 1/256 of a step) that says Voyce raised SUS, so a 127 you chose yourself is never touched. If a value sent from outside (a CC, a lock) wipes the mark, SUS stays at 127.

| Values looked at | Verdict |
|---|---|
| SIZE, TONE, CONS, VOWL, PTCH, GLID, RATE, VRAT 64; SPRD, SCOP, DRFT, VELO 64; ATK, VIB, RAND, STRK, OPEN, GRWL, ROBO 0; VDLY 36; SING 127 | kept: this is the sound the owner approved by ear |
| VOICE = SCAT, SYL = BAP | kept. VOICE does not set the other knobs yet (stage 5) |
| loudness from voice to voice | even: medians -14.6 to -15.4 dB, Big Choir -12.6 (`work/rest_levels.py`) |
| AMP ATK 8 | kept: it only softens the first 2 ms, where Voyce is still 20 dB or more below its consonant |
| AMP VOL 110 | kept, **to be judged by ear**: a held note is 7 to 9 dB softer than a fresh FM Tone on average, but its peaks are only about 2 dB lower (`work/fm_beside.py`). More would eat into the room big chords need. The sheet asks |

**Checked:** 21 situations (`vy_cf_emu.py picks`), and everything again: main processor, ten parts PASS (`engine/voyce/checks/261222-133307_cf`); whole firmware 14 of 14 (`261222-133740_firmware_all`); boots from reset (`firmware/boot_checks/boot_261222-133306.txt`).

## REL and TAIL set by Voyce (build 130435, owner's request, 2026-12-22)

The owner asked for good fade times as starting values. **REL starts at 100** (stock: 24), **TAIL at 76** (was 64): an open vowel fades over 140 ms instead of 70. The sound engine is unchanged, byte for byte.

| What you do | REL |
|---|---|
| pick Voyce in MACHINE SEL | up to 100; a higher value stays |
| pick another machine afterwards | back to 24, but only if it still reads 100 |
| clear the track, clear the AMP page, or hold the REL knob and press NO, on a Voyce track | 100 |
| load a saved sound | as saved |

- **Why 100:** 0.2 s after key up the amp has lost 24.7 dB at REL 24, 2.7 at 64, 1.8 at 80, 1.2 at 100, 1.1 at 110 (`engine/voyce/vy_fade.py`, `checks/261222-124849_fade/report.txt`; the build's own frames: 1.2 dB). The voice allocator does not read REL, so a long release takes no more voices than before.
- **Why 76:** with REL 100 an open vowel is 20 dB down after 95 ms (55 ms at TAIL 64). That is my choice, by numbers; the owner has not heard it. The sheet asks.
- **Fixed on the way:** holding a knob and pressing NO gave the borrowed WaveTone default (SING 50, ATK 100, TAIL 0). Now it gives Voyce's own. CLEAR used the track in front to choose the defaults; now it uses the machine being made.
- **Where:** `vy_pages.py` (`REST`, `REL_*`, `vx_pick`, `vx_fresh`, `vx_rest`), `vy_panel.py`: three more edits in the main program, at 0x4004cca4, 0x400e7d8e and 0x400682a4.
- **Checked:** 17 situations in the emulator, other machines and tracks included (`vy_cf_emu.py picks`, `checks/261222-130529_cf_picks`); the other nine parts (`checks/261222-130733_cf_...`); whole firmware 14 of 14 (`261222-131111_firmware_all`); the file against stock (`vy_image_audit.py`); `dnfw check` exit 0; boots from reset (`firmware/boot_checks/boot_261222-130733.txt`).

## The final check (2026-12-22, Extra effort): what it found

Every line of the engine, loader, +Drive reading and pages was read again against what the real instrument sends, and the cases no earlier check covered were tried.

**Fixed in build 120529:**

1. **Old sounds in memory.** The sound chip's big memory keeps its contents through a restart, and part of them through a short power cut. Voyce only looked for a marker there, so after an update, or a quick off and on, it could have used old or damaged sounds for the first 13 seconds,
   and a damaged one could have stopped the chip. It now wipes the marker in its first frame and waits for the sounds sent after this start.
2. **An LFO on PTCH moved in stairs.** An LFO moves a knob by less than one step at a time. Voyce read whole steps only, and one step of PTCH is 19 cents. PTCH, SIZE and VOWL are now read finely. A knob turned by hand sounds as before.
3. **A note held for more than three hours would never have ended.** The note's clock is a 32-bit number and stops counting there. It now goes back by half after an hour and a half.

**Not a fault, but you must know it: the AMP page's REL.** The last T, P or M of a word, and TAIL, sound after the key is up. The instrument's own release starts at the same moment, and at its standard 24 it makes them 14 dB quieter after 0.1 s and 25 dB after 0.2 s (`engine/voyce/vy_amp.py`).
At **REL 100** they lose about 1 dB. Voyce ends its notes by itself, so a high REL does no harm. **Since build 130435 Voyce sets it by itself** (section "REL and TAIL").

**Also learned:** between Voyce and the AMP page the instrument changes nothing but the level (20 dB down, flat from 125 Hz to 16 kHz). CONS alone can make a voice 12 dB louder; CONS, TONE and VELO all at 127 with a hard key 21 dB. Known faults of the sound chip itself (ADI's list, from digikit's
issue 289): Voyce's code triggers none. The finished file against stock, byte by byte: every changed byte is one of ours, dnfw's or a mod's.

## Load, by estimate

`engine/voyce/vy_cycles.py`, scaled to the owner's readings of the load test; only the unit decides.

| What | Percent |
|---|---|
| Voyce, nothing playing | 34.4 |
| 16 Scat notes | 42.0 |
| 4 Choir notes | 42.1 |
| 4 Big Choir notes | 56.4 |
| 16 Choir notes, LA | 62.5 |
| 12 high Choir notes held | 67.1 |
| the same, vowel moving, or VOWL, or OPEN with GRWL, turned up | 71.8 to 72.3 |
| starts of big chords | 43 to 48 |

The last held case is about 2 points over the 70 % line. If the unit agrees, the limit goes down a little.

## The parts (`engine/voyce/`)

| File | What |
|---|---|
| `vy_ref.py` | the reference: stage 1's synth with the chip's rules and SING |
| `vy_eng.py` | the engine, once, in a small language of our own; `vy_cc.py`, `vy_sched.py`, `vy_asm.py` turn it into C for the PC and into SHARC assembly |
| `vy_tables.py` | the 160,704 bytes of tables the engine reads |
| `vy_link.py` | links the chip code; `chip/261222-120425` is the one in the build |
| `vy_load.asm` | the load command: the first engine's, with room for 11 MB instead of 1.5 (one instruction differs) |
| `cf/vy_sound.c`, `vy_sound.py` | the loader on the main processor: tables, then the parts, 3,963 pieces, each answered; and what must arrive |
| `vy_pages.py`, `vy_panel.py`, `cf/vy_page.c` | pages, names, value texts, LFO destinations |
| `make_fw.py` | puts it all together with the seven mods, behind the gates |
| `vy_check.py`, `vy_chip.py`, `vy_firmware.py`, `vy_cf_emu.py`, `vy_forms.py`, `vy_cycles.py`, `vy_long.py`, `vy_anomaly.py`, `vy_image_audit.py`, `vy_amp.py` | the checks below |

**Memory.** Sound chip: L1 0x2DDC00 to 0x2EC000 (256 B spare), L2 0x200D0000 to 0x200E8000 (code 26,472 B, sounds played once at 0x200E5000), DDR 0x80600000 to 0x81100000 allowed, 0x81017F00 used. Main processor: pages 0x4670A000, loader 0x467F0000,
queue 0x46B00000, packed tables 0x46C00000, unpacked 0x46C20000, a part's buffer 0x46D40000, headers 0x46D70000.

## Checked

All in the emulator (digikit) or on the PC, on the build above; reports in `engine/voyce/checks/`.

| Check | Result |
|---|---|
| The rules of the reference against the approved stage 1 sound (at 96 singers) | the same but for two random-knob scenes, by 0.019 at most |
| PC build of the engine against the reference, 69 scenes (new: all knobs at their ends, LFOs on every knob, a note an hour and a half old) | 0 differ (`261222-120456_pc.txt`) |
| Chip code against the PC build, every sample and all it keeps, the same 69 | 0 differ (`261222-121800_chip.txt`) |
| The whole sound chip image: Voyce in the firmware's own frame routine, no sounds yet, old sounds left in memory, sounds arriving late, two parts missing, the panel's own frames, FM Tone as stock, the load command | 14 of 14 (`261222-122739_firmware_all`) |
| The main processor: 3,963 pieces of sound byte for byte, damaged or missing parts, empty +Drive, a silent sound chip, a project made and MIDI after the load, knobs, pages, names | PASS (`261222-120638_cf/REPORT.md`) |
| Notes over MIDI at five velocities: every word the engine reads as in the PC synth's frames | PASS (same report, "notes") |
| Every instruction form has run on a Digitone II before | 0 new (`261222-121805_forms.txt`) |
| The counters behind the load readings | 10 of 10 (`idlechk_261222-121809`) |
| `dnfw check`; memory, shift and +Drive gates (no write call) | exit 0, one expected warning (usbprobe); PASS (`engine/voyce/fw/261222-120524/`) |
| Start from cold, stock as control | no fault (`firmware/boot_checks/boot_261222-120637.txt`) |
| Notes held for minutes and hours, 16 voices of extreme knobs for 14 minutes, every memory access checked | PASS (`261222-123243_long.txt`) |
| Known faults of the sound chip that depend on the order of instructions | none (`vy_anomaly.py`) |
| The finished file against stock and the mods alone, byte by byte | PASS (`261222-121001_image.txt`) |

**A fault found while building, fixed before this check.** The approved PC synth wrote and read key velocity as 0 to 127. The instrument sends it times 256 (`docs/findings.md`, Q3). A normal key would have sung at a quarter of its level, other velocities anywhere. The sound you approved is unchanged; only the reading was wrong.
The builds before 090624 have this fault: do not use them.

## Not known until the unit says so

- The real load, and whether the sounds load as fast as counted.
- Whether an OS update leaves the parts on the +Drive alone (the +Drive sheet).
- Step locks, copy and paste, save and load with the new pages.
