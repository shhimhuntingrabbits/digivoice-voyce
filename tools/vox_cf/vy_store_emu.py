"""Voyce's +Drive store in digikit's emulator: the whole storage image before and after, power cuts, damage (Digivoice stage 2, session 37, 2026-12-20).

    python -B tools\\vox_cf\\vy_store_emu.py            # a NEW tools/vox_cf/voyce_store/emu_<stamp>/ (REPORT.md, report.json); exit 0 = PASS

Runs the five stage-2 builds (the newest tools/vox_cf/voyce_store/build_*_pN/ for N = 0..4: the read-only look and parts 1 to 4) and the load test build
on the unit now (firmware/builds/Digivoice_singtest_1.11_261220-093611.syx, the control) in tools/vy_emu's vy_card_drive (digikit's panel_drive with
card dumps, power cuts and direct calls; ElekLabs/digikit, AGPL-3.0-or-later), each booted from reset, up to five at once.

The card ("the owner's +Drive") starts as what the control build writes onto a blank card, booted twice: stock's own format and factory content
(header, presets, kits, project 1). Stock writes about 200 commands at every boot (about 25,000 sectors from 0x50000 on the second boot of a fresh
card); from the second boot on they rewrite the same bytes. So "nothing written" below means: nothing written in Voyce's place and every sector
outside it byte for byte as before (stock's rewrites of the same bytes are allowed); phase 1 checks that this baseline holds for the control.
Power cuts count calls of the build's own writer vy_drive_write (stock calls the block write routine itself at every boot) and end the boot there
(vy_card_drive's --cut: the store writes before the main UI is up, so a step after the boot would come too late). A card here is every sector written so far; each run boots on the card so far and its writes (the card model's overlay) are added.
"Outside unchanged" compares every sector outside Voyce's place (sectors 0x700000..0x702000) with the card before the run, byte for byte. "The
place as expected" compares the place, byte for byte, with a model of what the store must hold (this file's header(), the part files, zeros).
digikit's card model does not model erasing, nor a sector torn half way: a power cut keeps every sector written before it.

Our own code, AGPL-3.0-or-later. Uses dnfw's xxh32 (src/dnfw/waverider/store.py, angellinares/dn2_firmware_explore, AGPL-3.0-or-later), which equals
the firmware's own XXH32 at 0x4014be0e on dnfw's vectors. See CREDITS.md."""
from __future__ import annotations
import concurrent.futures as CF, datetime, json, pathlib, struct, subprocess, sys, tempfile, time, zlib
HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(PROJECT / "external" / "dn2_firmware_explore" / "src"))
from dnfw.waverider.store import xxh32    # noqa: E402

DRIVE = PROJECT / "tools" / "vy_emu" / "target" / "release" / "vy_card_drive.exe"
CONTROL = PROJECT / "firmware" / "builds" / "Digivoice_singtest_1.11_261220-093611.syx"
BANK = PROJECT / "data" / "voice_packs" / "voice_chip_bank_261220-120445"
OUT = HERE / "voyce_store"
REGION, REGION_SECTORS, HDR_B, PART0, PART_SECTORS = 0x700000, 0x2000, 0x400, 0x800, 0x400
UI_LOOP = "0x4002E464"
WRITE = 0x4012C780                                 # stock's block write (stock calls it ~200 times a boot: cuts count vy_drive_write instead)
WAIT = "700M"                                     # past the main screen: the store is done at about 400M
FIELDS = ("magic state build_part build_version place copy generation p1 p2 p3 p4 v1 v2 v3 v4 action writes refused last_refused "
          "read_errors write_errors readback_bad first_foreign retries own_hash headers").split()
STATE = "WAIT HEADERS SCAN CHECK_MINE UNMARK WRITE READBACK MARK VERIFY DONE FAILED".split()
PLACE = "unknown blank ours foreign".split()
ACTION = "none already written newer-kept refused-place bad-part read-only".split()
PART_STATE = "absent good damaged".split()


def part_start(n: int) -> int:
    return REGION + PART0 + (n - 1) * PART_SECTORS


def part_file(n: int) -> bytes:
    return (BANK / f"part{n}.vsb").read_bytes()


def header(gen: int, good: dict[int, bytes]) -> bytes:
    """the header the store writes: generation GEN, the parts in GOOD (n -> file) marked good (csrc/vy_store.c)"""
    h = bytearray(512)
    struct.pack_into(">IHHIII", h, 0, 0x56595354, 1, 128, gen, 4, REGION_SECTORS)
    for n, f in good.items():
        struct.pack_into(">6I", h, 24 + 24 * (n - 1), 1, n, PART0 + (n - 1) * PART_SECTORS, len(f), xxh32(f), struct.unpack_from(">I", f, 16)[0])
    struct.pack_into(">I", h, 124, xxh32(bytes(h[:124])))
    return bytes(h)


class Card(dict):
    """sector -> 512 bytes; every other sector reads as zeros"""

    def copy(self) -> "Card":
        return Card(self)

    def put(self, sector: int, data: bytes) -> "Card":
        for i in range(0, len(data), 512):
            self[sector + i // 512] = (data[i:i + 512] + bytes(512))[:512]
        return self

    def get_bytes(self, sector: int, n: int) -> bytes:
        return b"".join(self.get(sector + i, bytes(512)) for i in range((n + 511) // 512))[:n]

    def region(self) -> dict:
        return {s: d for s, d in self.items() if REGION <= s < REGION + REGION_SECTORS and d != bytes(512)}

    def outside(self) -> dict:
        return {s: d for s, d in self.items() if not REGION <= s < REGION + REGION_SECTORS and d != bytes(512)}

    def extents(self, work: pathlib.Path) -> list[str]:
        args, run = [], []
        keys = sorted(self)
        for s in keys + [None]:
            if run and (s is None or s != run[-1] + 1):
                f = work / f"x{run[0]:x}.bin"
                f.write_bytes(b"".join(self[k] for k in run))
                args += ["--card-extent", f"{run[0]:#x}:{f}"]
                run = []
            if s is not None:
                run.append(s)
        if not args:                              # no card at all is not the same as a blank one
            f = work / "zero.bin"
            f.write_bytes(bytes(512))
            args = ["--card-extent", f"{REGION:#x}:{f}"]
        return args


def place_model(gens: dict[int, dict], parts: dict[int, bytes], extra: dict | None = None) -> Card:
    """the place: header copy 0 (A) / 1 (B) -> (gen, good parts), the part files at their places"""
    c = Card()
    for copy, (gen, good) in gens.items():
        c.put(REGION + copy * HDR_B, header(gen, good))
    for n, f in parts.items():
        c.put(part_start(n), f + bytes(-len(f) % 512))
    for s, d in (extra or {}).items():
        c[s] = d
    return c


def decode(hexdata: str) -> dict:
    w = struct.unpack(f">{len(FIELDS)}I", bytes.fromhex(hexdata)[:4 * len(FIELDS)])
    d = dict(zip(FIELDS, w))
    d["state_name"] = STATE[d["state"]] if d["state"] < len(STATE) else d["state"]
    d["place_name"] = PLACE[d["place"]] if d["place"] < len(PLACE) else d["place"]
    d["action_name"] = ACTION[d["action"]] if d["action"] < len(ACTION) else d["action"]
    d["parts"] = [PART_STATE[d[f"p{i}"]] if d[f"p{i}"] < 3 else d[f"p{i}"] for i in range(1, 5)]
    return d


class Builds:
    def __init__(self):
        self.syx, self.sym = {}, {}
        for n in range(5):
            b = json.loads(sorted(OUT.glob(f"build_*_p{n}/build.json"))[-1].read_text())
            self.syx[n] = PROJECT / b["syx"]
            self.sym[n] = b["symbols"]
            self.sym[n]["vy_drive_write"] = b["tables"]["all_symbols"].get("vy_drive_write", [0])[0]


def run(syx: pathlib.Path, card: Card, steps_before: list[str] = (), steps_after: list[str] = (), count: list[int] = (),
        peek_at: int = 0, wait: str = WAIT, after: str = "1", cut: tuple | None = None) -> tuple[dict, Card, list]:
    """boot SYX on CARD, run the steps, peek the store, dump -> (result, card after, sectors written)"""
    with tempfile.TemporaryDirectory(prefix="vyemu_") as tmp:
        work = pathlib.Path(tmp)
        dump = work / "dump.bin"
        steps = [*steps_before, f"wait:{wait}" if wait else None, *steps_after]
        steps = [s for s in steps if s]
        if peek_at:
            steps.append(f"peek:{peek_at:#x}:104")
        steps.append(f"carddump:{dump}")
        (work / "steps.txt").write_text("\n".join(steps) + "\n")
        cmd = [str(DRIVE), str(syx), *card.extents(work), "--out", tmp, "--call-at", UI_LOOP, "--after", after, "--steps", "@" + str(work / "steps.txt")]
        for pc in count:
            cmd += ["--count", f"{pc:#x}"]
        if cut:                                       # (PC, N, EXTRA): the boot ends at the N-th call of PC + EXTRA instructions
            cmd += ["--count", f"{cut[0]:#x}", "--cut", f"{cut[0]:#x}:{cut[1]}:{cut[2]}"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        lines = r.stdout.strip().splitlines()
        if not lines:
            raise RuntimeError(f"vy_card_drive said nothing: {r.stderr[-1500:]}")
        res = json.loads(lines[-1])
        raw = dump.read_bytes() if dump.exists() else b""
    new, written = card.copy(), []
    for i in range(0, len(raw), 580):
        s = struct.unpack_from(">I", raw, i)[0]
        data, mask = raw[i + 4:i + 516], raw[i + 516:i + 580]
        old = bytearray(new.get(s, bytes(512)))
        for k in range(512):
            if mask[k >> 3] >> (k & 7) & 1:
                old[k] = data[k]
        new[s] = bytes(old)
        written.append(s)
    return res, new, written


class Report:
    def __init__(self):
        self.rows, self.runs = [], {}

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.rows.append((name, bool(ok), detail))
        print(f"  {'ok  ' if ok else 'FAIL'} {name}{': ' + detail if detail and not ok else ''}", flush=True)
        return ok


def store_of(res: dict, sym: dict) -> dict:
    hx = [r for r in res.get("results", []) if r.get("peek") == f"{sym['vy_store']:#010x}"]
    return decode(hx[-1]["hex"]) if hx else {}


def in_region(written: list) -> list:
    return sorted(s for s in written if REGION <= s < REGION + REGION_SECTORS)


def same_outside(before: Card, after: Card) -> tuple[bool, str]:
    a, b = before.outside(), after.outside()
    diff = sorted(set(a) ^ set(b) | {s for s in a.keys() & b.keys() if a[s] != b[s]})
    return not diff, f"{len(diff)} sectors differ outside the place, first {[hex(s) for s in diff[:4]]}"


def same_place(card: Card, model: Card) -> tuple[bool, str]:
    a, b = card.region(), model.region()
    diff = sorted(set(a) ^ set(b) | {s for s in a.keys() & b.keys() if a[s] != b[s]})
    return not diff, f"{len(diff)} sectors of the place differ from the model, first {[hex(s) for s in diff[:4]]}"


def quiet(before: "Card", after: "Card", written: list) -> tuple[bool, str]:
    """nothing written in Voyce's place, and every sector outside it as before (stock's own rewrites of the same bytes allowed)"""
    ok, d = same_outside(before, after)
    return not in_region(written) and ok, f"{len(in_region(written))} sectors written in the place; {d}"


def main() -> int:
    t0 = time.time()
    B = Builds()
    rep = Report()
    out = OUT / f"emu_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    P = {n: part_file(n) for n in range(1, 5)}
    for n, f in P.items():
        if struct.unpack_from(">I", f, 12)[0] != zlib.crc32(f[28:]):
            raise SystemExit(f"part{n}.vsb's CRC is wrong")
    pool = CF.ThreadPoolExecutor(max_workers=5)

    def go(key, syx_n, card, **kw):
        syx = CONTROL if syx_n == "control" else B.syx[syx_n]
        sym = B.sym[0 if syx_n == "control" else syx_n]
        fut = pool.submit(run, syx, card, peek_at=0 if syx_n == "control" else sym["vy_store"], **kw)
        return key, fut, sym, card

    def collect(jobs):
        got = {}
        for key, fut, sym, card in jobs:
            res, new, written = fut.result()
            st = store_of(res, sym)
            rep.runs[key] = {"outcome": res.get("outcome"), "fault": res.get("fault"), "store": st, "written_in_place": len(in_region(written)),
                             "power_cut": (res.get("boot") or {}).get("power_cut"),
                             "written_outside": len(written) - len(in_region(written)), "wall": res.get("wall_seconds"),
                             "results": [r for r in res.get("results", []) if "carddump" in r or "until" in r or "call" in r]}
            rep.check(f"{key}: the run ended normally (booted from reset, no fault)", res.get("outcome") == "done", str(res.get("fault")))
            got[key] = (st, new, written, card)
        return got

    # 0. the owner's +Drive: stock's format and factory content, as the control build writes it onto a blank card
    print("0. the card", flush=True)
    g = collect([go("control on a blank card", "control", Card())])
    _, A0, w, _ = g["control on a blank card"]
    rep.check("control on a blank card: stock formats it and installs its factory content, nothing in Voyce's place",
              len(A0.outside()) > 1000 and not in_region(w) and A0.get(0, b"")[:4] == bytes.fromhex("beefbace"),
              f"{len(A0.outside())} sectors, header {A0.get(0, b'')[:4].hex()}")
    g = collect([go("control booted a second time", "control", A0)])
    _, A, w, _ = g["control booted a second time"]
    rep.check("control booted a second time: stock finishes its own set-up (sectors from 0x50000), nothing in Voyce's place",
              not in_region(w), f"{same_outside(A0, A)[1]}")

    # 1. on the owner's card: the control again, the read-only look, part 1, a foreign place, an erased (0xFF) place
    print("1. first look, first part", flush=True)
    FOREIGN = A.copy()
    FOREIGN[REGION + 0x1F00] = b"\x5a" * 512
    FF = A.copy().put(REGION, b"\xff" * (REGION_SECTORS * 512))
    g = collect([go("control on the card", "control", A), go("look on the card", 0, A), go("part 1 on the card", 1, A),
                 go("part 1 on a card whose place holds something else", 1, FOREIGN), go("part 1 on a card whose place reads 0xFF", 1, FF)])
    st, new, w, _ = g["control on the card"]
    rep.check("control on the card: stock's boot leaves every sector as it was (a clean baseline; it rewrites the same bytes)", *quiet(A, new, w))
    st, new, w, _ = g["look on the card"]
    rep.check("look: done, place blank, read-only, every part absent", st.get("state_name") == "DONE" and st.get("place_name") == "blank"
              and st.get("action_name") == "read-only" and st.get("parts") == ["absent"] * 4, json.dumps(st))
    ok, d = quiet(A, new, w)
    rep.check("look: writes nothing (nothing in the place, the whole image outside as before, no write let through)", ok and st.get("writes") == 0, d)
    st, P1, w, _ = g["part 1 on the card"]
    rep.check("part 1: done, written, part 1 good (version 1), the rest absent, generation 1 in copy A",
              st.get("action_name") == "written" and st.get("parts") == ["good", "absent", "absent", "absent"] and st.get("v1") == 1
              and st.get("generation") == 1 and st.get("copy") == 0 and st.get("state_name") == "DONE", json.dumps(st))
    rep.check("part 1: 4 writes let through (3 slices of 64 KB at most, then the mark), none refused, read back equal",
              st.get("writes") == 4 and st.get("refused") == 0 and st.get("readback_bad") == 0, json.dumps(st))
    rep.check("part 1: every sector outside Voyce's place unchanged (the whole storage image before and after)", *same_outside(A, P1))
    rep.check("part 1: the place holds exactly header A (generation 1, part 1) and part 1, padded with zeros", *same_place(P1, place_model({0: (1, {1: P[1]})}, {1: P[1]})))
    st, new, w, card = g["part 1 on a card whose place holds something else"]
    rep.check("place holds something else: refused, nothing written, the foreign sector found", st.get("place_name") == "foreign"
              and st.get("action_name") == "refused-place" and quiet(card, new, w)[0] and new.region() == card.region() and st.get("writes") == 0
              and st.get("first_foreign") == REGION + 0x1F00, json.dumps(st) + "; " + quiet(card, new, w)[1])
    st, new, w, card = g["part 1 on a card whose place reads 0xFF"]
    rep.check("place reads 0xFF (erased flash): taken as blank, part 1 written and good", st.get("place_name") == "blank"
              and st.get("action_name") == "written" and st.get("parts")[0] == "good", json.dumps(st))

    # 2. parts 2, 3, 4 in turn; beside them, power cuts while part 2 is written onto P1, a newer part 1, a bad entry
    print("2. parts 2 to 4, power cuts", flush=True)
    NEWER = P1.copy()
    f2 = bytearray(P[1])
    struct.pack_into(">I", f2, 16, 2)                               # sounds version 2 (the CRC covers bytes 28.. only)
    NEWER.put(part_start(1), bytes(f2) + bytes(-len(f2) % 512)).put(REGION, header(1, {1: bytes(f2)}))
    BADENTRY = P1.copy()
    h = bytearray(header(1, {1: P[1]}))
    struct.pack_into(">I", h, 24 + 8, PART0 + PART_SECTORS)        # part 1's entry names part 2's place
    struct.pack_into(">I", h, 124, xxh32(bytes(h[:124])))
    BADENTRY[REGION] = bytes(h)
    vdw = {n: B.sym[n]["vy_drive_write"] for n in range(1, 5)}       # the build's own writer: call k starts after calls 1..k-1 are done

    def cut(n, k, extra=0):
        return {"cut": (vdw[n], k, extra), "wait": ""}
    g = collect([go("part 2 on P1", 2, P1),
                 go("cut A: part 2 on P1, power cut as its second data slice starts", 2, P1, **cut(2, 2)),
                 go("cut A2: part 2 on P1, power cut part way into its second data slice", 2, P1, **cut(2, 2, 20000)),
                 go("cut B: part 2 on P1, power cut just before the mark", 2, P1, **cut(2, 4)),
                 go("part 1 version 1 on a card holding version 2", 1, NEWER)])
    g.update(collect([go("look on a card whose header names a wrong place", 0, BADENTRY)]))
    st, P2, w, _ = g["part 2 on P1"]
    rep.check("part 2: written; parts 1 and 2 good; generation 2 in copy B", st.get("action_name") == "written"
              and st.get("parts") == ["good", "good", "absent", "absent"] and st.get("generation") == 2 and st.get("copy") == 1, json.dumps(st))
    rep.check("part 2: outside unchanged", *same_outside(P1, P2))
    rep.check("part 2: the place as expected (A gen 1: part 1; B gen 2: parts 1, 2)",
              *same_place(P2, place_model({0: (1, {1: P[1]}), 1: (2, {1: P[1], 2: P[2]})}, {1: P[1], 2: P[2]})))
    st, CUTA, w, _ = g["cut A: part 2 on P1, power cut as its second data slice starts"]
    rep.check("cut A: the cut fell inside part 2's data (its first 64 KB slice written, nothing else in the place)",
              in_region(w) == list(range(part_start(2), part_start(2) + 128)), f"{len(in_region(w))} sectors {hex(min(in_region(w) or [0]))}..")
    st, CUTA2, w, _ = g["cut A2: part 2 on P1, power cut part way into its second data slice"]
    rep.check("cut A2: the cut fell inside part 2's data (at least its first slice written, not all of it, no header)",
              128 <= len(in_region(w)) < (len(P[2]) + 511) // 512 and all(part_start(2) <= s < part_start(2) + PART_SECTORS for s in in_region(w)),
              f"{len(in_region(w))} sectors")
    st, CUTB, w, _ = g["cut B: part 2 on P1, power cut just before the mark"]
    rep.check("cut B: all of part 2's data written and read back, the mark not written",
              len(in_region(w)) == (len(P[2]) + 511) // 512 and all(part_start(2) <= s < part_start(2) + PART_SECTORS for s in in_region(w)), f"{len(in_region(w))} sectors")
    st, new, w, _ = g["part 1 version 1 on a card holding version 2"]
    rep.check("a newer part 1 is kept: nothing written", st.get("action_name") == "newer-kept" and quiet(NEWER, new, w)[0] and st.get("v1") == 2,
              json.dumps(st) + "; " + quiet(NEWER, new, w)[1])
    st, new, w, _ = g["look on a card whose header names a wrong place"]
    rep.check("a header naming a wrong place is refused: no valid copy, every part absent", st.get("headers") == 4
              and st.get("parts") == ["absent"] * 4 and quiet(BADENTRY, new, w)[0], json.dumps(st) + "; " + quiet(BADENTRY, new, w)[1])

    print("3. after the cuts; parts 3 and 4", flush=True)
    g = collect([go("look after cut A", 0, CUTA), go("part 2 again after cut A", 2, CUTA), go("look after cut A2", 0, CUTA2),
                 go("look after cut B", 0, CUTB), go("part 2 again after cut B", 2, CUTB)])
    g.update(collect([go("part 2 again after cut A2", 2, CUTA2), go("part 3 on P2", 3, P2)]))
    for k in ("A", "A2", "B"):
        st, new, w, _ = g[f"look after cut {k}"]
        rep.check(f"after cut {k}: part 2 reads absent (never half good), part 1 good", st.get("parts") == ["good", "absent", "absent", "absent"], json.dumps(st))
        st, new, w, _ = g[f"part 2 again after cut {k}"]
        rep.check(f"after cut {k}: the next boot writes part 2 again and the place equals the uninterrupted run's", st.get("action_name") == "written"
                  and st.get("parts")[:2] == ["good", "good"] and same_place(new, P2)[0] and same_outside(P1, new)[0], json.dumps(st))
    st, P3, w, _ = g["part 3 on P2"]
    rep.check("part 3: written; parts 1 to 3 good; generation 3 in copy A", st.get("action_name") == "written"
              and st.get("parts") == ["good", "good", "good", "absent"] and st.get("generation") == 3 and st.get("copy") == 0, json.dumps(st))
    rep.check("part 3: outside unchanged", *same_outside(P2, P3))
    g = collect([go("part 4 on P3", 4, P3)])
    st, P4, w, _ = g["part 4 on P3"]
    rep.check("part 4: written; all four parts good (version 1); generation 4 in copy B", st.get("action_name") == "written"
              and st.get("parts") == ["good"] * 4 and [st.get(f"v{i}") for i in range(1, 5)] == [1] * 4 and st.get("generation") == 4
              and st.get("copy") == 1, json.dumps(st))
    rep.check("all four: every sector outside Voyce's place equals the owner's card before part 1", *same_outside(A, P4))
    model4 = place_model({0: (3, {1: P[1], 2: P[2], 3: P[3]}), 1: (4, P)}, P)
    rep.check("all four: the place as expected (A gen 3: parts 1-3; B gen 4: all four; the four files)", *same_place(P4, model4))

    # 4. on the full card: nothing to do, the guard, damage, a cut while a damaged part is written again
    print("4. full card: again, guard, damage", flush=True)
    sym4 = B.sym[4]
    buf = 0x46D40000
    bad_calls = [(0x58000, 512), (0x0, 512), (REGION - 1, 512), (REGION + 1, 512), (REGION, 1024), (REGION + HDR_B, 1024),
                 (part_start(1) + PART_SECTORS - 1, 1024), (REGION + 0x1800, 512), (0xFFFFFFFF, 512), (part_start(4), 0), (part_start(4), 513),
                 (part_start(4), PART_SECTORS * 512 + 512), (REGION + REGION_SECTORS, 512)]
    good_call = (part_start(4) + PART_SECTORS - 1, 512)             # inside part 4's extent, past its data: the control that must go through
    calls = [f"call:{sym4['vy_drive_write']:#x}:{s:#x}+{n:#x}+{buf:#x}" for s, n in bad_calls] + \
            [f"peek:{sym4['vy_store']:#x}:104", f"call:{sym4['vy_drive_write']:#x}:{good_call[0]:#x}+{good_call[1]:#x}+{buf:#x}"]
    D1 = P4.copy()
    s = part_start(2) + 100
    D1[s] = bytes([D1[s][0] ^ 1]) + D1[s][1:]
    D3 = P4.copy()
    for c in (0, HDR_B):
        h = bytearray(D3[REGION + c])
        h[60] ^= 0xFF                                                # inside the hashed bytes, magic intact
        D3[REGION + c] = bytes(h)
    D4 = P4.copy()
    for c in (0, HDR_B):
        h = bytearray(D4[REGION + c])
        h[0] ^= 0xFF                                                 # the magic itself
        D4[REGION + c] = bytes(h)
    D3P = P3.copy()                                                  # part 3 damaged on the three-part card: rewritten through the unmark path
    s = part_start(3) + 7
    D3P[s] = bytes([D3P[s][0] ^ 0x80]) + D3P[s][1:]
    g = collect([go("part 4 again on the full card", 4, P4), go("look on the full card", 0, P4), go("part 1 again on the full card", 1, P4),
                 go("guard: 13 bad writes and one good one, called directly", 4, P4, steps_after=calls),
                 go("look with one byte of part 2 damaged", 0, D1)])
    st, new, w, _ = g["part 4 again on the full card"]
    rep.check("part 4 again: already there, nothing written", st.get("action_name") == "already" and quiet(P4, new, w)[0] and st.get("writes") == 0,
              json.dumps(st) + "; " + quiet(P4, new, w)[1])
    st, new, w, _ = g["part 1 again on the full card"]
    rep.check("part 1 again: already there, nothing written", st.get("action_name") == "already" and quiet(P4, new, w)[0] and st.get("writes") == 0,
              json.dumps(st) + "; " + quiet(P4, new, w)[1])
    st, new, w, _ = g["look on the full card"]
    rep.check("look on the full card: all four good, version 1", st.get("parts") == ["good"] * 4 and [st.get(f"v{i}") for i in range(1, 5)] == [1] * 4, json.dumps(st))
    key = "guard: 13 bad writes and one good one, called directly"
    res_store = rep.runs[key]
    st, new, w, _ = g[key]
    mid = [r for r in res_store["results"]]
    rep.check("guard: all 13 bad writes refused, the good one let through, and only that one sector written",
              st.get("refused") == 13 and st.get("writes") == 1 and in_region(w) == [good_call[0]]
              and st.get("last_refused") == bad_calls[-1][0], json.dumps(st) + f" written in the place {[hex(x) for x in in_region(w)]}")
    rep.check("guard: project slot 1 (sector 0x58000) and the rest outside the place unchanged", *same_outside(P4, new))
    st, new, w, _ = g["look with one byte of part 2 damaged"]
    rep.check("damaged data: part 2 refused (damaged), the other three good, nothing written", st.get("parts") == ["good", "damaged", "good", "good"]
              and quiet(D1, new, w)[0], json.dumps(st) + "; " + quiet(D1, new, w)[1])

    g = collect([go("part 2 on the card with part 2 damaged", 2, D1), go("look with both header copies damaged, mark intact", 0, D3),
                 go("part 1 with both header copies damaged, mark intact", 1, D3), go("part 1 with both header marks damaged", 1, D4),
                 go("cut C: part 3 rewritten (damaged), power cut in its data", 3, D3P, **cut(3, 3))])
    st, new, w, _ = g["part 2 on the card with part 2 damaged"]
    rep.check("damaged part 2 is written again: all four good, the place as on the clean card but for the generations",
              st.get("action_name") == "written" and st.get("parts") == ["good"] * 4 and same_outside(P4, new)[0]
              and all(new.get(x) == P4.get(x) for x in range(part_start(1), part_start(4) + PART_SECTORS) if x in P4 or x in new), json.dumps(st))
    st, new, w, _ = g["look with both header copies damaged, mark intact"]
    rep.check("damaged header (both copies): refused, every part absent, still ours", st.get("place_name") == "ours"
              and st.get("parts") == ["absent"] * 4 and st.get("headers") == 12 and quiet(D3, new, w)[0], json.dumps(st) + "; " + quiet(D3, new, w)[1])
    st, new, w, _ = g["part 1 with both header copies damaged, mark intact"]
    rep.check("damaged header: part 1's build starts the store again (generation 1, copy A) and rewrites part 1",
              st.get("action_name") == "written" and st.get("parts") == ["good", "absent", "absent", "absent"] and st.get("generation") == 1
              and st.get("copy") == 0 and same_outside(D3, new)[0], json.dumps(st))
    st, new, w, _ = g["part 1 with both header marks damaged"]
    rep.check("header mark gone (both copies) with data present: not ours, refused, nothing written", st.get("place_name") == "foreign"
              and st.get("action_name") == "refused-place" and quiet(D4, new, w)[0], json.dumps(st) + "; " + quiet(D4, new, w)[1])
    st, CUTC, w, _ = g["cut C: part 3 rewritten (damaged), power cut in its data"]
    rep.check("cut C: the mark was cleared first (one header write), then the cut fell inside part 3's data (its first slice written)",
              in_region(w) == [REGION + HDR_B] + list(range(part_start(3), part_start(3) + 128)), f"{len(in_region(w))} sectors {[hex(x) for x in in_region(w)[:3]]}")
    g = collect([go("look after cut C", 0, CUTC), go("part 3 again after cut C", 3, CUTC)])
    st, new, w, _ = g["look after cut C"]
    rep.check("after cut C: part 3 reads absent (its mark cleared before its data was touched), 1 and 2 good",
              st.get("parts") == ["good", "good", "absent", "absent"], json.dumps(st))
    st, new, w, _ = g["part 3 again after cut C"]
    rep.check("after cut C: the next boot writes part 3 again; parts 1-3 good, data equal to the clean card's",
              st.get("action_name") == "written" and st.get("parts") == ["good", "good", "good", "absent"]
              and all(new.get(x) == P3.get(x) for x in range(part_start(1), part_start(4)) if x in P3 or x in new), json.dumps(st))

    passed = all(ok for _, ok, _ in rep.rows)
    md = [f"# Voyce +Drive store in the emulator ({datetime.datetime.now():%Y-%m-%d %H:%M})", "",
          f"**{'PASS' if passed else 'FAIL'}: {sum(ok for _, ok, _ in rep.rows)} of {len(rep.rows)} checks.** {len(rep.runs)} runs, each booted from reset in "
          f"tools/vy_emu's vy_card_drive (digikit's panel_drive plus card dumps); {time.time() - t0:.0f} s.", "",
          "Builds: " + ", ".join(f"`{B.syx[n].name}`" for n in range(5)) + f"; control `{CONTROL.name}`.", "",
          "| check | |", "|---|---|"] + [f"| {n} | {'PASS' if ok else '**FAIL** ' + d.replace('|', '/')} |" for n, ok, d in rep.rows] + [
          "", "Per run (`report.json`): the store's state as the probe would read it, sectors written in Voyce's place and outside it.", "",
          "| run | state | place | action | parts | writes | refused | in place | outside |", "|---|---|---|---|---|---|---|---|---|"] + [
          f"| {k} | {r['store'].get('state_name', '-')} | {r['store'].get('place_name', '-')} | {r['store'].get('action_name', '-')} | "
          f"{' '.join(r['store'].get('parts', ['-']))} | {r['store'].get('writes', '-')} | {r['store'].get('refused', '-')} | {r['written_in_place']} | {r['written_outside']} |"
          for k, r in rep.runs.items()]
    (out / "REPORT.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / "report.json").write_text(json.dumps({"checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in rep.rows], "runs": rep.runs,
                                                 "builds": {n: str(B.syx[n].relative_to(PROJECT)) for n in range(5)}}, indent=1) + "\n")
    print(f"{'PASS' if passed else 'FAIL'} {sum(ok for _, ok, _ in rep.rows)}/{len(rep.rows)}; report {out.relative_to(PROJECT)}/REPORT.md")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
