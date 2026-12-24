"""Voyce stage 3, final check (2026-12-22): the finished file against Elektron's own, byte by byte. Every byte that differs must be one we meant to change.

    python -B engine/voyce/vy_image_audit.py [BUILD.syx]      -> engine/voyce/checks/<time>_image.txt, exit 0 = PASS

The main program (stock's own length): each changed byte belongs to a listed Voyce edit and holds what that edit says, is one of the eight changes dnfw's platform makes for a sixth
machine and for MIDI, or is what the seven mods alone (built here without Voyce) put there.
What is added after it: dnfw's chunks, each one Voyce's own code or tables as made by make_fw.py, or a mod's.
The sound chip's part: read as the chip's start-up reads it (blocks to addresses): each changed byte belongs to the engine, the load command, the five places make_fw.py hooks, or the header's sums.
All other parts of the file: as stock. Uses dnfw to open the files (angellinares/dn2_firmware_explore, AGPL-3.0-or-later). Our own code (Digivoice, AGPL-3.0-or-later)."""
import contextlib, datetime, io, json, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import make_fw as M                                    # noqa: E402
from dnfw.cli.files import read_image                  # noqa: E402
from dnfw.firmware.load import load                    # noqa: E402
from dnfw.cli import main as D                         # noqa: E402
import build_vox as B                                  # noqa: E402


def sections(p):
    c = load(read_image(pathlib.Path(p))).container
    out = {}
    for s in c.sections:
        x = s.unpack()
        out[s.id] = (s.dest, bytes(x if x is not None else s.raw_payload))
    return out


def runs(a, b, n):
    out, i = [], 0
    while i < n:
        if a[i] != b[i]:
            j = i
            while j < n and a[j] != b[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def main():
    f = M.newest()
    syx = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else M.PROJECT / json.loads(sorted(f.glob("build_*.json"))[-1].read_text())["syx"]
    stamp = f"{datetime.datetime.now():%y%m%d-%H%M%S}"
    only = HERE / "work" / f"mods_only_{stamp}.syx"
    with contextlib.redirect_stdout(io.StringIO()) as log:
        rc = D.main(["mods", "apply", str(M.STOCK)] + [x for m in B.MODS if m != "vox" for x in ("--mod", m)] + ["-o", str(only)])
    assert not rc, log.getvalue()[-800:]
    S, V, O = sections(M.STOCK), sections(syx), sections(only)
    rows, ok = [f"{syx.name} against {M.STOCK.name} and the seven mods alone, {datetime.datetime.now():%Y-%m-%d %H:%M}"], True

    def row(good, t):
        nonlocal ok
        ok &= bool(good)
        rows.append(("PASS  " if good else "FAIL  ") + t)
    row(S.keys() == V.keys() == O.keys(), f"the same parts: {sorted(S)}")
    row(all(S[k][0] == V[k][0] for k in S), "each at stock's address")
    j = json.loads((f / "vox_code.json").read_text(encoding="utf-8"))
    main_id = next(k for k in S if len(S[k][1]) == j["stock_length"])
    dsp_id = 7
    for k in sorted(set(S) - {main_id, dsp_id}):
        row(S[k][1] == V[k][1], f"part {k}: {len(S[k][1]):,} bytes, {'as stock' if S[k][1] == V[k][1] else 'CHANGED'}")
    base, s, v, o = S[main_id][0], S[main_id][1], V[main_id][1], O[main_id][1]
    n = j["stock_length"]
    want, over = {}, 0
    for e in j["edits"]:
        a, new, old = e["va"] - base, bytes.fromhex(e["new"]), bytes.fromhex(e["stock"])
        row(s[a:a + len(old)] == old and len(old) == len(new) and v[a:a + len(new)] == new, f"edit {e['va']:#x} ({len(new)} B) {e['what'][:90]}") if s[a:a + len(old)] != old or v[a:a + len(new)] != new else None
        for i, x in enumerate(new):
            over += a + i in want
            want[a + i] = x
    row(not over, f"Voyce's {len(j['edits'])} edits: {len(want)} bytes, each as listed and over the stock bytes listed; {over} touched twice")
    # what dnfw's own platform changes for a sixth machine and for MIDI (dnfw's waverider/coldfire.py ATTR_BOUNDS, LOAD_BOUND and the name accessors; mods/bus.py's PCCI and PNRI): the mods alone need none of it
    for va, old, new, what in [(x, "7204", "7205", "one machine more") for x in (0x400DC15C, 0x400DC332, 0x400DC358, 0x400DC37E)] + [(0x400DC19C, "7404", "7405", "one machine more"), (0x400DD286, "7406", "7407", "a saved sound may hold it"),
                              (0x400DC814, "4feffff448d7001c", "4ef946e0....4e71", "a MIDI CC goes to dnfw's hooks first"), (0x400DC8F6, "4feffff448d7001c", "4ef946e0....4e71", "an NRPN too")]:
        a, k = va - base, len(old) // 2
        got = v[a:a + k]
        row(s[a:a + k].hex() == old and all(x in (".", y) for x, y in zip(new, got.hex())) and (k == 2 or int.from_bytes(got[2:6], "big") in range(0x46E00000, 0x46E000F8)), f"dnfw's {va:#x}: {old} -> {got.hex()}, {what}")
        want.update({a + i: x for i, x in enumerate(got) if s[a + i] != x})
    mine = theirs = 0
    lost = []
    for i in range(n):
        if v[i] == s[i]:
            if o[i] != s[i] and i not in want:
                lost.append(i)                         # a mod's change that is not in the build
            continue
        if i in want and v[i] == want[i]:
            mine += 1
        elif v[i] == o[i]:
            theirs += 1
        else:
            lost.append(i)
    clash = [i for i in want if o[i] != s[i]]
    row(not lost, f"the main program's {n:,} bytes: {mine} changed for Voyce, {theirs} by the mods, {len(lost)} by nobody" + (f": {[hex(base + i) for i in lost[:12]]}" if lost else ""))
    row(not clash, f"places both Voyce and a mod change: {len(clash)}" + (f" {[hex(base + i) for i in clash[:8]]}" if clash else ""))
    added = v[n:]
    pieces = [("the pages", j["chunk"]["code"])] + [(c["what"], c["code"]) for c in j["load"]["chunks"]]
    at = [added.find(bytes.fromhex(c)) for _, c in pieces]
    row(min(at) >= 0, "Voyce's own code and tables are in the file as made: " + ", ".join(f"{t} ({len(c) // 2:,} B)" for t, c in pieces))
    row(v[n:] != s[n:] and len(v) - n < 0x40000, f"added after the main program: {len(v) - n:,} bytes (the mods alone: {len(o) - n:,})")
    # -- the sound chip ------------------------------------------------------------------------------------------------------------------------------------------------
    import vox_engine as E                              # noqa: PLC0415
    spec = json.loads((f / "dsp.json").read_text(encoding="utf-8"))
    row(V[dsp_id][1] == M.section7(S[dsp_id][1], spec), "the sound chip's part is the engine's own image, byte for byte")
    from dnfw.waverider import dsp as WD                # noqa: PLC0415,F401
    a, b = S[dsp_id][1], V[dsp_id][1]
    r = runs(a, b, min(len(a), len(b)))
    row(len(r) <= 12 and sum(y - x for x, y in r) < 64, f"inside stock's own {len(a):,} bytes: {len(r)} places, {sum(y - x for x, y in r)} bytes: " + ", ".join(f"{x:#x} {a[x:y].hex()} -> {b[x:y].hex()}" for x, y in r))
    row(O[dsp_id][1] == a, "the mods alone leave the sound chip's part as stock")
    rows.append(f"{'PASS' if ok else 'FAIL'}  (mods-only image for this check: {only.relative_to(M.PROJECT)}; never for the instrument)")
    print("\n".join(rows))
    (HERE / "checks" / f"{stamp}_image.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
