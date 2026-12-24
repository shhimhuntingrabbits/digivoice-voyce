"""Key tracking (and the other five performance modulators) on Voyce's SYL, in digikit's emulator. PC only.

    python -B engine/voyce/vy_keytrack.py probe NAME STEP [STEP ...]      # setup() + free steps, screens and frames
    python -B engine/voyce/vy_keytrack.py <part> ...                      # see PARTS

Image: the installed build, by name. Every run writes a NEW folder engine/voyce/checks/<time>_keytrack_<part>/.
Emulator: digikit's panel_drive (ElekLabs/digikit), through tools/vox_cf/emu_vox_check.py (steps and addresses there
from dnfw, angellinares/dn2_firmware_explore, AGPL-3.0-or-later). See CREDITS.md.
"""
from __future__ import annotations
import datetime, pathlib, sys                                          # noqa: E401
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools/vox_cf")]
import emu_vox_check as EC                                             # noqa: E402
SYX = HERE.parents[1] / "firmware/builds/Digivoice_voyce_1.11_261222-132450.syx"
# the firmware's own button table (dnfw docs/ui-map.md): 1-6 TRIG SRC FLTR AMP FX MOD, 10-15 YES UP NO LEFT DOWN RIGHT
FLTR, YES, UP, NO, LEFT, DOWN, RIGHT, FUNC, TRIG1 = 3, 10, 11, 12, 13, 14, 15, 17, 25


def folder(part):
    d = HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_keytrack_{part}"
    d.mkdir(parents=True)
    return d


def probe(name, *steps):
    out = folder("probe-" + name)
    r = EC.run(SYX, EC.setup() + list(steps), out, name)
    print(out, r.get("wall_s"), [x for x in r.get("results", []) if "hex" in x][:4])


KT, AFTER_KT = 11, ("velocity", "aftertouch", "pitchbend", "modwheel", "breath")      # DOWN taps from the top of SETUP
DEPTH, DEST, SYL_WORD = EC.SOUND1 + 0x136, EC.SOUND1 + 0x138, EC.SOUND1 + 20 + 2 * 27     # track 1's sound: key tracking 1 (found by what the knob changed)
KEYS = (48, 55, 59, 60, 61, 62, 63, 64, 67, 72, 84)


def page(n=KT):
    """SETUP (FUNC + FLTR), N rows down, YES."""
    return [f"press:{FUNC}", f"tap:{FLTR}", f"release:{FUNC}", "wait:40M"] + [f"tap:{DOWN}", "wait:10M"] * n + [f"tap:{YES}", "wait:60M"]


def syllable():
    return ["turn:1:10", "wait:20M"] * 2 + [f"tap:{YES}", "wait:60M"]


def raw(d):
    return round(d * 256) & 0xFFFF


def play(notes, on="10M", off="10M", vel=100):
    return [x for n in notes for x in (f"midi:90{n:02x}{vel:02x}", f"wait:{on}", f"midi:80{n:02x}40", f"wait:{off}")]


def starts(frames, slot=27):
    """[(note, chip voice, the slot's word in the frame with the key down, its later words while that voice holds the note, frame index)]"""
    out, open_ = [], {}
    for i, (_, f) in enumerate(frames):
        if EC.u16(f, 0) != 3:                  # Voyce's sound loader uses the same route: only the audio frames count
            continue
        on, off = EC.u16(f, 34), EC.u16(f, 36)
        for v in range(16):
            w = EC.u16(f, EC.slot_at(v, slot))
            if on >> v & 1:
                out.append([EC.u16(f, 2 + 2 * v) >> 8, v, w, set(), i])
                open_[v] = out[-1]
            elif v in open_:
                if off >> v & 1:
                    del open_[v]
                else:
                    open_[v][3].add(w)
    return out


def saved(d):
    b, n = (pathlib.Path(d) / "frames.bin").read_bytes(), EC.FRAME + 8
    return [(int.from_bytes(b[i:i + 8], "little"), b[i + 8:i + n]) for i in range(0, len(b), n)]


def depths(name, how, notes, *ds):
    """HOW = turn (the knob, to the top) or poke (the sound's own word); NOTES by commas; SYL knob at its rest 0"""
    out = folder("depths-" + name)
    notes = [int(x) for x in notes.split(",")]
    s = EC.setup() + page() + syllable()
    if how == "turn":
        s += ["turn:5:100", "wait:15M"] * 14 + ["frame:depth", f"peek:{DEPTH}:4"] + play(notes)
        ds = ("127",)
    else:
        for d in ds:
            s += [f"poke:{DEPTH}:{raw(float(d)):04x}", "wait:15M"] + play(notes)
    r = EC.run(SYX, s, out, name)
    st = starts(r["frames"])
    L = [f"fault {r.get('fault')}; {len(st)} notes of {len(notes) * len(ds)}", "depth: note word(=/256) [later words if other]"]
    for i, d in enumerate(ds):
        L.append(f"{d:>8}: " + "  ".join(f"{n}:{w / 256:.3f}" + (f"[{sorted(x / 256 for x in l)}]" if l - {w} else "") for n, v, w, l, _ in st[i * len(notes):(i + 1) * len(notes)]))
    (out / "REPORT.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


def push(n):
    """depth 1 with its knob (E) pushed in: whole steps, 4.00 a count in the emulator"""
    return ["press:45", "wait:20M"] + [f"turn:5:{n}", "wait:40M"] * 2 + ["release:45", "wait:20M"]       # the emulator drops the first turn of a knob, so it is sent twice


def names(voice=1):
    import vy_pages as VP                     # noqa: PLC0415
    return VP.VOICE_NAMES[voice], VP.SYL_NAMES[voice]


def report(out, L):
    (out / "REPORT.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L), flush=True)


def hexes(r):
    return [bytes.fromhex(x["hex"]) for x in r["results"] if "hex" in x]


def knob(name, moves, notes=",".join(map(str, KEYS))):
    """the depth by the knob only. MOVES by commas: p4 = pushed, 4 counts; t28 = turned, 28 counts; screen, stored word and notes after each"""
    out, notes = folder("knob-" + name), [int(x) for x in notes.split(",")]
    s = EC.setup() + page() + syllable()
    for i, m in enumerate(moves.split(",")):
        s += (push(int(m[1:])) if m[0] == "p" else [f"turn:5:{m[1:]}", "wait:40M"]) + [f"frame:d{i:02}", f"peek:{DEPTH}:4"] + play(notes)
    r = EC.run(SYX, s, out, name)
    st, n = starts(r["frames"]), len(notes)
    L = [f"fault {r.get('fault')}; {len(st)} of {n * len(moves.split(','))} notes; SYL knob 0; slot 27's word / 256 in the note-on frame [later, if other]"]
    for i, (m, h) in enumerate(zip(moves.split(","), hexes(r))):
        g = st[i * n:i * n + n]
        d = int.from_bytes(h[:2], "big", signed=True) / 256
        L.append(f"{m:>5} depth {d:.4f} dest {h[3]}: " + " ".join(f"{a}:{w / 256:.3f}" + (str(sorted(x / 256 for x in l)) if l - {w} else "") for a, v, w, l, _ in g)
                 + f" | as depth/8 x (key - 60), 0 to 127.996: worst off by {max(abs(w / 256 - min(max(d / 8 * (a - 60), 0), 127.996)) for a, v, w, l, _ in g):.4f}")
    report(out, L)


def leave():
    return [f"tap:{NO}", "wait:40M"] * 2           # back on page 1 (SRC here would go on to page 2)


def at8():
    return EC.setup() + page() + syllable() + push(2) + ["frame:depth"]


def keys(name, syl, lo="48", hi="84", fine="0"):
    """every key LO..HI once at depth 8.00, the SYL knob turned to SYL by hand"""
    out, syl, notes = folder("keys-" + name), int(syl), list(range(int(lo), int(hi) + 1))
    s = at8() + ([f"turn:5:{fine}", "wait:40M"] * 2 + ["frame:depth_fine"] if int(fine) else []) + leave() + ["turn:2:28", "wait:40M"] * (syl // 2) + ["frame:src", f"peek:{SYL_WORD}:2", f"peek:{DEPTH}:4"] + play(notes)
    r = EC.run(SYX, s, out, name)
    h, st, (vn, ny) = hexes(r), starts(r["frames"]), names()
    base = int.from_bytes(h[0], "big") / 256
    L = [f"fault {r.get('fault')}; {len(st)} of {len(notes)} notes; SYL knob {base}, depth {int.from_bytes(h[1][:2], 'big', signed=True) / 256}, voice {vn}, {len(ny)} names"]
    k = [min(w >> 8, len(ny) - 1) for _, _, w, _, _ in st]
    L += [f"key {a}: chip voice {v}, word {w / 256:.3f}{' LATER ' + str(l) if l - {w} else ''} -> {i} {ny[i]}" for (a, v, w, l, _), i in zip(st, k)]
    want = [min(max(int(base) + n - 60, 0), len(ny) - 1) for n in notes]
    L.append(f"{'PASS' if k == want and [a for a, *_ in st] == notes else 'FAIL'}: the syllable is SYL + key - 60, held inside the list, for every key; "
             f"distinct run {[(a, i) for a, i in zip(notes, k) if i][0] if any(k) else None} to the first last-name key {next((a for a, i in zip(notes, k) if i == len(ny) - 1), None)}")
    report(out, L)


def chords(name):
    """together, overlapping, quick changes and a pitch bend at depth 8.00: each voice its own value"""
    out = folder("chords-" + name)
    ch = lambda ns, w="30M": ["midi:" + "".join(f"90{n:02x}64" for n in ns), f"wait:{w}", "midi:" + "".join(f"80{n:02x}40" for n in ns), "wait:30M"]      # noqa: E731
    seq = dict(two=[62, 67], four=[60, 64, 67, 72], eight=[61, 63, 65, 66, 68, 70, 73, 75])
    s = at8()
    for v in seq.values():
        s += ch(v)
    s += ["midi:903e64", "wait:20M", "midi:904364", "wait:20M", "midi:803e40", "wait:10M", "midi:904864", "wait:20M", "midi:804340804840", "wait:30M"]       # 62, then 67 over it, 62 up, then 72
    s += ["midi:" + "".join(f"90{n:02x}6480{n:02x}40" for n in range(61, 77)), "wait:60M"]                                                                 # 16 keys at the wire's full speed
    s += ["midi:e0007f", "wait:20M"] + ch([62, 67]) + ["midi:e00040", "wait:20M"] + ["frame:end"]
    want = [n for v in seq.values() for n in v] + [62, 67, 72] + list(range(61, 77)) + [62, 67]
    r = EC.run(SYX, s, out, name)
    st = starts(r["frames"])
    L = [f"fault {r.get('fault')}; {len(st)} of {len(want)} notes; depth 8.00, SYL knob 0"]
    L += [f"frame {i}: note word {a}, chip voice {v}, syllable word {w / 256:.3f}{' later ' + str(sorted(x / 256 for x in l)) if l - {w} else ''}" for a, v, w, l, i in st]
    good = sorted(w for _, _, w, _, _ in st[:-2]) == sorted((n - 60) << 8 for n in want[:-2]) and all(w == (a - 60) << 8 and not l - {w} for a, _, w, l, _ in st[:-2])
    report(out, L + [f"{'PASS' if good else 'FAIL'}: every voice's word is its own key - 60, from the note-on frame to the key up (the last two notes, with the bend held up, are only listed)"])


def lists(name, n="11", machine="voyce", down="175", up="8", first="0"):
    """row N of SETUP: its destination list opened, turned to the end and back by encoder A, a screen after each 10 counts"""
    out = folder("lists-" + name)
    pick = EC.setup()
    if machine in ("wavetone", "stock"):
        pick = pick[:7] + [f"tap:{DOWN}", "wait:20M"] * 2 + pick[pick.index("frame:machine_sel"):]
    s = (pick if machine != "fmtone" else ["wait:1500M", f"tap:{NO}", "wait:60M", f"tap:{EC.SRC}", "wait:80M"]) + ["frame:a_src"] + page(int(n)) + ["frame:b_page"]
    if int(first):                                    # to the end by the DOWN key, one entry a press, then all the way up by the encoder
        s += ["turn:1:10", "wait:20M"] * 2 + ["frame:down000"]
        for i in range(int(first)):
            s += [f"tap:{DOWN}", "wait:4M", f"frame:down{i + 1:03}"]
    for i in range(int(down)):
        s += ["turn:1:10", "wait:4M", f"frame:down{i:03}"]
    for i in range(int(up)):
        s += ["turn:1:-10", "wait:4M", f"frame:up{i:03}"]
    s += [f"tap:{NO}", "wait:40M", "frame:x_page", f"tap:{NO}", "wait:40M", "frame:y_setup", f"tap:{NO}", "wait:40M", f"tap:{EC.SRC}", "wait:80M", "frame:z_src", "turn:4:28", "wait:40M", "frame:z_turned"] + play([62], "40M", "20M")
    r = EC.run(SYX if machine != "stock" else next((HERE.parents[1] / "firmware/stock").glob("*.syx")), s, out, name)
    st = starts(r["frames"])
    report(out, [f"{name}: outcome {r.get('outcome')}, fault {r.get('fault')}; note after it: {[(a, v) for a, v, *_ in st]}"])


def trigs(name):
    """KEYBOARD mode, the sixteen TRIG keys one after another at depth 8.00"""
    out = folder("trigs-" + name)
    s = at8() + leave() + ["tap:18", "wait:60M", "frame:keyboard"] + [x for k in range(16) for x in (f"tap:{TRIG1 + k}", "wait:15M")] + ["frame:end"]
    r = EC.run(SYX, s, out, name)
    st = starts(r["frames"])
    report(out, [f"fault {r.get('fault')}; key:word/256 " + " ".join(f"{a}:{w / 256:.3f}" for a, v, w, *_ in st)])


def rows(folder_):
    """[(screen, repeats, the highlighted entry's top pixels)] of the down and the up screens, repeats folded"""
    def bar(p):
        t = p.read_text().split()
        g = ["".join(t[3 + 128 * y:3 + 128 * y + 122]) for y in range(64)]
        for y in range(16, 61):
            if "1" * 20 in g[y][28:] and "0" not in g[y][90:120]:
                return "/".join(x[24:] for x in g[y:y + 6])
        return None
    out = {}
    for k in ("down", "up"):
        q = out[k] = []
        for p in sorted(pathlib.Path(folder_).glob(k + "*.pbm")):
            b = bar(p)
            if q and q[-1][2] == b:
                q[-1][1] += 1
            else:
                q.append([p.stem, 1, b])
    return out


def ends(name, image, machine, n):
    """any image: the key tracking list by the DOWN key only, N presses; IMAGE a path; MACHINE fmtone or wavetone"""
    out = folder("ends-" + name)
    s = ["wait:1500M", f"tap:{NO}", "wait:60M"]
    if machine == "wavetone":
        s += [f"press:{FUNC}", f"tap:{EC.SRC}", f"release:{FUNC}", "wait:60M"] + [f"tap:{DOWN}", "wait:20M"] * 2 + ["frame:machine_sel", f"tap:{YES}", "wait:200M", f"tap:{EC.SRC}", "wait:80M"]
    s += page() + ["turn:1:10", "wait:20M"] * 2 + ["frame:down000"]
    for i in range(int(n)):
        s += [f"tap:{DOWN}", "wait:4M", f"frame:down{i + 1:03}"]
    r = EC.run(pathlib.Path(image).resolve(), s, out, name)
    report(out, [f"{name}: {image}, {machine}: outcome {r.get('outcome')}, fault {r.get('fault')}"])


def mono(name):
    """PLAY MODE MONO, then MONO LEG. (SETUP row 5), depth 8.00: keys apart, then overlapping"""
    out = folder("mono-" + name)
    top = [f"press:{FUNC}", f"tap:{FLTR}", f"release:{FUNC}", "wait:40M"] + [f"tap:{DOWN}", "wait:10M"] * 5
    tune = play([62, 67, 65], "20M", "20M") + ["midi:903e64", "wait:20M", "midi:904364", "wait:20M", "midi:904564", "wait:20M", "midi:803e40804340804540", "wait:40M"]
    s = at8() + leave() + top + ["turn:1:10", "wait:40M"] * 6 + ["frame:mode_a"] + tune + ["turn:1:10", "wait:40M"] * 3 + ["frame:mode_b"] + tune
    r = EC.run(SYX, s, out, name)
    st = starts(r["frames"])
    report(out, [f"fault {r.get('fault')}; played in each mode 62 67 65 apart, then 62 67 69 overlapping; note-ons (key:word/256[later]) " + " ".join(f"{a}:{w / 256:.3f}" + (str(sorted(x / 256 for x in l)) if l - {w} else "") for a, v, w, l, _ in st)])


def porta(name):
    """portamento on by NRPN (PORT 391, PTIM 390 = 100, as scripts/emu_note_census.py), depth 8.00: which key does the syllable follow while the pitch glides?"""
    out = folder("porta-" + name)
    s = at8() + leave() + ["midi:B06303B06207B0067FB02600", "wait:40M", "midi:B06303B06206B00664B02600", "wait:40M"] + ["midi:903c64", "wait:40M", "midi:904364", "wait:60M", "midi:803c40804340", "wait:60M"] + play([72, 62, 65], "40M", "20M")
    r = EC.run(SYX, s, out, name)
    L = [f"fault {r.get('fault')}; played 60, 67 over it, then 72, 62, 65 apart"]
    fr = r["frames"]
    for a, v, w, l, i in starts(fr):
        L.append(f"note word at key down {EC.u16(fr[i][1], 2 + 2 * v) / 256:.3f}, 100 frames on {EC.u16(fr[i + 100][1], 2 + 2 * v) / 256:.3f}, 300 on {EC.u16(fr[i + 300][1], 2 + 2 * v) / 256:.3f}; syllable word {w / 256:.3f}, later {min(l) / 256:.3f} to {max(l) / 256:.3f}")
    report(out, L)


PARTS = dict(ends=ends, mono=mono, porta=porta, trigs=trigs, probe=probe, depths=depths, knob=knob, keys=keys, chords=chords, lists=lists)
if __name__ == "__main__":
    PARTS[sys.argv[1]](*sys.argv[2:])
