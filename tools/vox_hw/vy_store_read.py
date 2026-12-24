"""Read Voyce's +Drive store status from a stage-2 build over usbprobe, in plain words (Digivoice, session 37, 2026-12-20).

    python tools\\vox_hw\\vy_store_read.py read --expect look|1|2|3|4|again|final [--port "Digitone II"] [--save DIR\\NAME]
    python tools\\vox_hw\\vy_store_read.py selftest

Only for the builds Digivoice_voycelook_1.11_<stamp>.syx and Digivoice_voycepart<N>_1.11_<stamp>.syx (tools/vox_cf/vy_build.py). Each keeps a
104-byte status record, vy_store (csrc/vy_store.c), in ColdFire RAM; this reads it with the probe's PEEK (read-only: the probe can only read).
The record's address differs from build to build: this tries the addresses of the five builds in tools/vox_cf/voyce_store/build_*/build.json
and takes the one that holds 'VYST'.

--expect says what should be true, and the reader prints PASS or FAIL for each line:
  look   the read-only look: done, nothing written, the place blank (or ours, if parts are already there), nothing damaged
  N      the build of part N, installed after parts 1..N-1: done, parts 1..N good, the rest absent, nothing refused, no errors
  again  any part build booted a second time: done, nothing written this boot ("already there"), all its parts still good
  final  the read-only look after all four parts: as look, and all four parts good
Wait about 15 seconds after the instrument shows its main screen before reading: the store works 4 to 6 seconds after start-up.
Quit Elektron Transfer first (the probe needs the Digitone's USB MIDI port).

Our own code (AGPL-3.0-or-later); uses dnfw's tools/dn2probe.py and winmidi.py as a library (angellinares/dn2_firmware_explore,
AGPL-3.0-or-later), as tools/vox_hw/vox_meas_read.py does. See CREDITS.md."""
from __future__ import annotations
import argparse, json, pathlib, struct, sys
HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW_TOOLS = PROJECT / "external" / "dn2_firmware_explore" / "tools"
STORE_BUILDS = PROJECT / "tools" / "vox_cf" / "voyce_store"
sys.dont_write_bytecode = True
sys.path[:0] = [str(DNFW_TOOLS)]

FIELDS = ("magic state build_part build_version place copy generation p1 p2 p3 p4 v1 v2 v3 v4 action writes refused last_refused "
          "read_errors write_errors readback_bad first_foreign retries own_hash headers").split()
STATE = ["waiting", "reading the headers", "looking at the place", "checking its part", "clearing a mark", "writing", "reading back",
         "setting the mark", "checking every part", "done", "STOPPED (a +Drive error)"]
PLACE = ["not looked at yet", "blank (never used)", "Voyce's", "SOMETHING ELSE'S (nothing was written)"]
ACTION = ["nothing yet", "nothing to write: its part is already there", "wrote its part", "kept a newer part that was already there",
          "REFUSED: the place holds something that is not Voyce's", "REFUSED: the part inside this build did not check out", "read-only build: writes nothing"]
PART = ["absent", "good", "DAMAGED (refused)"]
MAGIC = 0x56595354


def addresses() -> dict[int, int]:
    """vy_store's address in each stage-2 build -> its part number"""
    out = {}
    for f in sorted(STORE_BUILDS.glob("build_*/build.json")):
        b = json.loads(f.read_text())
        out[b["symbols"]["vy_store"]] = b["part"]
    return out


def decode(raw: bytes) -> dict:
    return dict(zip(FIELDS, struct.unpack(f">{len(FIELDS)}I", raw[:4 * len(FIELDS)])))


def explain(d: dict) -> list[str]:
    name = lambda t, i: t[i] if i < len(t) else f"? ({i})"      # noqa: E731
    lines = [f"Build: {'the read-only look' if d['build_part'] == 0 else 'part ' + str(d['build_part'])}"
             + (f" (sounds version {d['build_version']})" if d["build_part"] else ""),
             f"State: {name(STATE, d['state'])}",
             f"The place on the +Drive: {name(PLACE, d['place'])}",
             f"What this start-up did: {name(ACTION, d['action'])}"]
    for i in range(1, 5):
        v = f", version {d[f'v{i}']}" if d[f"p{i}"] == 1 else ""
        lines.append(f"  Part {i}: {name(PART, d[f'p{i}'])}{v}")
    lines.append(f"Header copy in use: {'A' if d['copy'] == 0 else 'B' if d['copy'] == 1 else 'none'}, generation {d['generation']}")
    lines.append(f"Writes let through {d['writes']}, refused {d['refused']}, read errors {d['read_errors']}, write errors {d['write_errors']}, "
                 f"read-back mismatches {d['readback_bad']}")
    if d["place"] == 3:
        lines.append(f"First sector that is not Voyce's: {d['first_foreign']:#x}")
    return lines


def judge(d: dict, expect: str) -> list[tuple[str, bool]]:
    clean = d["refused"] == 0 and d["read_errors"] == 0 and d["write_errors"] == 0 and d["readback_bad"] == 0
    rows = [("the store has finished (state: done)", d["state"] == 9), ("no refusals, no read or write errors, no read-back mismatch", clean)]
    parts = [d[f"p{i}"] for i in range(1, 5)]
    if expect == "look":
        rows += [("this is the read-only look", d["build_part"] == 0), ("nothing was written", d["writes"] == 0),
                 ("the place is blank or Voyce's (not something else's)", d["place"] in (1, 2)), ("no part is damaged", 2 not in parts)]
    elif expect == "final":
        rows += [("this is the read-only look", d["build_part"] == 0), ("nothing was written", d["writes"] == 0),
                 ("the place is Voyce's", d["place"] == 2), ("all four parts are good", parts == [1, 1, 1, 1])]
    elif expect == "again":
        n = d["build_part"]
        rows += [("this is a part build", n in (1, 2, 3, 4)), ("nothing was written this time (its part is already there)", d["action"] == 1 and d["writes"] == 0),
                 (f"parts 1 to {n} are good", all(p == 1 for p in parts[:n]))]
    else:
        n = int(expect)
        rows += [(f"this is the build of part {n}", d["build_part"] == n),
                 ("it wrote its part, or found it already there", d["action"] in (1, 2)),
                 (f"parts 1 to {n} are good", all(p == 1 for p in parts[:n])),
                 (f"parts {n + 1} to 4 are absent" if n < 4 else "all four parts are good", all(p == 0 for p in parts[n:]))]
    return rows


def read_on_instrument(a) -> int:
    import dn2probe as dp                         # noqa: PLC0415
    import winmidi                                # noqa: PLC0415
    port = winmidi.Port(a.port, None, None)
    try:
        pr = dp.Probe(port)
        found = None
        for addr, part in addresses().items():
            raw = dp.decode_peek(pr.call(dp.req_peek, addr, 4 * len(FIELDS)))["data"]
            if len(raw) >= 4 * len(FIELDS) and struct.unpack(">I", raw[:4])[0] == MAGIC:
                found = (addr, raw)
                break
    finally:
        port.close()
    if not found:
        print("  No Voyce store record found: is a voycelook or voycepart build running, and has it been 15 seconds since start-up?")
        return 1
    return report(decode(found[1]), a.expect, a.save, found[0])


def report(d: dict, expect: str, save, addr: int) -> int:
    text = explain(d)
    rows = judge(d, expect) if expect else []
    text += [""] + [f"{'PASS' if ok else 'FAIL'}  {what}" for what, ok in rows]
    if rows:
        text.append("ALL PASS" if all(ok for _, ok in rows) else "SOMETHING FAILED: stop and send this to Claude")
    print("\n".join(text))
    if save:
        base = pathlib.Path(save)
        base.parent.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".txt").write_text("\n".join(text) + "\n", encoding="utf-8")
        base.with_suffix(".json").write_text(json.dumps({"address": addr, "record": d, "expect": expect,
                                                         "checks": [[w, ok] for w, ok in rows]}, indent=1) + "\n")
        print(f"saved {base.with_suffix('.txt')} and .json")
    return 0 if all(ok for _, ok in rows) else 1


def selftest() -> int:
    """the decoder and the judge on records the emulator produced (tools/vox_cf/vy_store_emu.py's report.json)"""
    reps = sorted(STORE_BUILDS.glob("emu_*/report.json"))
    if not reps:
        print("no emulator report yet: run tools\\vox_cf\\vy_store_emu.py first")
        return 1
    runs = json.loads(reps[-1].read_text())["runs"]
    cases = [("look on the card", "look"), ("part 1 on the card", "1"), ("part 2 on P1", "2"), ("part 3 on P2", "3"), ("part 4 on P3", "4"),
             ("part 4 again on the full card", "again"), ("look on the full card", "final")]
    ok = True
    for key, expect in cases:
        d = {k: runs[key]["store"][k] for k in FIELDS}
        good = all(x for _, x in judge(d, expect))
        bad = runs.get("look with one byte of part 2 damaged", {}).get("store")
        print(f"  {'ok  ' if good else 'FAIL'} {key} judged as --expect {expect}")
        ok &= good
    d = {k: runs["look with one byte of part 2 damaged"]["store"][k] for k in FIELDS}
    caught = not all(x for _, x in judge(d, "look"))
    print(f"  {'ok  ' if caught else 'FAIL'} a damaged part 2 fails --expect look")
    print("\n".join("    " + x for x in explain(d)))
    ok &= caught
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=["read", "selftest"])
    ap.add_argument("--expect", choices=["look", "1", "2", "3", "4", "again", "final"])
    ap.add_argument("--port", default="Digitone II")
    ap.add_argument("--save")
    a = ap.parse_args()
    if a.what == "selftest":
        return selftest()
    return read_on_instrument(a)


if __name__ == "__main__":
    raise SystemExit(main())
