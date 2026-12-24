"""Stage 5.4 emulator check: VOX's ColdFire half in digikit's panel_drive (PC only, nothing for the instrument).

    python -B tools\\vox_cf\\emu_vox_check.py firmware\\builds\\Digivoice_voxcf_1.11_<stamp>.syx

Three runs from reset, each with SSI pacing (the audio-frame interrupt runs, 1,500 frames a second) and
every frame the ColdFire sends the DSP captured (dnfw's exchange point 0x400cf7be, 2,688 bytes):

- **defaults**: track 1 made a VOX in MACHINE SEL; the five SYN pages drawn; track 1's sound read
  (machine type byte, the 40 slot values); a live note held (TRIG 1) and the frames read: every slot
  25..64 on the sounding voice must be its default (vox_code.json "slots"), as the frame carries it.
- **turns**: the same set-up and held note, then every encoder on every page turned up, one at a time:
  between the frames before and after each turn, the only VOX slot words that may change are that
  knob's own (no slot folded into another word, no note word moved by a knob).
- **names**: LANG, BANK, SYL, TYPE turned with the screen drawn after each (value names), a header
  shown while a knob turns (long name), and the LFO page with its DEST cell turned (destination names).

Writes a NEW folder tools/vox_cf/emu_<stamp>/ with each run's raw output, the screens as .pbm and .png,
and REPORT.md. Exit 0 = defaults and turns pass (the screens are for a person to look at).

Steps and addresses from dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): the MACHINE SEL
sequence and frame capture of scripts/emu_trim_frames.py, the button codes of the firmware's own button
table (0x401f3824, as dnfw's scripts/emu_seqplay.py names them), track 1's sound address of
scripts/emu_waverider_captures.py. Emulator: digikit's panel_drive (ElekLabs/digikit). See CREDITS.md.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import struct
import subprocess
import sys
import zlib

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
PANEL = PROJECT / "external" / "digikit" / "target" / "release" / "examples" / "panel_drive.exe"
EXCHANGE, FRAME = "0x400cf7be", 2688
SOUND1 = 0x4210C0C0                        # track 1's sound (kit 0x4210c08c + 52)
SRC, MOD, YES, NO, DOWN, FUNC, TRIG1 = 2, 6, 10, 12, 14, 17, 25
HEADER, STRIDE = 218, 146                   # frame: voice v's slot s at 218 + 146 v + 2 (s - 25)


def slot_at(v: int, s: int) -> int:
    return HEADER + STRIDE * v + 2 * (s - 25)


def setup() -> list[str]:
    s = ["wait:1500M", f"tap:{NO}", "wait:60M"]
    s += [f"press:{FUNC}", f"tap:{SRC}", f"release:{FUNC}", "wait:60M"]        # MACHINE SEL (FUNC + SRC)
    s += [x for _ in range(4) for x in (f"tap:{DOWN}", "wait:20M")]           # down to VOX
    s += ["frame:machine_sel", f"tap:{YES}", "wait:200M", f"tap:{SRC}", "wait:80M"]
    return s


def run(image: pathlib.Path, steps: list[str], out: pathlib.Path, name: str) -> dict:
    d = out / name
    d.mkdir(parents=True)
    (d / "steps.txt").write_text("\n".join(steps) + "\n")
    cmd = [str(PANEL), str(image), "--ssi-hz", "96000", "--out", str(d),
           "--capture", f"{EXCHANGE}:1:{FRAME}", "--steps", f"@{d / 'steps.txt'}"]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=6000)
    (d / "stderr.txt").write_text(done.stderr[-20000:])
    lines = done.stdout.strip().splitlines()
    if not lines:
        raise SystemExit(f"{name}: no output: {done.stderr[-500:]}")
    result = json.loads(lines[-1])
    caps = result.pop("captures", [])
    (d / "result.json").write_text(json.dumps(result, indent=1))
    frames = [(c["icount"], bytes.fromhex(c["hex"])) for c in caps if len(c["hex"]) == 2 * FRAME]
    with open(d / "frames.bin", "wb") as f:
        for ic, fr in frames:
            f.write(struct.pack("<Q", ic) + fr)
    for p in sorted(d.glob("*.pbm")):
        png(p)
    print(f"  {name}: outcome {result.get('outcome')}, {len(frames)} frames, fault {result.get('fault')}", flush=True)
    result["frames"] = frames
    return result


def png(pbm: pathlib.Path) -> None:
    """128x64 P1 (ASCII) PBM -> PNG, scaled 4x (white on black, as the screen)."""
    toks = pbm.read_text().split()
    if toks[0] != "P1":
        raise ValueError(f"{pbm}: not an ASCII PBM")
    w, h = int(toks[1]), int(toks[2])
    px = toks[3:3 + w * h]
    sc = 4
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            row += (b"\xff" if px[y * w + x] == "1" else b"\x00") * sc
        rows += [b"\x00" + bytes(row)] * sc
    raw = b"".join(rows)

    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    pbm.with_suffix(".png").write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w * sc, h * sc, 8, 0, 0, 0, 0))
                                        + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def peeks(result: dict) -> list[dict]:
    return [r for r in result.get("results", []) if "peek" in r]


def u16(b: bytes, at: int) -> int:
    return b[at] << 8 | b[at + 1]


def sounding(frames, after: int) -> list[tuple[int, int, bytes]]:
    """(icount, voice, frame) for frames after ICOUNT whose voice has had a note-on and no note-off since."""
    out, voice = [], None
    for ic, fr in frames:
        if ic < after:
            continue
        on, off = u16(fr, 34), u16(fr, 36)
        if on:
            voice = (on & -on).bit_length() - 1
        if voice is not None and off >> voice & 1:
            voice = None
        if voice is not None:
            out.append((ic, voice, fr))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", type=pathlib.Path)
    ap.add_argument("--code", type=pathlib.Path, default=None)
    ap.add_argument("--only", choices=["defaults", "turns", "names"], action="append")
    a = ap.parse_args()
    code_path = a.code or sorted(HERE.glob("code_*/vox_code.json"))[-1]
    code = json.loads(code_path.read_text())
    slots = {int(s): v for s, v in code["slots"].items()}
    pages = code["pages"]
    knob_slot = {v["knob"]: s for s, v in slots.items()}
    out = HERE / f"emu_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    report = [f"# VOX ColdFire emulator check, {datetime.datetime.now():%Y-%m-%d %H:%M}", "",
              f"Image `{a.image.name}`; code `{code_path.relative_to(PROJECT)}`; panel_drive `{PANEL.relative_to(PROJECT)}`.", ""]
    ok = True
    want = set(a.only or ["defaults", "turns", "names"])

    if "defaults" in want:
        s = setup()
        for p in range(5):
            s += [f"frame:page{p + 1}", f"tap:{SRC}", "wait:80M"]
        s += [f"peek:{SOUND1}:{0xDF}", f"peek:{SOUND1 + 20 + 50}:80", "wait:20M",
              f"press:{TRIG1}", "wait:150M", f"peek:{SOUND1 + 20 + 50}:80", "frame:note_held",
              f"release:{TRIG1}", "wait:60M"]
        r = run(a.image.resolve(), s, out, "defaults")
        pk = peeks(r)
        report += ["## defaults", ""]
        mtype = bytes.fromhex(pk[0]["hex"])[0xDE] if pk else None
        report.append(f"- track 1's machine type byte after MACHINE SEL: **{mtype}** (VOX = 5)")
        ok &= mtype == 5
        bad_sound = []
        for label, p in (("after MACHINE SEL", pk[1] if len(pk) > 1 else None), ("note held", pk[2] if len(pk) > 2 else None)):
            if p is None:
                bad_sound.append(f"{label}: no read")
                continue
            b = bytes.fromhex(p["hex"])
            for s_ in range(25, 65):
                got = u16(b, 2 * (s_ - 25))
                if got != slots[s_]["default"]:
                    bad_sound.append(f"{label}: slot {s_} {slots[s_]['knob']} = {got:#06x}, default {slots[s_]['default']:#06x}")
        report.append(f"- the sound's 40 slot values (sound + 20 + 2 slot), after MACHINE SEL and with the note held: "
                      + ("**all at their defaults**" if not bad_sound else f"**{len(bad_sound)} differ**"))
        report += [f"  - {x}" for x in bad_sound[:80]]
        ok &= not bad_sound
        snd = sounding(r["frames"], pk[1]["icount"] if len(pk) > 1 else 0)
        report.append(f"- frames with a VOX note sounding: {len(snd)} (voices {sorted({v for _, v, _ in snd})})")
        bad_frame = set()
        for ic, v, fr in snd:
            if u16(fr, 148 + 2 * v) != 5:
                bad_frame.add(f"voice {v}: frame machine word {u16(fr, 148 + 2 * v)} (VOX = 5)")
            for s_ in range(25, 65):
                got = u16(fr, slot_at(v, s_))
                if got != slots[s_]["default"]:
                    bad_frame.add(f"voice {v}: slot {s_} {slots[s_]['knob']} frame word {got:#06x}, default {slots[s_]['default']:#06x}")
        if snd:
            ic, v, fr = snd[len(snd) // 2]
            report.append(f"- a sounding frame (voice {v}): note word {u16(fr, 2 + 2 * v):#06x} (note {u16(fr, 2 + 2 * v) >> 8}), "
                          f"velocity word {u16(fr, 52 + 2 * v):#06x}, machine word {u16(fr, 148 + 2 * v)}")
        report.append(f"- every slot 25..64 in the sounding voice's frame words: "
                      + ("**all at their defaults**" if snd and not bad_frame else f"**problems: {len(bad_frame)}**"))
        report += [f"  - {x}" for x in sorted(bad_frame)[:80]]
        ok &= bool(snd) and not bad_frame
        report += ["", "Screens: " + ", ".join(f"`defaults/{p.name}`" for p in sorted((out / 'defaults').glob('*.png'))), ""]

    if "turns" in want:
        s = setup() + [f"press:{TRIG1}", "wait:100M"]
        order = []
        for p in range(5):
            for k in range(8):
                # three turns 40M apart: a second turn 25M after the first was once dropped by the emulator
                # (TENS, emu_trace_tens_261215-2200), not by the firmware: a later turn moved it
                s += [f"peek:{SOUND1}:4"] + [f"turn:{k + 1}:20", "wait:40M"] * 3
                order.append(pages[p][k])
            s += [f"tap:{SRC}", "wait:60M"]
        s += [f"peek:{SOUND1}:4", f"peek:{SOUND1 + 20 + 50}:80", f"release:{TRIG1}", "wait:40M"]
        r = run(a.image.resolve(), s, out, "turns")
        pk = peeks(r)
        marks = [p["icount"] for p in pk[:41]]
        report += ["## turns (every knob turned up, one at a time, a note held)", ""]
        snd = sounding(r["frames"], 0)
        rows, fails = [], []
        for i, knob in enumerate(order):
            lo, hi = marks[i], marks[i + 1]
            seg = [(ic, v, fr) for ic, v, fr in snd if lo <= ic <= hi]
            if len(seg) < 2:
                fails.append(f"{knob}: no sounding frames in its window")
                continue
            v = seg[0][1]
            first, last = seg[0][2], seg[-1][2]
            moved = [s_ for s_ in range(25, 65) if u16(first, slot_at(v, s_)) != u16(last, slot_at(v, s_))]
            any_moved = sorted({s_ for _, _, fr in seg for s_ in range(25, 65)
                                if u16(fr, slot_at(v, s_)) != u16(first, slot_at(v, s_))})
            note_moved = any(u16(fr, 2 + 2 * v) != u16(first, 2 + 2 * v) for _, _, fr in seg)
            own = knob_slot[knob]
            good = any_moved == [own] and not note_moved
            rows.append(f"| {knob} | {own} | {u16(first, slot_at(v, own)):#06x} -> {u16(last, slot_at(v, own)):#06x} | "
                        f"{','.join(map(str, any_moved)) or '-'} | {'yes' if note_moved else 'no'} | {'PASS' if good else 'FAIL'} |")
            if not good:
                fails.append(f"{knob}: slots that moved {any_moved}, note word moved {note_moved}")
        report += ["| knob | its slot | its frame word | slots that moved | note word moved | |", "|---|---|---|---|---|---|"] + rows
        report += ["", f"**{40 - len(fails)} of 40 pass**" + ("" if not fails else ": " + "; ".join(fails)), ""]
        ok &= not fails and len(rows) == 40
        if len(pk) > 41:
            b = bytes.fromhex(pk[41]["hex"])
            report.append("Sound values at the end: " + ", ".join(f"{slots[s_]['knob']} {u16(b, 2 * (s_ - 25)):#06x}" for s_ in range(25, 65)))
            report.append("")

    if "names" in want:
        s = setup()
        s += ["frame:n_p1_start"]
        for i in range(4):
            s += ["turn:1:30", "wait:40M", f"frame:n_lang{i + 1}"]
        for i in range(4):
            s += ["turn:2:30", "wait:40M", f"frame:n_bank{i + 1}"]
        for i in range(4):
            s += ["turn:3:30", "wait:40M", f"frame:n_syl{i + 1}"]
        for i in range(3):
            s += ["turn:4:30", "wait:40M", f"frame:n_type{i + 1}"]
        s += ["turn:5:10", "wait:5M", "frame:n_header_size", "wait:300M"]
        for p in range(2, 6):
            s += [f"tap:{SRC}", "wait:60M", "turn:1:10", "wait:5M", f"frame:n_header_p{p}"]
        s += ["wait:300M", f"tap:{MOD}", "wait:80M", "frame:n_lfo"]
        for i in range(6):
            s += ["turn:4:10", "wait:40M", f"frame:n_lfo_dest{i + 1}"]
        r = run(a.image.resolve(), s, out, "names")
        report += ["## names (screens to look at)", "",
                   ", ".join(f"`names/{p.name}`" for p in sorted((out / 'names').glob('*.png'))), ""]

    report.insert(4, f"**Result: {'PASS' if ok else 'FAIL'}** (defaults and turns; screens are checked by eye)\n")
    (out / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"{'PASS' if ok else 'FAIL'}; report {(out / 'REPORT.md').relative_to(PROJECT)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
