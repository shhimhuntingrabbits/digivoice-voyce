# Voyce

**A singing voice machine for the Elektron Digitone II, running on OS 1.11.**

Voyce appears in MACHINE SEL next to the stock machines. You play notes, pick a voice and a syllable, and it sings: one scat singer, a bass, or a choir of up to 20 singers a note. It takes short recordings of real singers apart into single vocal-cord pulses and rebuilds them at any pitch, so the mouth keeps its shape when the note moves.

It is built on **[dnfw](https://github.com/angellinares/dn2_firmware_explore)** by Angel Linares and contributors, and includes seven of dnfw's mods, selected just because I like them, and Waverider gave me an example of how to build a new machine slot.

> **This repository has no firmware in it.** Digitone II and its OS belong to Elektron. Here you get Voyce's code, its sounds, and the steps to build it from your own copy of OS 1.11.
> Voyce is not made, supported or endorsed by Elektron. Installing modified firmware is at your own risk. Read [Installing](docs/installing.md) first, including the way back.

## Summary: the most important things

| | |
|---|---|
| **What it is** | A new machine, Voyce, in the machine slot dnfw's Waverider uses. The two can't be installed together |
| **Voices** | Six: Classic, Scat, Scat F, Bass, Choir, Big Choir |
| **Syllables** | Each voice has its own list, 13 to 28 names (BAP, DOOT, DOOWAH, LA, AH and more) |
| **Knobs** | 24, on three pages. Step locks on VOICE and SYL were tried on the instrument and work |
| **Notes** | Up to 16, with at most 90 singers at once. Bigger chords get fewer singers a note |
| **Sound chip load** | 33.7 % silent, 41.3 % with 16 Scat notes, 64.2 % with the heaviest ordinary chord measured. The project's limit is 70 % |
| **Tested on** | One Digitone II, OS 1.11, on 2026-12-22. All test steps passed |
| **Where the sounds live** | 643 KB on the +Drive, put there once by four extra installs, past the area Elektron uses |
| **Mods included** | lfolength, degreetranspose, arpscale, arpplocks, moddest, fxmod, usbprobe, all from dnfw |
| **You need** | A Digitone II, your own OS 1.11 file, a Windows PC, and a 5-pin DIN MIDI interface for recovery |
| **Licence** | Code AGPL-3.0-or-later. Voice recordings from VocalSet, CC BY 4.0 |

**Not known yet:** whether the sounds on the +Drive survive an Elektron OS update. If they don't, you install the four parts again; your projects are not involved.

## Start here

| If you want to | Read |
|---|---|
| See the voices, syllables and knobs | [Voices and knobs](docs/voices-and-knobs.md) |
| Understand how the engine works and how it was made | [How Voyce was built](docs/how-voyce-was-built.md) |
| Build it yourself | [Building](docs/building.md) |
| Put it on a Digitone II, and get back to stock | [Installing](docs/installing.md) |
| See whose work this stands on | [Credits](CREDITS.md) |

## The dnfw mods in the build

These seven mods are dnfw's work, used unchanged at commit [`3e0a73f`](https://github.com/angellinares/dn2_firmware_explore/tree/3e0a73f931d70447a13f8d573213a7d2d0f2f012). They are not copied here: the build takes them from your own clone of dnfw.

| Mod | What it does | Credit |
|---|---|---|
| `lfolength` | Fixes the LFO trig modes ONE and HALF, so they run one cycle or half a cycle from the start phase and then hold | dnfw |
| `degreetranspose` | Transposes a track by degrees of its scale, not by semitones | [w-winter](https://github.com/w-winter), in dnfw |
| `arpscale` | Makes the arpeggiator's step offsets follow the track's scale and root | [w-winter](https://github.com/w-winter), in dnfw |
| `arpplocks` | Lets you lock the arpeggiator's MODE, SPEED, RANGE and N.LEN per trig | dnfw |
| `moddest` | Opens 13 more parameters as LFO destinations | dnfw |
| `fxmod` | Lets an LFO move 24 Chorus, Delay and Reverb parameters | dnfw |
| `usbprobe` | Reads live state over USB, read-only. This project uses it to measure sound chip load | dnfw, after [digihealth](https://github.com/irpina/digihealth) |

Voyce's machine slot, page code, sound loader and build tools also come from dnfw, mostly from its **Waverider** machine. [CREDITS.md](CREDITS.md) has the details.

## What is in this repository

| Folder | What |
|---|---|
| `engine/voyce/` | The engine, its compiler, the knob pages, the loader, the firmware builder and the checks |
| `engine/samples/` | The PC version of the synth, and the scripts that made the sound bank |
| `data/voice_packs/` | The sound bank in its final form, and the larger bank it was cut from |
| `tools/vox_cf/` | The +Drive store, the builds that install the sounds, and code shared with the first engine |
| `tools/vox_hw/` | Read-only checks to run against a connected Digitone II |
| `docs/` | The guides above, and the original working notes in `docs/project_notes/` |

File names with `vox` or `vx` belong to VOX, the project's first engine. VOX was given up, but Voyce still uses its loader, page and build code.

## Licence

Voyce's code is **[AGPL-3.0-or-later](LICENSE)**, because it derives from dnfw. If you share a changed version, share its source under the same licence.

The voice recordings come from **VocalSet** by Julia Wilkins, Prem Seetharaman, Alison Wahl and Bryan Pardo, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). They were cut, levelled, resampled and compressed for Voyce. Keep that credit with anything you make from the sound bank.

"Elektron" and "Digitone" are trademarks of Elektron.
