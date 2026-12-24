"""Voyce stage 3 (2026-12-22): how long the chip engine takes, estimated: every instruction of a few frames stepped in digikit's native engine and priced as tools/vox_cf/vs_cycles.py prices them
(ADI's waits; a miss of the data cache 100 cycles, a guess), then scaled with load_factors.json, which was fitted to the owner's readings of the load test (eleven of them, 2026-12-20).
New here: code in the second memory (L2) goes through a model of the instruction cache, two ways of 256 lines, 30 cycles a miss (dnfw's guess, as for VOX).

    python -B engine/voyce/vy_cycles.py [part of a chord's name ...]            -> engine/voyce/checks/<time>_load.txt
An estimate, not a measurement. Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import collections, datetime, json, pathlib, re, sys, tempfile
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import vy_link as L, vy_chip as C                     # noqa: E402,E401
E, PC = L.E, L.PC
MISS, IMISS, FRAME = 100, 30, 666667
SH = C.CK.SH


def decode(spec, H):
    out, ends, name, lab = {}, set(), {}, {}
    for n in ("L1", "L2"):
        text = (pathlib.Path(spec["folder"]) / f"vy_{n.lower()}.asm").read_text(encoding="utf-8")
        code, offs = E.assemble_text(H, text, "cyc", pathlib.Path(tempfile.mkdtemp()))
        assert code.hex() == spec[n.lower()]
        k, fn = 0, ""
        for line in text.splitlines():
            t = line.split("//", 1)[0].strip()
            while (m := re.match(r"^([A-Za-z_][\w.]*):\s*", t)):
                lab[m.group(1)] = L.BASES[n] + offs[k] // 2 if k < len(offs) else 0
                if m.group(1).endswith("."):
                    fn = m.group(1)[:-1]
                t = t[m.end():]
            if not t or t.startswith("."):
                continue
            reads, fl, iw, mem = set(), set(), None, []
            for part in [x.strip(" ;") for x in re.split(r",(?![^()]*\))", re.sub(r"^LCNTR.*", "", t))]:
                for m in re.finditer(r"DM\((?:(-?\w+), )?(I\d)(?:, M\d)?\)", part):
                    mem.append((m.group(2), int(m.group(1)) if m.group(1) and m.group(1).lstrip("-").isdigit() else m.group(1) or 0))
                if (m := re.match(r"([IM]\d) = ", part)):
                    iw = m.group(1)
                if "DM(" in part or iw:
                    continue
                m = re.match(r"(?:COMP\((.*)\)|(?:IF \w+ )?([RF])(\d+) = (.*))", part)
                if m:
                    rhs = m.group(1) or m.group(4)
                    if not re.match(r"-?(0x)?[0-9A-Fa-f]+$", rhs):
                        reads |= {int(x) for x in re.findall(r"\b[RF](\d+)", rhs)}
                        if m.group(2) and (m.group(2) == "F" or "TRUNC" in rhs):
                            fl.add(int(m.group(3)))
            kind = "cond" if re.match(r"IF \w+ JUMP", t) else "jump" if re.match(r"JUMP|CALL|RTS", t) else "do" if "DO " in t else ""
            pc = L.BASES[n] + offs[k] // 2
            out[pc] = (t, reads, fl, iw, mem, kind)
            name[pc] = fn
            if kind == "do":
                ends.add(re.search(r"DO (\w+) UNTIL", t).group(1))
            k += 1
    return out, {lab[e] for e in ends}, name


class Cache:
    def __init__(s, sets):
        s.n, s.sets, s.miss = sets, [[] for _ in range(sets)], 0

    def read(s, a):
        ln = a >> 6
        w = s.sets[ln % s.n]
        if ln in w:
            w.remove(ln)
        else:
            s.miss += 1
            if len(w) > 1:
                w.pop(0)
        w.append(ln)


def chords():
    up = lambda b, n: [b + q for q in SH[:n]]             # noqa: E731
    ch = lambda v, y, N, ln=.4, **k: ([(.004, v, y, n, ln, k) for n in N], .42, {})          # noqa: E731
    return {"nothing sounds": (([], .05, {}), 60, 4), "1 note Scat AH": (ch("SCAT", "AH", [57]), 420, 8), "16 notes Scat DWAH": (ch("SCAT", "DWAH", up(48, 16)), 330, 6), "4 notes Choir AH": (ch("CHOIR", "AH", (48, 55, 60, 64)), 420, 8),
            "12 notes from 72 Choir AH": (ch("CHOIR", "AH", up(72, 12)), 450, 6), "16 notes from 60 Choir LA": (ch("CHOIR", "LA", up(60, 16)), 450, 6), "16 notes from 60 Choir LA, start": (ch("CHOIR", "LA", up(60, 16)), 6, 10),
            "12 from 72 Choir AH, VOWL up": (ch("CHOIR", "AH", up(72, 12), VOWL=90), 450, 6), "12 from 72 Choir AH, GRWL OPEN": (ch("CHOIR", "AH", up(72, 12), GRWL=100, OPEN=127), 300, 6),
            "12 from 72 Choir WAH, moving": (ch("CHOIR", "WAH", up(72, 12)), 60, 6), "12 from 72 Choir AH, all start": (ch("CHOIR", "AH", up(72, 12)), 6, 16),
            "4 notes Big Choir AH": (ch("BIG", "AH", (60, 64, 67, 72)), 450, 6), "16 notes from 36 Bass DOOM, closing": (ch("BASS", "DOOM", up(36, 16), .18), 390, 6)}


_c = {}
WHERE = __import__("os").environ.get("VY_WHERE", "").split()


def work(a):
    nm, (sc, skip, take) = a
    import vc_ref as R, vy_ref
    spec = L.load_spec()
    c = _c.get("c") or _c.setdefault("c", C.Chip(spec))
    H, core = c.H, c.core
    ins, ends, fn = _c.get("d") or _c.setdefault("d", decode(spec, H))
    UR = {f"I{i}": H.st.UREG_CODES[f"I{i}"] for i in range(6)}
    F = R.play(*sc) if sc[0] else [R.make_frame({v: dict(note=60) for v in range(16)})] * 80
    c.call(c.boot)
    at, many = collections.Counter(), collections.Counter()
    res, prof, dc, ic, pred, peak = collections.Counter(), collections.Counter(), Cache(128), Cache(256), {}, 0
    for k in range(skip + take):
        core.poke(PC.FRAME, F[k], 4)
        if k < skip:
            c.call(c.one)
            continue
        core.fresh_call(c.one, H.RETURN_SW)
        core.set_reg(H.st.UREG_CODES["I7"], H.st.Const(C.STACK))
        lastf, idx, n, pc, before = set(), {}, 0, core.pc(), sum(res.values()) + MISS * dc.miss
        while pc != H.RETURN_SW:
            if pc not in ins:                             # the test's own driver
                core.run(1)
                pc = core.pc()
                continue
            tx, reads, fl, iw, mem, kind = ins[pc]
            n += 1
            w = 1 + bool(reads & lastf)
            for i, off in mem:
                if i in idx:
                    w += max(0, 4 - (n - idx[i] - 1))
                if isinstance(off, str):                  # DM(M4, I4): the modifier counts, and has its own wait
                    if off in idx:
                        w += max(0, 4 - (n - idx[off] - 1))
                    off = getattr(core.get_reg(H.st.UREG_CODES[off]), "value", 0)
                    off -= (off >> 31) << 32
                a = getattr(core.get_reg(UR[i]), "value", 0) + 4 * off
                if a >= 0x80000000 and " = DM" in tx:
                    dc.read(a)
            if pc >= L.BASES["L2"]:
                ic.read(2 * pc)
            lastf = fl
            if iw:
                idx[iw] = n
            core.run(1)
            new = core.pc()
            follow = not 0 < new - pc < 4
            if kind == "jump":
                w += 6
            elif kind == "cond":
                s = pred.get(pc, 1)
                w += 11 * ((s > 1) != follow)
                pred[pc] = min(3, s + 1) if follow else max(0, s - 1)
            elif pc in ends and not follow:
                w += 11
            res["core"] += w
            res["instructions"] += 0
            prof[fn[pc]] += w
            at[pc] += w
            many[pc] += 1
            pc = new
        peak = max(peak, sum(res.values()) + MISS * dc.miss - before)
    if WHERE:                                             # where the time goes, line by line
        for pc in sorted(at):
            if fn[pc] in WHERE:
                print(f"{at[pc] / take:8.0f} {many[pc] / take:7.0f}  {fn[pc]:8} {ins[pc][0]}")
    e = lambda x: x / take                                # noqa: E731
    return nm, e(res["core"]), e(dc.miss), e(ic.miss), peak, {k: v / take for k, v in prof.most_common(12)}


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    K = json.loads((HERE.parents[0] / "samples/voice_chip_261220/load_factors.json").read_text())
    J = [j for j in chords().items() if len(sys.argv) < 2 or any(a in j[0] for a in sys.argv[1:])]
    rows = [f"chip code {pathlib.Path(L.load_spec()['folder']).name}: an estimate, in percent of a frame; 33.42 is stock's own"]
    with ProcessPoolExecutor(6) as ex:
        for nm, core, dm, im, pk, prof in ex.map(work, J):
            load = lambda x, m, i: 33.42 + 100 / FRAME * (K["core"] * (x + IMISS * i) + K["cache"] * MISS * m)       # noqa: E731
            rows.append(f"{nm:36} {load(core, dm, im):5.1f} %   core {core:9,.0f} cycles, data misses {dm:5.0f}, code misses {im:4.0f}   | " + ", ".join(f"{k} {v:,.0f}" for k, v in prof.items()))
            print(rows[-1], flush=True)
    (HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_load.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
