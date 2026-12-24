"""Have Voyce's sounds arrived? Reads the first singing Voyce build's own report over usbprobe, in plain words (Digivoice, 2026-12-22).

    python tools\\vox_hw\\vy_sound_read.py read [--port "Digitone II"] [--save DIR\\NAME]
    python tools\\vox_hw\\vy_sound_read.py selftest

Only for Digivoice_voyce_1.11_<stamp>.syx (engine/voyce/make_fw.py). The build keeps two records in the main processor's memory: vy_sound (engine/voyce/cf/vy_sound.c: how far the sounds have
come) and vy_store (tools/vox_cf/csrc/vy_store.c, read-only here: what is on the +Drive). This reads both with the probe's PEEK, which can only read. Their addresses are taken from the
engine/voyce/fw folders of the builds that exist; the one that answers with the right first word is used.
Wait 30 seconds after the main screen before reading. Quit Elektron Transfer first (the probe needs the Digitone's USB MIDI port).
Our own code (AGPL-3.0-or-later); uses dnfw's tools/dn2probe.py and winmidi.py as a library (angellinares/dn2_firmware_explore, AGPL-3.0-or-later). See CREDITS.md."""
from __future__ import annotations
import argparse, ast, json, pathlib, re, struct, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "external/dn2_firmware_explore/tools")]
import vy_store_read as SR                            # noqa: E402
VOYCE = HERE.parents[1] / "engine/voyce"
FIELDS = "magic state queued sent resent acked refused timeouts held unpacked words want sum parts_good parts_bad read_errors header_acked store_state begun ended".split()
STATE = ["waiting for the start-up to finish", "unpacking the tables", "sending the tables", "sending the sounds", "telling the sound chip that all is there", "done: the sounds are on the sound chip",
         "STOPPED: the sound chip did not answer", "STOPPED: the tables inside this build did not check out"]
MAGIC = 0x56595344


def records() -> list[tuple[int, int, str]]:
    out = []
    for f in sorted(VOYCE.glob("fw/*/build_*.json"), reverse=True):
        s = json.loads((f.parent / "vox_code.json").read_text(encoding="utf-8"))["load"]["symbols"]
        if (s["vy_sound"], s["vy_store"]) not in [(a, b) for a, b, _ in out]:
            out.append((s["vy_sound"], s["vy_store"], pathlib.Path(json.loads(f.read_text(encoding="utf-8"))["syx"]).name))
    return out


def report(d: dict, store: dict | None) -> tuple[list[str], bool]:
    bit = lambda k, i: d[k] >> i & 1                  # noqa: E731
    text = [f"State: {STATE[d['state']] if d['state'] < len(STATE) else d['state']}", f"Sent: {d['words'] * 100 // max(1, d['want'])} % of the sounds ({d['sent']} pieces, {d['resent']} sent again, {d['timeouts']} without an answer)"]
    for i in range(4):
        why = "" if bit("parts_good", i) or not store else f" (on the +Drive: {SR.PART[store[f'p{i + 1}']] if store[f'p{i + 1}'] < 3 else '?'})"
        text.append(f"  Part {i + 1}: {'here' if bit('parts_good', i) else 'MISSING, its sounds are silent' if bit('parts_bad', i) else 'not reached yet'}{why}")
    rows = [("the sounds are on the sound chip", d["state"] == 5 and d["header_acked"] == 1), ("all four parts are here", d["parts_good"] == 15 and d["parts_bad"] == 0),
            ("no read errors, nothing refused, no answer missing", d["read_errors"] == d["refused"] == d["timeouts"] == 0)]
    if store:
        rows.append(("this build wrote nothing to the +Drive", store["writes"] == 0 and store["build_part"] == 0))
    ok = all(x for _, x in rows)
    return text + [""] + [f"{'PASS' if x else 'FAIL'}  {w}" for w, x in rows] + ["ALL PASS" if ok else "SOMETHING FAILED: send this to Claude"], ok


def read(a) -> int:
    import dn2probe as dp                             # noqa: PLC0415
    import winmidi                                    # noqa: PLC0415
    port, got = winmidi.Port(a.port, None, None), None
    try:
        pr = dp.Probe(port)
        peek = lambda at, n: dp.decode_peek(pr.call(dp.req_peek, at, n))["data"]      # noqa: E731
        for at, st, name in records():
            raw = peek(at, 80)
            if len(raw) >= 80 and struct.unpack(">I", raw[:4])[0] == MAGIC:
                got = (name, dict(zip(FIELDS, struct.unpack(">20I", raw[:80]))), SR.decode(peek(st, 4 * len(SR.FIELDS))))
                break
    finally:
        port.close()
    if not got:
        print("  No Voyce report found: is the Voyce build running, and has it been 30 seconds since start-up?")
        return 1
    name, d, store = got
    text, ok = report(d, store if store["magic"] == SR.MAGIC else None)
    print("\n".join(text))
    if a.save:
        base = pathlib.Path(a.save)
        base.parent.mkdir(parents=True, exist_ok=True)
        base.with_suffix(".txt").write_text("\n".join(text) + "\n", encoding="utf-8")
        base.with_suffix(".json").write_text(json.dumps(dict(layout_of=name, sound=d, store=store), indent=1) + "\n", encoding="utf-8")
        print(f"saved {base.with_suffix('.txt')} and .json")
    return 0 if ok else 1


def selftest() -> int:
    """on the records the emulator gave (engine/voyce/vy_cf_emu.py): the good one passes; one damaged and one missing part, an empty +Drive and a silent chip fail"""
    seen = {}
    for f in sorted((VOYCE / "checks").glob("*_cf*/REPORT.md")):
        for m in re.finditer(r"^## (good|damaged|blank|silent) .*?```\n(.*?)\n```", f.read_text(encoding="utf-8"), re.S | re.M):
            seen[m.group(1)] = ast.literal_eval(re.search(r"\{.*\}\s*$", m.group(2)).group(0).splitlines()[-1].removeprefix("at the end: "))
    ok = set(seen) == {"good", "damaged", "blank", "silent"}
    for k, d in seen.items():
        text, passed = report(d, None)
        ok &= passed == (k == "good")
        print(f"--- {k}: judged {'PASS' if passed else 'FAIL'}\n" + "\n".join("    " + x for x in text))
    print("selftest", "PASS" if ok else "FAIL", f"; builds known: {[n for _, _, n in records()]}")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=["read", "selftest"])
    ap.add_argument("--port", default="Digitone II")
    ap.add_argument("--save")
    a = ap.parse_args()
    raise SystemExit(selftest() if a.what == "selftest" else read(a))
