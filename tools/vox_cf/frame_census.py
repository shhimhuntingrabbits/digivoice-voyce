"""Stage 5.2: frame-word census of VOX's knob slots 25..64 on the stock DSP.

    python -B tools\\vox_cf\\frame_census.py all  [--blocks 4] [--jobs 8] [--seed 500]   (new census_<stamp>/)
    python -B tools\\vox_cf\\frame_census.py group --machine M --filters F --blocks B --seed S --out FILE
    python -B tools\\vox_cf\\frame_census.py analyse DIR      (writes DIR/vox_slots.md and .json)
    python -B tools\\vox_cf\\frame_census.py flip DIR [--blocks 6]   (flip test of every shared reader's words)
    python -B tools\\vox_cf\\frame_census.py wordcheck --offset N [--machine 4]   (dnfw's sharc_frame_word_check.py)
    python -B tools\\vox_cf\\frame_census.py flipall [--machine 4]  (all 640 VOX-slot words flipped at once; control 0x74)

Runs dnfw's own `scripts/sharc_frame_census.py` (external/dn2_firmware_explore, AGPL-3.0-or-later,
Angel Linares, angellinares/dn2_firmware_explore; method after naturarum/dn2-cfw notes T6.0) unchanged,
in digikit's SHARC runner (external/digikit, ElekLabs/digikit), with:
  - the stock image = our firmware/stock/Digitone_II_OS1.11.syx (read only; section 7 is the same
    bytes as 1.12's, which dnfw's script names);
  - every output, log and temporary folder in our tree (tools/sharc_emu/out/ holds the engine-init
    snapshot, made 2026-12-11; results in tools/vox_cf/census_<stamp>/), nothing written to external/;
  - row owner words set to their track (owner of row r = r) before each block, as every real frame
    has them (dnfw's `diff --valid-owners`): fully random owners send the voice-mix loops'
    row pointers onto the frame image (dnfw docs/waverider-frame-words.md), which reads as a false
    "reader" of whatever words lie there.
dnfw's `all` re-runs its own file in subprocesses (which would lose these settings), so `all`
here starts this wrapper's `group` instead. Credited in CREDITS.md.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
DIGIKIT = PROJECT / "external" / "digikit"
STOCK = PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx"
NATIVE = PROJECT / "tools" / "sharc_native" / "shared-core" / "target" / "release" / "sharc_native.dll"
EMU_OUT = PROJECT / "tools" / "sharc_emu" / "out"

SLOT_BASE, SLOT_STRIDE = 218, 146          # dnfw.waverider.frame: track t's slot, params 25..64 first
OWNERS = 0xA5A                             # row r's owner track at +2r
VOX_SLOTS = range(25, 65)
VOX_KNOB = {}                              # slot -> knob, from docs/vox_engine_spec.md "slot map"
for first, names in ((25, "LANG BANK SYL TYPE AIR ATK GLID TAIL VIB VRAT SCOP RAND"),
                     (37, "SRC ROBO NASL QUAL PSPR FSPR TSPR VSPR DRFT SCAN LOOP"),
                     (48, "PTCH SIZE VOWL CONS VELO RATE TENS TILT RES VDLY FRY GRWL OPEN WNDR STRK SLOP AGE")):
    for i, n in enumerate(names.split()):
        VOX_KNOB[first + i] = n
MACHINE_NAMES = {0: "FM Tone", 1: "WaveTone", 2: "FM Drum", 3: "Swarmer", 4: "MIDI"}   # dnfw docs/machine-list.md


def slot_offset(track: int, k: int) -> int:
    return SLOT_BASE + SLOT_STRIDE * track + 2 * (k - 25)


def setup():
    sys.dont_write_bytecode = True
    os.environ.setdefault("DNFW_SHARC_NATIVE_LIB", str(NATIVE))
    os.environ["DNFW_DIGIKIT_SHARC"] = str(DIGIKIT)
    sys.path[:0] = [str(DNFW / "src"), str(DNFW / "scripts")]
    sys.path.append(str(PROJECT / "tools" / "pyvenv_digikit" / "Lib" / "site-packages"))
    import importlib
    for name in ("sharc_waverider_render", "sharc_waverider_voice", "sharc_waverider_m3",
                 "sharc_waverider_m4", "sharc_waverider_m5"):
        mod = importlib.import_module(name)
        if hasattr(mod, "OUT"):
            mod.OUT = EMU_OUT
        if hasattr(mod, "IMAGE"):
            mod.IMAGE = STOCK
    import sharc_frame_census as census
    import sharc_waverider_m4 as m4
    census.STOCK = STOCK
    plain = m4.unpack_call

    def unpack_valid_owners(state_runner, frame: bytes):
        f = bytearray(frame)
        for r in range(16):
            f[OWNERS + 2 * r:OWNERS + 2 * r + 2] = r.to_bytes(2, "little")
        return plain(state_runner, bytes(f))
    m4.unpack_call = unpack_valid_owners
    return census


def cmd_group(a) -> int:
    census = setup()
    return census.run_group(a)


def cmd_all(a) -> int:
    out = HERE / f"census_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    jobs = [(m, f) for m in range(5) for f in range(6)]
    running, t0 = [], time.time()
    for k, (m, f) in enumerate(jobs):
        while len([p for p in running if p.poll() is None]) >= a.jobs:
            time.sleep(2)
        cmd = [sys.executable, "-B", str(pathlib.Path(__file__)), "group", "--machine", str(m), "--filters", str(f),
               "--blocks", str(a.blocks), "--seed", str(a.seed + k), "--out", str(out / f"m{m}f{f}_s{a.seed}.json")]
        log = open(out / f"m{m}f{f}_s{a.seed}.log", "w")
        running.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(PROJECT)))
    for p in running:
        p.wait()
    print(f"{len(jobs)} groups done in {out} ({time.time() - t0:.0f} s)")
    return cmd_analyse(argparse.Namespace(dir=str(out)))


def load(d: pathlib.Path):
    """Per (track, slot): {pc: {machine: reads}} for reads outside the copy loops, and copy-loop counts."""
    COPY_LOOPS = {0x1C287D, 0x1C3030}
    per = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    copy = collections.Counter()
    blocks = collections.Counter()
    where = collections.defaultdict(set)          # (track, slot, pc) -> regions
    for fp in sorted(d.glob("m*f*.json")):
        j = json.loads(fp.read_text())
        m = j["machine"]
        blocks[m] += j["blocks"]
        for key, c in j["reads"].items():
            lab, w = key.split(":")
            byte = int(w) * 2
            rel = byte - SLOT_BASE
            if rel < 0:
                continue
            t, o = divmod(rel, SLOT_STRIDE)
            if t >= 16 or o >= 80:
                continue
            k = 25 + o // 2
            for pc, n in c.items():
                pc = int(pc)
                if pc in COPY_LOOPS:
                    copy[(t, k)] += n
                else:
                    per[(t, k)][pc][m] += n
                    where[(t, k, pc)].add(lab)
    return per, copy, blocks, where


def cmd_analyse(a) -> int:
    d = pathlib.Path(a.dir)
    per, copy, blocks, where = load(d)
    allpcs = collections.defaultdict(set)         # pc -> machines it read a VOX-slot word in
    for (t, k), pcs in per.items():
        for pc, ms in pcs.items():
            allpcs[pc] |= set(ms)
    machines_run = sorted(blocks)
    common = {pc for pc, ms in allpcs.items() if len(ms) > 1}
    rows, js = [], {"blocks_per_machine": dict(blocks), "slots": {}}
    for k in VOX_SLOTS:
        readers = collections.defaultdict(set)    # pc -> tracks
        rm = collections.defaultdict(set)         # pc -> machines
        for t in range(16):
            for pc, ms in per.get((t, k), {}).items():
                readers[pc].add(t)
                rm[pc] |= set(ms)
        copied = sum(copy[(t, k)] for t in range(16))
        shared = sorted(pc for pc in readers if len(rm[pc]) > 1)
        own = sorted(pc for pc in readers if len(rm[pc]) == 1)
        if shared:
            verdict = "CHECK"
        else:
            verdict = "safe"
        bym = collections.defaultdict(set)
        for pc in own:
            bym[next(iter(rm[pc]))].update(readers[pc])
        js["slots"][k] = {"knob": VOX_KNOB[k], "copy_reads": copied, "verdict": verdict,
                          "machine_readers": {str(m): sorted(f"{pc:#x}" for pc in own if m in rm[pc])
                                              for m in sorted(bym)},
                          "machine_tracks": {str(m): sorted(ts) for m, ts in bym.items()},
                          "shared_readers": {f"{pc:#x}": {"machines": sorted(rm[pc]), "tracks": sorted(readers[pc])}
                                             for pc in shared}}
        mtxt = ", ".join(f"{MACHINE_NAMES[m]} ({len(ts)}/16 voices)" for m, ts in sorted(bym.items())) or "none"
        stxt = "; ".join(f"{pc:#x} in " + "/".join(MACHINE_NAMES[m] for m in sorted(rm[pc])) for pc in shared) or "none"
        rows.append(f"| {k} | {VOX_KNOB[k]} | {copied} | {mtxt} | {stxt} | **{verdict}** |")
    lines = [f"# VOX slots 25..64: who reads their frame words on stock (census {d.name})", "",
             "Blocks per machine type (all 16 tracks that type, filters 0..5, random words, valid owners): "
             + ", ".join(f"{MACHINE_NAMES[m]}: {blocks[m]}" for m in machines_run), "",
             "Columns: copy reads = reads by the two unpack copy loops (they copy the whole frame, harmless); "
             "machine readers = DSP code seen reading the word only when the track's machine is that one type "
             "(that machine's own engine: it never runs for a VOX track); shared readers = code seen reading it "
             "under more than one machine type (would also run for a VOX track: must be checked).", "",
             "| slot | VOX knob | copy reads | machine-only readers (voices where seen) | shared readers | verdict |",
             "|---|---|---|---|---|---|", *rows, ""]
    if common:
        lines += ["Shared reader PCs (any word in slots 25..64): "
                  + ", ".join(f"{pc:#x} (types {','.join(map(str, sorted(allpcs[pc])))})" for pc in sorted(common)), ""]
    (d / "vox_slots.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (d / "vox_slots.json").write_text(json.dumps(js, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


def cmd_flip(a) -> int:
    """dnfw's census `diff` (valid owners) on the words of every shared reader, per machine type."""
    d = pathlib.Path(a.dir)
    js = json.loads((d / "vox_slots.json").read_text())
    words = sorted({slot_offset(t, int(k)) for k, s in js["slots"].items()
                    for r in s["shared_readers"].values() for t in r["tracks"]})
    if not words:
        print("no shared readers: nothing to flip")
        return 0
    census = setup()
    ws = ",".join(f"{w:#x}" for w in words)
    print(f"flipping {len(words)} words: {ws}")
    for m in range(5):
        census.run_diff(argparse.Namespace(machine=m, filters=a.filters, blocks=a.blocks, seed=a.seed,
                                           words=ws, valid_owners=True))
    return 0


def cmd_flipall(a) -> int:
    """dnfw's census `diff` (valid owners): all 640 VOX-slot words (slots 25..64, 16 voices) flipped at once,
    on --machine, against the same frames unflipped; then the control word(s) --control alone."""
    census = setup()
    words = ",".join(f"{slot_offset(t, k):#x}" for t in range(16) for k in VOX_SLOTS)
    for label, ws in (("VOX slots 25..64, all 16 voices (640 words)", words), (f"control {a.control}", a.control)):
        print(f"=== machine {a.machine} ({MACHINE_NAMES[a.machine]}), filters {a.filters}: {label}", flush=True)
        census.run_diff(argparse.Namespace(machine=a.machine, filters=a.filters, blocks=a.blocks, seed=a.seed,
                                           words=ws, valid_owners=True))
    return 0


def cmd_wordcheck(a) -> int:
    """dnfw's `scripts/sharc_frame_word_check.py`, unchanged, on one frame word: its stock-image path
    (00_Resources/..._dist.zip inside the clone) is redirected to our stock file by wrapping the two
    loaders it calls; everything else is dnfw's."""
    setup()
    import sharc_frame_word_check as fwc
    import sharc_waverider_m4 as m4
    import sharc_waverider_render as m1
    s7, isnd = m1.dn2_section7, m4.init_sound
    m1.dn2_section7 = lambda _image: s7(STOCK)
    m4.init_sound = lambda _image: isnd(STOCK)
    sys.argv = ["sharc_frame_word_check.py", "--offset", str(a.offset), "--width", "2",
                "--machine", str(a.machine), "--blocks", str(a.blocks)]
    return fwc.main()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("group")
    g.add_argument("--machine", type=int, required=True)
    g.add_argument("--filters", default="0")
    g.add_argument("--blocks", type=int, default=4)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--out", required=True)
    al = sub.add_parser("all")
    al.add_argument("--blocks", type=int, default=4)
    al.add_argument("--jobs", type=int, default=8)
    al.add_argument("--seed", type=int, default=500)
    an = sub.add_parser("analyse")
    an.add_argument("dir")
    fl = sub.add_parser("flip")
    fl.add_argument("dir")
    fl.add_argument("--filters", default="0,3")
    fl.add_argument("--blocks", type=int, default=6)
    fl.add_argument("--seed", type=int, default=1)
    fa = sub.add_parser("flipall")
    fa.add_argument("--machine", type=int, default=4)
    fa.add_argument("--filters", default="0,1,2,3,4,5")
    fa.add_argument("--blocks", type=int, default=6)
    fa.add_argument("--seed", type=int, default=7)
    fa.add_argument("--control", default="0x74", help="a word that matters (dnfw's control: a track level)")
    wc = sub.add_parser("wordcheck")
    wc.add_argument("--offset", type=lambda x: int(x, 0), required=True, help="frame byte offset")
    wc.add_argument("--machine", type=int, default=4)
    wc.add_argument("--blocks", type=int, default=3)
    a = ap.parse_args()
    return {"wordcheck": cmd_wordcheck, "group": cmd_group, "all": cmd_all, "analyse": cmd_analyse, "flip": cmd_flip,
            "flipall": cmd_flipall}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
