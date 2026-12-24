# Building Voyce

You make the firmware on your own computer, from your own copy of Elektron's OS file. The steps below are for Windows, the only system the build has been tried on. The commands go into a normal PowerShell window.

## What you need

| | Version used | For |
|---|---|---|
| Digitone II OS file | **1.11**, `Digitone_II_OS1.11.syx`, from Elektron's download page | the starting point |
| [Python](https://www.python.org) | 3.15, with NumPy 2.5 | the build scripts |
| [Git](https://git-scm.com) | any recent | fetching the other projects |
| [Rust](https://rustup.rs) | 1.98.1, with the Visual Studio C++ build tools | the sound chip assembler and the emulator |
| WSL with Ubuntu 24.04 | `gcc-m68k-linux-gnu` 13.3, `binutils-m68k-linux-gnu` 2.42 | the main processor's compiler |

Install NumPy:

```powershell
python -m pip install numpy
```

Install the main processor's compiler inside Ubuntu:

```powershell
wsl -u root apt-get install -y gcc-m68k-linux-gnu binutils-m68k-linux-gnu
```

## 1. Get Voyce and the projects it builds on

```powershell
git clone https://github.com/shhimhuntingrabbits/digivoice-voyce
```

```powershell
cd digivoice-voyce
```

Voyce was built against one exact version of each project. Newer versions may change the result or stop the build, so check out these commits.

**dnfw**, the build tools and the seven mods:

```powershell
git clone https://github.com/angellinares/dn2_firmware_explore external\dn2_firmware_explore
```

```powershell
git -C external\dn2_firmware_explore checkout 3e0a73f931d70447a13f8d573213a7d2d0f2f012
```

**digikit**, the emulator. The build also uses its instruction decoder:

```powershell
git clone https://github.com/ElekLabs/digikit external\digikit
```

```powershell
git -C external\digikit checkout 04f762ce9f3533cd9250af64954e765d7285b140
```

**selache**, the sound chip assembler. This commit is no longer on its main branch, so fetch it by name:

```powershell
git clone https://github.com/js216/selache external\selache_2b26d3b
```

```powershell
git -C external\selache_2b26d3b fetch origin 2b26d3b75c53063575bc5c820fa0d38879335187
```

```powershell
git -C external\selache_2b26d3b checkout 2b26d3b75c53063575bc5c820fa0d38879335187
```

Build the assembler:

```powershell
cargo +1.98.1 build --release -p selas --manifest-path external\selache_2b26d3b\Cargo.toml --target-dir tools\selache_build\target_2b26d3b
```

## 2. Add your OS file

Copy your own `Digitone_II_OS1.11.syx` into `firmware\stock\`. Then check that it is the file this build was made for:

```powershell
(Get-FileHash firmware\stock\Digitone_II_OS1.11.syx).Hash
```

It must print `2AF43E65E3D8390B41C9F66222620F8CCE027D73ED87DB00C80B440F628472E0`. The build stops if the file is a different one. Git ignores everything in `firmware\`, so the file can't be committed by accident.

## 3. Build Voyce

Turn the engine into sound chip code:

```powershell
python -B engine\voyce\vy_link.py
```

Compile the pages and the loader, and work out every change to the main program:

```powershell
python -B engine\voyce\make_fw.py gen
```

Put it all together with the seven mods:

```powershell
python -B engine\voyce\make_fw.py build
```

The result is `firmware\builds\Digivoice_voyce_1.11_<date>.syx`. The last lines should say `exit 0`. You will also see one warning that names five places. Four are `usbprobe` reading the sound chip's reply, which is how it measures load. The fifth is data in Voyce's packed tables that happens to look like an address.

## 4. Build the four sound installers

Voyce's sounds are too big for one update, so four extra builds put them on the +Drive, one part each. A fifth build only looks and writes nothing.

```powershell
python -B tools\vox_cf\vy_build.py all
```

This makes `Digivoice_voycelook_...` and `Digivoice_voycepart1_...` to `Digivoice_voycepart4_...` in `firmware\builds\`. In these builds the machine is still called VOX and sings only a test vowel. They exist to install the sounds.

## 5. Try each build in the emulator

Do this before anything goes near the instrument. Build the emulator's boot test once:

```powershell
cargo +1.98.1 build --release --locked -p elektron-native-boot --example boot_gate --manifest-path external\digikit\Cargo.toml --target-dir external\digikit\target
```

Then boot a build from cold, with stock 1.11 beside it for comparison. Put your own file name after `-Image`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\boot_check.ps1 -Image firmware\builds\YOUR_BUILD.syx
```

It should end with `BOOTED`.

## Is it the same as the tested build?

Yes, if you use the versions named above. On 2026-12-23 the Voyce firmware was rebuilt from this repository's files. The result was the same, byte for byte, as the build that was tested on the instrument (`261222-132450`). Its fingerprint is:

```
f7b328e48b7e5712260179bee24695c2d6f0b15d6c70dea5fb260cf6874b137c
```

Check yours, with your own file name:

```powershell
(Get-FileHash firmware\builds\YOUR_BUILD.syx).Hash
```

The read-only look build was rebuilt the same way and also matched byte for byte. The four part builds use the same script and files, but their rebuilds have not been compared yet. These are the fingerprints of the originals:

| Build | SHA-256 |
|---|---|
| look | `414c7ba7597aadadb1521654a7d314d3c94f0bf3c9cc89bd08ba10b177c82249` |
| part 1 | `6fb238e2398d2123aa2e226207aef8faeb3c6c43df47409e77c8f1999f27fbaf` |
| part 2 | `77582156c9fc35d9c8498d686f441502b3b7e2ba3f8f340afeecd444f84a733c` |
| part 3 | `01bdcbcd7a9adcbeb0fc533e242030009bd06e83c83128d2a4fbef0fbe374087` |
| part 4 | `523c8f0b2d81fd99442e5fd4ca1a4174012298e10cc71bb0fbf68dc735595949` |

## Do not share what you build

A finished `.syx` holds Elektron's whole operating system. In the tested build, 99.9 % of the main program is Elektron's, unchanged. Keep your builds to yourself and share this repository instead.

## The deeper checks

These were used during development and are here for anyone who changes the engine. They need more setup than the build, including digikit's native sound chip engine, and some expect files from earlier runs. Each script explains itself at the top.

| Script in `engine/voyce/` | What it checks |
|---|---|
| `vy_check.py` | The engine, compiled for the PC, against the Python reference |
| `vy_chip.py` | The sound chip code against the PC build, sample by sample |
| `vy_firmware.py` | The whole sound chip image, with stock machines beside Voyce |
| `vy_cf_emu.py` | The main processor: loading, knobs, pages, damaged sounds |
| `vy_image_audit.py` | That every changed byte in the finished file is accounted for |
