# Voyce stage 2: the sound store on the +Drive (2026-12-20, session 37)

**What this is.** Stage 2 of `docs/voice_synth_chip_plan_261220.md`: the code that puts Voyce's four sound parts
(`data/voice_packs/voice_chip_bank_261220-120445/part1.vsb` .. `part4.vsb`, 643 KB, the bank the owner approved after stage 1)
onto the Digitone's own storage, the +Drive, through **four ordinary updates**, and checks them there. **Nothing new sings
yet**: the first singing Voyce build is stage 3. **Nothing has been flashed.** Only the owner installs these builds, with the sheet
`docs/test_sheets/voyce_store_test_261220_instructions.md`.

## In plain words

- **Where.** 4 MB from sector 0x700000 of the +Drive (3.5 GB in). Elektron's projects, sounds and kits end at 2.2 GB; dnfw's Waverider
  store is at 0x600000..0x641000. Nothing of stock's or Waverider's is anywhere near.
- **How a build writes.** Each part build carries **one** part. Four seconds after start-up, from the screen's task (never from the audio
  interrupt), it reads the two header copies, writes its part only if it is missing, older or damaged, reads it all back and compares it
  byte for byte, and only then writes the header copy that says "this part is good". The mark is written last, so a power cut leaves a part
  either good or simply absent, never half good. Then it reads every good part once more and checks its hash.
- **Before the first write ever,** it checks that the whole 4 MB is blank. If anything else is there, it writes nothing and says so.
- **Only one routine can write** (`vy_drive_write`), and it refuses every address that is not a header copy or inside a part's own
  space, and refuses when called with interrupts off. A gate checks the linked image: the stock write routine is called from that one
  place only; the read-only build has no write call at all.
- **What still sings.** Each build is the singer load test build that is on the unit now (`Digivoice_singtest_1.11_261220-093611.syx`)
  with two changes: the store, and **two singers kept of ten** (man m2 and woman f1), to make room for the part in the update. VOX still
  sings AH with SRC = 1..16 singers a note; OOH and the Bass sing AH too. The DSP half is unchanged (`tools/vox_cf/vseng_261220-093528`).

## The place, sector by sector (from 0x700000)

| Sectors | What |
|---|---|
| 0x0000 | header copy A (one sector) |
| 0x0400 | header copy B (one sector) |
| 0x0800 + (n - 1) x 0x400 | part n, n = 1..4, at most 512 KB each (the parts are 159 to 162 KB) |
| 0x1800..0x2000 | spare (Classic's part in stage 4 could go here, or in a larger header) |

Each header copy and each part starts its own 512 KB erase group, as dnfw's `docs/drive-storage-research.md` advises.

**A header** (512 bytes, big-endian): `VYST`, version 1, 128 header bytes, generation, 4 parts, 0x2000 sectors, then for each part
{flags (bit 0 = good), part number, start sector, length, XXH32 of the part file, sounds version}, and at byte 124 the XXH32 of bytes
0..123 (the firmware's own XXH32 at 0x4014be0e, as Waverider's store uses). A copy is valid when all of that checks, the generation is not
zero and every good entry names its own fixed place and a length of 28 bytes to 512 KB. **The valid copy with the higher generation wins**
(a tie keeps A), as in dnfw's Waverider store. A write always goes to the other copy, with generation + 1.

**Damage rules.** A part whose hash or `VSB1` fields do not check reads "damaged" and is written again by its own build. A header whose
hash does not check is ignored; if both copies are bad but carry our `VYST` mark, the place is still ours and the next part build starts a
new header from generation 0 (the parts it holds are written again by their builds). If neither copy carries the mark and the place is not
blank, it is somebody else's: nothing is written.

## Files (all new)

| File | What |
|---|---|
| `tools/vox_cf/csrc/vy_store.c` | the store (our own code; design after dnfw's Waverider store, credited). kept copies: `csrc/vy_store_first_261220-1745.c` (an unused function broke the read-only build) and `csrc/vy_store_second_261220-1802.c` (the guard without `noipa`); see "The builds" |
| `tools/vox_cf/csrc/vy_load.c` | copy of `vs_load.c` (the load test's table loader) whose UI hook also calls `vy_store_poll` |
| `tools/vox_cf/vy_data.py` | the load test's tables with only two singers' recordings (packed 13,328 B instead of 130,896) |
| `tools/vox_cf/vy_build.py` | `gen` / `build --part N` (N = 0 for the read-only look) / `all`; pins the DSP half and the bank; runs the RAM, D19 and store gates, then `dnfw check` |
| `tools/vox_cf/vy_store_gate.py` | the one-writer gate on the linked ColdFire code |
| `tools/vy_emu/` | digikit's `panel_drive` example copied with new steps (`carddump`, `until`, `call`) and a power cut during the boot (`--cut`), built as `vy_card_drive.exe`; older `main.rs` copies in `tools/vy_emu/history/` |
| `tools/vox_cf/vy_store_emu.py` | the emulator checks (below) |
| `tools/vox_hw/vy_store_read.py` | reads the store's 104-byte status record on the unit with usbprobe's PEEK (read-only), in plain words, PASS/FAIL |
| `docs/test_sheets/voyce_store_test_261220_instructions.md` | the owner's sheet; checked by `scripts/check_voyce_store_instructions_261220.py` |

RAM (all in stock's free area, checked by the RAM gate against the platform, every mod and stock): the part file at 0x46D00000 (up to
0x30000), the store's buffer 0x46D40000 (0x30000) and header buffers 0x46D70000 (0x600). The rest is the load test's layout.

## The builds (use only these five)

| # | Build | Carries | Update data (limit 2,097,152 B) | sha256 | Boots from reset |
|---|---|---|---|---|---|
| 0 | `firmware/builds/Digivoice_voycelook_1.11_261220-180458.syx` | nothing: the read-only look (no write call in it at all) | 1,912,744 B | `414C7BA7...C82249` | `firmware/boot_checks/boot_261220-181451.txt` |
| 1 | `firmware/builds/Digivoice_voycepart1_1.11_261220-180601.syx` | `part1.vsb` (165,836 B) | 2,089,944 B (7,208 to spare) | `6FB238E2...27FBAF` | `boot_261220-181454.txt` |
| 2 | `firmware/builds/Digivoice_voycepart2_1.11_261220-180706.syx` | `part2.vsb` (162,904 B) | 2,084,664 B | `77582156...A733C` | `boot_261220-181457.txt` |
| 3 | `firmware/builds/Digivoice_voycepart3_1.11_261220-180811.syx` | `part3.vsb` (165,808 B) | 2,081,400 B | `01BDCBCD...74087` | `boot_261220-181500.txt` |
| 4 | `firmware/builds/Digivoice_voycepart4_1.11_261220-180916.syx` | `part4.vsb` (163,936 B) | 2,087,928 B | `523C8F0B...95949` | `boot_261220-181503.txt` |

Full hashes are in each build's `tools/vox_cf/voyce_store/build_<stamp>_pN/build.json` and in the sheet. Every build: `dnfw check`
exit 0 (report `tools/vox_cf/voyce_store/build_<stamp>_pN/report.txt`), RAM gate, D19 byte gate and store gate PASS (`build_run3_261220.log`).

**Do not use the earlier builds of this session.** `..._261220-173957`, `-174234`, `-174342`, `-174448` (parts 1-4, first source) and
`..._261220-174626` (look), `-174729`, `-174835`, `-174942`, `-175047` (second source) came from the versions kept as
`csrc/vy_store_first_261220-1745.c` and `csrc/vy_store_second_261220-1802.c`: **their guard lets a write of a byte count that is not
whole sectors through** (see "What the checks found"). The look build has no writer, so `-174626` and `-180458` are the same bytes.

## Checks

**Emulator: PASS 76 of 76** (`tools/vox_cf/voyce_store/emu_261220-181006/REPORT.md`, `report.json`; `python -B tools\vox_cf\vy_store_emu.py`,
33 runs, each booted from reset, five at once, 262 s). digikit's card model with a sector overlay, as dnfw's `scripts/emu_waverider_pool.py` uses it
(`--card-extent`), in our copy `tools/vy_emu` (adds a card dump, direct calls and a power cut during the boot). The card is the owner's +Drive as
stock makes it: the control build (the load test on the unit now) booted twice on a blank card. What was checked:

- **The whole storage image before and after.** Stock rewrites about 200 commands' worth of its own sectors at every boot, the same bytes each time
  (from the second boot of a fresh card on; the control run shows this baseline). After the look, part 1, parts 2, 3, 4, the guard run and every
  refusal, **every sector outside Voyce's place is byte for byte as before**, and the place holds exactly what a model of the header and the part
  files says (header copies, parts, zero padding).
- **Each step:** look on stock's card (blank, read-only, nothing written); part 1 (4 writes: 3 slices of 64 KB and the mark; generation 1, copy A);
  part 2 (generation 2, copy B), part 3 (3, A), part 4 (4, B), all four good; each part build booted again: "already there", nothing written;
  an erased place (all 0xFF) taken as blank.
- **Power cuts** (the boot stopped at the build's N-th write call): A as part 2's second slice starts (128 sectors written), A2 20,000 instructions
  into it (256: the emulator writes a whole slice at once), B just before the mark (all 319 sectors written and read back, no mark), C while a
  damaged part 3 is rewritten (the mark cleared first, then 128 sectors). **After every cut the part reads "absent", never half good, the next
  boot writes it again and the place equals the uninterrupted run's.**
- **Damage refused:** one byte of part 2 (reads damaged; its build rewrites it; all four good again), a header entry naming another part's place
  (copy ignored), both header copies' hashed bytes (refused, place still ours; part 1's build starts the store again at generation 1), both
  header marks gone with data present (somebody else's: nothing written), a foreign sector in a blank place (nothing written, the sector named),
  a newer part 1 on the card (kept).
- **The guard:** `vy_drive_write` called directly with 13 bad ranges (project slot 1 at 0x58000, sector 0, one sector each side of the place,
  2-sector header writes, a range crossing part 1's end, the spare area, 0xFFFFFFFF, 0 bytes, 513 bytes, 512 KB + 512, the sector after the place)
  and one good one (part 4's last extent sector): **13 refused, the good one written, one sector in all.**

**Reader:** `python -B tools\vox_hw\vy_store_read.py selftest` PASS (judges the emulator's records as the sheet's `--expect` steps would).
**Sheet:** `python -B scripts\check_voyce_store_instructions_261220.py`: 20 commands checked, ALL CHECKS PASS.

### What the checks found (and was fixed in this session)

1. **The guard had a hole the source did not show.** GCC's interprocedural bit tracking saw that every caller inside `vy_store.c` passes whole
   sectors and removed the "bytes & 511" test from the compiled `vy_drive_write`, so a direct call with 513 bytes wrote 2 sectors (inside part 4's
   extent, so nothing outside the place was at risk). Fixed with `__attribute__((noipa))` on `allowed` and `vy_drive_write`; the guard test now
   refuses all 13. Lesson for stage 3 and later: a guard must be tested by calling it directly, not only read in the source.
2. Harness faults, not store faults: stock's own boot writes (the first baseline), stock's own calls of the write routine (the first power cuts
   counted them), and the store writing before the main screen (cuts are now made during the boot). Old harness versions in
   `tools/vox_cf/voyce_store/history/`, failing reports `emu_261220-175148` (53/68) and `emu_261220-175656` (72/76) kept.

## Risks and what is not known

- **OS updates.** Whether a later Elektron OS update (or the stock 1.11 recovery `.syx`) leaves sector 0x700000 alone is not known. Stock
  1.11 itself never touched it in the emulator. If an update clears it, the owner installs the four parts again; projects are not involved.
- **A torn sector.** The emulator writes a sector whole or not at all. Real eMMC may tear a sector in a power cut. The design does not rely
  on whole sectors: the part's hash and the header's hash catch a torn write, and the mark is written last.
- **The real eMMC's speed.** Part 1 is 324 sector writes in three commands plus a read-back of the part and a check of every good part; the emulator's
  card answers at once, so it says nothing about the real time. The sheet waits 30 seconds after the restart before reading.
- **A torn slice.** The emulator writes each 64 KB command whole; the cuts land between commands. The hashes would catch a half-written command.
- **The DMA WARN** of `dnfw check` names five places: usbprobe's four (expected, as on every build) and one byte pattern inside the packed
  sound tables or the part file that happens to look like an address in stock's DMA section (`0x46c00686` in the look build, `0x46d2364a`
  in a part build). It is data, not code.
- **Fewer singers.** The two kept singers are enough for the load test's sound check; this build is not for judging Voyce's sound.

## For stage 3

The singing build reads the parts with the stock read routine (0x4012C59A) from the screen's task, after checking the header exactly as
`vy_store.c` does (`hdr_ok`, `part_ok`), and refuses to sing a part that is not marked good. It needs none of the write code.
