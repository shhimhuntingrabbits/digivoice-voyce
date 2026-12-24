# Credits

Voyce stands on other people's work. This page names what was used, by whom, and under which licence. Files with code taken from another project also say so at the top.

None of these projects or people is affiliated with Elektron, and none of them has endorsed Voyce.

## dnfw: the foundation

**[dn2_firmware_explore (dnfw)](https://github.com/angellinares/dn2_firmware_explore)** by Angel Linares and contributors. Licence: AGPL-3.0-or-later. Used at commit `3e0a73f931`. Voyce derives from it, so Voyce has the same licence.

**The seven mods in the build** are dnfw's, unchanged: `lfolength` 1.0.1, `degreetranspose` 0.1.1, `arpscale` 0.2.1, `arpplocks` 0.1.2, `moddest` 1.0.0, `fxmod` 1.0.2 and `usbprobe` 0.1.1. `arpscale` and `degreetranspose` are the work of [w-winter](https://github.com/w-winter).

**Code adapted from dnfw**, mostly from its Waverider machine:

| In Voyce | From dnfw |
|---|---|
| The machine slot, MACHINE SEL entry, page hooks, names and value texts (`vy_panel.py`, `vy_pages.py`, `vox_coldfire.py`, `vox_pages.py`) | `src/dnfw/waverider/coldfire.py`, `pages.py` |
| The page drawing (`cf/vy_page.c`, `vx_page.c`) | `csrc/waverider/page.c` |
| Sending sounds to the sound chip (`cf/vy_sound.c`, `vx_load.c`, `vs_load.c`, `vy_load.c`) | `csrc/waverider/loader.c` |
| The sound chip's load command (`vy_load.asm`, `vx_load.asm`) | `csrc/waverider/sharc/load.asm` |
| The sound chip image, main loop and load counters (`vox_dsp.py`, `vox_engine.py`, `vy_link.py`) | `src/dnfw/waverider/dsp.py`, `machine5_live.asm`, `block_count.asm`, `idle_load.asm` |
| The measuring variant (`vox_meas.py`) | `loadmap.asm`, `loadmap.py` |
| The firmware builder (`make_fw.py`, `gen_vox_code.py`, `vox_mod.py`) | `scripts/gen_waverider_code.py`, `src/dnfw/mods/waverider.py` |

**Used as tools or knowledge:** dnfw's packing, signing and checking of OS files, its emulator scripts and USB probe tools, its memory maps, load measurements and +Drive research, and its recovery procedure. The design of Voyce's +Drive store follows Waverider's store, in our own code.

dnfw itself builds on elektron-firmware-tool (Marcel Bierling), octa-bt-pt (Bryan Tysinger), octabam (Sam Banks), midisc, octamax and digihealth. Their notices are kept in [`third_party/dnfw/THIRD-PARTY.md`](third_party/dnfw/THIRD-PARTY.md).

## The voices

**VocalSet: A Singing Voice Dataset** by Julia Wilkins, Prem Seetharaman, Alison Wahl and Bryan Pardo, ISMIR 2018. [doi:10.5281/zenodo.1442513](https://zenodo.org/records/1442513). Licence: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Voyce's sounds are made from singers m1, m2, m3, m4, m6, m8, f1, f2, f3, f5 and f7. **Changes made:** cut, levelled, resampled to 24 kHz and compressed to 4 or 8 bits, some consonants used backwards, and Classic re-synthesised from the mouth shapes of m1 and m2. This credit has to travel with the sound bank, and with any firmware that holds it.

## Tools

| Tool | By | Licence | Used for |
|---|---|---|---|
| [digikit](https://github.com/ElekLabs/digikit) | ElekLabs | AGPL-3.0-or-later | Emulating both processors. `tools/vy_emu/` is a changed copy of its `panel_drive` example. The build uses its instruction decoder |
| [selache](https://github.com/js216/selache) | Jakob Kastelic | GPL-3.0 | Assembling the sound chip code. Run as a tool; nothing of it is in Voyce |
| GCC and binutils for m68k | GNU project | GPL | Compiling the main processor code |
| [NumPy](https://numpy.org) | NumPy developers | BSD-3-Clause | The PC synth and the build scripts |
| wav2vec2 phoneme recognisers ([1](https://huggingface.co/facebook/wav2vec2-lv-60-espeak-cv-ft), [2](https://huggingface.co/facebook/wav2vec2-xlsr-53-espeak-cv-ft)) | Meta AI | Apache-2.0 | Scoring syllables on the PC. Not included here |

## Published methods

These are ideas from papers. No code was copied.

| Method | Source |
|---|---|
| PSOLA, the way Voyce changes pitch | E. Moulines, F. Charpentier, *Speech Communication* 9 (1990) 453-467 |
| ADPCM, the 4-bit storage | P. Cummiskey, N. S. Jayant, J. L. Flanagan, *Bell System Technical Journal* 52 (1973) 1105-1118 |
| Mu-law, the 8-bit storage | ITU-T G.711 |
| Lattice form of linear prediction | F. Itakura, S. Saito, 1971 |
| Evenly spread switching moments | J. G. van der Corput, 1935 |
| Register allocation in the compiler | M. Poletto, V. Sarkar, *ACM TOPLAS* 21 (1999) 895-913 |
| The LZ4 block format, for the packed tables (own code) | Yann Collet, [lz4](https://github.com/lz4/lz4) |
| Sound chip instruction encodings and timing (facts only) | Analog Devices, *SHARC+ Core Programming Reference*, Rev 1.5 |

## The first engine's data

Some files of VOX, the first engine, are still needed to build the sound installers: `engine/reference/` and `data/banks/syllables.csv`. Voyce's voices do not use them.

- **Synthesis methods:** D. H. Klatt, *JASA* 67(3), 1980 (also consonant values and the nasal pole); A. E. Rosenberg, *JASA* 49(2B), 1971; V. Välimäki and A. Huovilainen, *IEEE Signal Processing Magazine* 24(2), 2007; V. Välimäki, J. Pekonen and J. Nam, *JASA* 131(1), 2012; F. Esqueda, V. Välimäki and S. Bilbao, DAFx-16, 2016.
- **Ideas:** G. Fant, *Acoustic Theory of Speech Production*, 1960; D. H. Klatt and L. C. Klatt, *JASA* 87(2), 1990; J. Sundberg, *The Science of the Singing Voice*, 1987; P. C. Delattre, A. M. Liberman and F. S. Cooper, *JASA* 27(4), 1955; H. M. Sussman and others, *JASA* 90(3), 1991. Mutable Instruments Plaits by Émilie Gillet and SAM inspired the approach.
- **English vowels:** G. E. Peterson and H. L. Barney, *JASA* 24(2), 1952; J. Hillenbrand, L. A. Getty, M. J. Clark and K. Wheeler, *JASA* 97(5), 1995, data © James Hillenbrand, through [Santiago Barreda's repository](https://github.com/santiagobarreda/hillenbrand_et_al_1995) (MIT).
- **French vowels:** Calliope, *La parole et son traitement automatique*, 1989; C. Gendrot and M. Adda-Decker, Interspeech 2005.
- **Italian vowels:** F. E. Ferrero and others, *Italian Linguistics* 4, 1978, read from B. M. Salvadalena's thesis, Università di Pavia, 2026.
- **Russian vowels:** A. Timberlake, *A Reference Grammar of Russian*, 2004, read from a chart by Любослов Езыкин on Wikimedia Commons (CC BY-SA 4.0).
- **Japanese vowels:** H. Kasuya, H. Suzuki and K. Kido, *J. Acoust. Soc. Jpn.* 24(6), 1968.
- **German vowels:** S. Heid, M.-B. Wesenick and C. Draxler, ICPhS 1995.
- **Loudness curve:** A-weighting, IEC 61672-1.

## Elektron

Digitone II and its operating system are Elektron's. This repository contains no Elektron firmware. You supply your own OS file, and every build is made from it on your own computer. "Elektron" and "Digitone" are trademarks of Elektron.
