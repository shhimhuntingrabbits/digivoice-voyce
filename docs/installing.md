# Installing Voyce

**Modified firmware is at your own risk.** Elektron does not support it. This build has run on one Digitone II. Read this page to the end before you send anything.

These steps are for OS 1.11 only. Elektron does not support going back from OS 1.12 to 1.11.

## Before you start

1. **Practise the way back first.** Do the recovery at the bottom of this page once, with Elektron's own 1.11 file, while everything still works. If you can't do it, don't install modified firmware.
2. **Back up your projects** with Elektron Transfer. The sound installers write to the +Drive, where your projects are stored.
3. **Photograph your project list** in MANAGE PROJECTS, which also shows empty slots. You compare against it later.
4. **Boot every build in the emulator** ([Building, step 5](building.md#5-try-each-build-in-the-emulator)).
5. **Don't install Voyce beside dnfw's Waverider.** They use the same machine slot.

You need USB for the installs, and a **5-pin DIN MIDI interface** for recovery. Recovery does not work over USB.

## 1. Put the sounds on the +Drive

You do this once. Send each file with Elektron Transfer. The Digitone shows `UPGRADING... DO NOT TURN OFF` and restarts by itself. **Never switch it off while that is on the screen.**

| Order | File | What it does |
|---|---|---|
| 1 | `Digivoice_voycelook_...` | Only looks at the place for the sounds. It has no code that can write |
| 2 to 5 | `Digivoice_voycepart1_...` to `part4_...` | Each writes one part, reads it back, and only then marks it good |

After each restart, wait 30 seconds, close Transfer, and check. After the first file:

```powershell
python tools\vox_hw\vy_store_read.py read --expect look
```

After a part file, use its number (here part 1):

```powershell
python tools\vox_hw\vy_store_read.py read --expect 1
```

Go on only if it ends in `ALL PASS`. If anything else appears, stop and compare your project list with the photographs.

While these builds are on the Digitone, select a track that isn't VOX before you use CREATE NEW or CLEAR.

**Why your projects should be safe.** The sounds go 3.5 GB into the +Drive, and Elektron's own data ends at 2.2 GB. Only one routine can write, and it refuses every address outside Voyce's 4 MB. If the place already holds something unknown, nothing is written. If the power goes off halfway, that part reads as missing and is written again next time. In the emulator, no byte outside the place changed. On the one real unit, the projects were fine afterwards.

## 2. Install Voyce

1. Send `Digivoice_voyce_1.11_...` with Transfer, and wait for the restart.
2. Wait 30 seconds, close Transfer, and check that the sounds have arrived:

   ```powershell
   python tools\vox_hw\vy_sound_read.py read
   ```

   It should end in `ALL PASS`.
3. Compare your project list with the photographs.
4. Turn the volume down. Pick **Voyce** in MACHINE SEL on an empty track and play a note.

Voyce is silent for about 15 seconds after every start while its sounds load. If a part is missing, only the voices that need it stay silent. The choirs need all four.

## Measuring the load yourself

The `usbprobe` mod lets dnfw's tool read how busy the sound chip is:

```powershell
python external\dn2_firmware_explore\tools\dn2sharc_load.py my-test --idle --n 10
```

## The way back to stock

If the Digitone still starts, send Elektron's own `Digitone_II_OS1.11.syx` over USB with Transfer.

If it does not start:

1. Switch it off. Hold **FUNC** while you switch it on, to reach the Early Start-up Menu.
2. Press **TRIG 4** for OS UPGRADE.
3. Connect your MIDI interface's **OUT** to the Digitone's **MIDI IN** with a 5-pin DIN cable.
4. Send Elektron's `Digitone_II_OS1.11.syx` from Transfer's SysEx Transfer window. DIN MIDI is slow, so this takes more than ten minutes. Don't interrupt it.

This menu is separate from the operating system, so it works even when a modified OS does not. dnfw's [flashing guide](https://github.com/angellinares/dn2_firmware_explore/blob/3e0a73f931d70447a13f8d573213a7d2d0f2f012/docs/flashing.md) describes the same route in more detail.

Voyce's sounds stay on the +Drive after you go back. Stock firmware does not use that area.
