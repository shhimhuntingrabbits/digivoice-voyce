"""VOX's table loader on the ColdFire, in digikit's panel_drive (stage 5.5, 2026-12-16; PC only).

    python -B tools\\vox_cf\\emu_vox_load.py SYX [--code tools\\vox_cf\\code_<stamp>\\vox_code.json] [--wait 1200M]

SYX is a VOX build with the loader (build_vox.py). The image boots from reset; the code json says where the loader's
status and queue are. Writes a NEW folder tools/vox_cf/emuload_<stamp>/ (REPORT.md, the frames the ColdFire sent,
the run's JSON). Exit 0 = PASS.

**How it plays the exchange.** digikit's emulator runs no audio ISR here (no `--ssi-hz`), so, as dnfw's
`scripts/emu_waverider_pool.py` does for Waverider, this calls the ISR's function itself from the UI loop
(`--call-at 0x4002e464 --call-fn vx_frame_src`, a `send:` step a call, the frame being a quiet one: masks zero), reads
the chunk the loader picked from its queue, and answers as the DSP's load command does: the chunk's sequence in reply
word 6 (0x800053a4 + 0x18).

| check | must hold |
|---|---|
| the frames | all 433 the loader sends are `vox_tables.load_frames()`'s, byte for byte (DSP view): the tables in 432 chunks of 2,672 B from AREA + 0x1000 on, then the 32-byte header to AREA + 0; the same frames `sharc_vox_load.py` part 3 runs through the DSP's handler |
| unpacked | the ColdFire's copy of the tables (`vox_tables.CF_TABLES`, 0x46C20000 since 2026-12-16; 0x46D00000 before) is vox_data.bin with each byte pair swapped (vox_tables.swapped), whole |
| done | vx_load: state DONE, header acknowledged, every chunk acknowledged once, none resent, refused or timed out |
| no answer | a second boot, never acknowledged: 8 timeouts in a row, then FAILED; the header never acknowledged (VOX stays silent) |
| bus after DONE | (added 2026-12-16, after the V04 at 0x46E00060 on the unit) a third boot loads the tables to DONE, then the panel opens SETTINGS > PROJECT > LOAD PROJECT > CREATE NEW (a project load: the emulator serves no card, so CREATE NEW is the one project it can open), then a MIDI CC and an NRPN arrive on the DIN input. dnfw's hook bus (0x46E00000) must keep its dispatcher code (from +0x60, byte for byte dnfw's `platform_code.json`) and its three handler tables (this build's subscribers, read at boot while the loader is still WAITING or UNPACKING) to the end, the run must end without a fault, and `ev_param_slot`, `ev_param_cc` and `ev_param_nrpn` must each run after DONE |

Uses dnfw's method (angellinares/dn2_firmware_explore, AGPL-3.0-or-later; scripts/emu_waverider_pool.py) and
digikit's panel_drive (ElekLabs/digikit, AGPL-3.0-or-later). See CREDITS.md. Our own code otherwise.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import struct
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
PANEL = PROJECT / "external" / "digikit" / "target" / "release" / "examples" / "panel_drive.exe"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vox_tables as VT                            # noqa: E402

UI_LOOP = 0x4002E464
REPLY_ACK = 0x800053A4 + 0x18
FRAME = VT.FRAME_BYTES
QUIET = "00" * 44
FIELDS = "magic state queued sent resent acked refused timeouts held unpacked queued_bytes want_bytes sum header_acked".split()
STATES = ["WAITING", "UNPACKING", "ANNOUNCED", "DONE", "FAILED", "BAD_TABLES"]
QUEUE_SLOTS = 16
NO, SETTINGS, YES, UP, DOWN = 12, 8, 10, 11, 14  # DN2 panel codes (dnfw scripts/emu_waverider_projects.py)
PLATFORM_JSON = PROJECT / "external" / "dn2_firmware_explore" / "src" / "dnfw" / "mods" / "platform_code.json"
CC = "b0" + "17" + "40"                            # channel 1, CC 23, value 64
NRPN = "b06301" + "b06208" + "b00640"              # channel 1, NRPN 1:8, data entry 64


def taps(*keys, wait="40M"):
    return [s for k in keys for s in (f"tap:{k}", f"wait:{wait}")]


def create_new_project():
    """SETTINGS > PROJECT > LOAD PROJECT, then CREATE NEW (the list's only row with no card), confirmed: as dnfw's
    emu_waverider_projects.py does it."""
    return (taps(NO, NO, NO, SETTINGS, YES) + taps(UP, UP, UP) + taps(YES, wait="60M") + taps(*([UP] * 10))
            + ["frame:proj_list"] + taps(YES, wait="80M") + ["frame:proj_ask"] + taps(YES, wait="900M")
            + ["frame:proj_done"] + taps(NO, NO, NO))


def swap16(b: bytes) -> bytes:
    out = bytearray(b)
    out[0::2], out[1::2] = b[1::2], b[0::2]
    return bytes(out)


def fields(hexdata: str) -> dict:
    vals = struct.unpack(f">{len(FIELDS)}I", bytes.fromhex(hexdata)[:4 * len(FIELDS)])
    return dict(zip(FIELDS, vals))


def drive(syx, symbols, steps, work: pathlib.Path, name: str, extra=()) -> dict:
    step_file = work / f"{name}_steps.txt"
    step_file.write_text("\n".join(steps) + "\n")
    cmd = [str(PANEL), str(syx), "--out", str(work / name), "--call-at", f"{UI_LOOP:#x}",
           "--call-fn", f"{symbols['vx_frame_src']:#x}", *extra, "--steps", "@" + str(step_file)]
    (work / name).mkdir()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
    (work / f"{name}_stdout.json").write_text(r.stdout, encoding="utf-8")
    lines = r.stdout.strip().splitlines()
    if not lines:
        raise SystemExit(f"panel_drive said nothing: {r.stderr[-2000:]}")
    return json.loads(lines[-1])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("syx", type=pathlib.Path)
    ap.add_argument("--code", type=pathlib.Path, default=None)
    ap.add_argument("--wait", default="1200M", help="instructions past the UI (the loader starts at 5 s)")
    a = ap.parse_args()
    code = (a.code or sorted(HERE.glob("code_*/vox_code.json"))[-1]).resolve()
    a.syx = a.syx.resolve()
    spec = json.loads(code.read_text())
    if "load" not in spec:
        raise SystemExit(f"{code} has no table loader")
    symbols = dict(spec["load"]["symbols"])
    # vx_frame_src is not an entry the json names; the hook jumps to it: find it in the hook's code
    out = HERE / f"emuload_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    loader = next(c for c in spec["load"]["chunks"] if c["load"] == 0x467F0000)
    img = bytes.fromhex(loader["code"])
    hook = symbols["vx_frame_hook"] - loader["load"]
    # vx_frame_hook: move.l abs,%d0 (6) ; bne.s (2) ; pea abs (6) ; jsr abs.l (4ef9 + 4)
    if img[hook + 14:hook + 16] != b"\x4e\xb9":
        raise SystemExit("vx_frame_hook is not laid out as expected: cannot find vx_frame_src")
    symbols["vx_frame_src"] = struct.unpack_from(">I", img, hook + 16)[0]
    status_at, status_len = symbols["vx_load"], 4 * len(FIELDS)
    status = f"peek:{status_at:#x}:{status_len}"

    want = VT.load_frames()
    data = VT.tables()
    steps = [f"wait:{a.wait}", status]
    for k, f in enumerate(want):
        seq = struct.unpack_from("<I", f, 8)[0]
        # the first call takes the last acknowledgement; the UI pass queues what comes next; two quiet frames send it
        steps += [f"send:{QUIET}", "wait:20M", f"send:{QUIET}", f"send:{QUIET}",
                  f"peek:{VT.CF_QUEUE + FRAME * (k % QUEUE_SLOTS):#x}:{FRAME}", f"poke:{REPLY_ACK:#x}:{seq:08x}"]
    steps += [f"send:{QUIET}", "wait:20M", f"send:{QUIET}", status,
              f"peek:{VT.CF_TABLES:#x}:{len(data)}"]
    run = drive(a.syx, symbols, steps, out, "acked")
    res = [r for r in run["results"] if "hex" in r]
    first, last = fields(res[0]["hex"]), fields(res[-2]["hex"])
    got = [swap16(bytes.fromhex(r["hex"])) for r in res[1:-2]]
    held = bytes.fromhex(res[-1]["hex"])
    (out / "frames_dsp_view.bin").write_bytes(b"".join(got))
    bad = [k for k, (g, w) in enumerate(zip(got, want)) if g != w]

    silent = drive(a.syx, symbols, [f"wait:{a.wait}"] + [f"send:{QUIET}"] * 300 + ["wait:20M", status], out, "silent")

    plat = json.loads(PLATFORM_JSON.read_text(encoding="utf-8"))["bus"]
    bus_at, bus_code = plat["load"], bytes.fromhex(plat["code"])
    entries = {k: v for k, v in plat["symbols"].items() if k in ("ev_param_slot", "ev_param_cc", "ev_param_nrpn")}
    bus_peek = f"peek:{bus_at:#x}:{len(bus_code)}"
    exchange = [s for s in steps[2:-1]]                       # the acked run's exchange, up to its final status peek
    after_steps = ([f"wait:{a.wait}", status, bus_peek] + exchange + [bus_peek] + create_new_project() + ["wait:200M", f"midi:{CC}",
                   "wait:200M", f"midi:{NRPN}", "wait:200M", "midistatus", status, bus_peek])
    regs = ",".join(f"{v:#x}" for v in entries.values())
    after = drive(a.syx, symbols, after_steps, out, "after", extra=["--regs-at", regs])
    ares = [r for r in after["results"] if "hex" in r]
    done_at = ares[-4]["icount"] if len(ares) >= 4 else None  # the status peek right after the exchange
    a_first_bus = bytes.fromhex(ares[-3]["hex"]) if len(ares) >= 3 else b""
    a_status = fields(ares[-4]["hex"]) if len(ares) >= 4 else {"state": 99}
    a_last_bus = bytes.fromhex(ares[-1]["hex"]) if ares else b""
    a_boot_status = fields(ares[0]["hex"]) if ares else {"state": 99}
    a_boot_bus = bytes.fromhex(ares[1]["hex"]) if len(ares) > 1 else b""
    TABLES = 0x60                                             # three 32-byte handler tables (this build's subscribers)
    bus_ok = (len(a_first_bus) == len(bus_code) and a_first_bus[TABLES:] == bus_code[TABLES:]
              and a_last_bus == a_first_bus and a_boot_bus[:TABLES] == a_last_bus[:TABLES]
              and a_boot_status["state"] in (0, 1))
    hits_after = {k: sum(1 for h in after.get("regs", []) if int(h["pc"], 16) == v and done_at is not None
                         and h["icount"] > done_at) for k, v in entries.items()}
    mstat = next((r["midi_status"] for r in after["results"] if "midi_status" in r), {})
    sres = [r for r in silent["results"] if "hex" in r]
    sl = fields(sres[-1]["hex"])

    checks = {
        "both runs ran to their end": run.get("outcome") == "done" and silent.get("outcome") == "done",
        f"all {len(want)} frames are the model's, byte for byte (DSP view)": len(got) == len(want) and not bad,
        "the ColdFire's copy of the tables is whole (vox_data.bin, byte pairs swapped)": held == VT.swapped(data),
        "state DONE, header acknowledged": STATES[last["state"]] == "DONE" and last["header_acked"] == 1,
        f"{len(want)} chunks queued, sent and acknowledged once; none resent, refused or timed out":
            (last["queued"], last["sent"], last["acked"]) == (len(want),) * 3
            and (last["resent"], last["refused"], last["timeouts"]) == (0, 0, 0),
        "its sum is the tables' word sum": last["sum"] == VT.word_sum(data),
        "never answered: 8 timeouts, FAILED, no header acknowledged":
            STATES[sl["state"]] == "FAILED" and sl["timeouts"] == 8 and sl["header_acked"] == 0,
        "bus run: ran to its end, no fault (tables loaded, CREATE NEW project, CC, NRPN)":
            after.get("outcome") == "done" and not after.get("fault"),
        "bus run: state DONE before the project load": STATES[a_status["state"]] == "DONE" if a_status["state"] < 6 else False,
        "bus run: the bus's dispatcher code is dnfw's (from +0x60) after DONE and at the end, and its handler tables are "
        "the ones read at boot, the loader still WAITING or UNPACKING": bus_ok,
        "bus run: ev_param_slot, ev_param_cc and ev_param_nrpn each ran after DONE": all(hits_after.values()),
    }
    lines = [f"# VOX table loader in the ColdFire emulator, {datetime.datetime.now():%Y-%m-%d %H:%M}", "",
             f"Image `{a.syx.name}` (sha256 {hashlib.sha256(a.syx.read_bytes()).hexdigest()[:16]}); code "
             f"`{code.relative_to(PROJECT)}`; panel_drive `{PANEL.relative_to(PROJECT)}`.",
             f"vx_frame_src {symbols['vx_frame_src']:#x}, vx_load {status_at:#x}, queue {VT.CF_QUEUE:#x}, tables "
             f"{VT.CF_TABLES:#x}.", "",
             f"After the first wait: {', '.join(f'{k} {v}' for k, v in first.items() if k != 'magic')} "
             f"(state {STATES[first['state']] if first['state'] < 6 else first['state']}).",
             f"At the end: {', '.join(f'{k} {v}' for k, v in last.items() if k != 'magic')}.",
             f"Never answered: {', '.join(f'{k} {v}' for k, v in sl.items() if k != 'magic')}.",
             f"Bus run: outcome {after.get('outcome')}{', fault ' + json.dumps(after.get('fault')) if after.get('fault') else ''}; "
             f"bus {bus_at:#x}+{len(bus_code)} B; DONE at instruction {done_at}; bus entry runs after DONE "
             + ", ".join(f"{k} ({v:#x}) {hits_after[k]}" for k, v in entries.items())
             + f"; MIDI {json.dumps(mstat)}; screens proj_list/proj_ask/proj_done in `after/`.", ""]
    if bad:
        lines.append(f"Frames that differ: {bad[:10]} (of {len(bad)})")
    lines += [f"- {'ok  ' if v else 'FAIL'} {k}" for k, v in checks.items()]
    ok = all(checks.values())
    lines += ["", f"**{'PASS' if ok else 'FAIL'}** {sum(checks.values())}/{len(checks)}"]
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"report: {out / 'REPORT.md'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
