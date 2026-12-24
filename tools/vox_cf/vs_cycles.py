"""How long the load test singers really take on the chip, estimated (2026-12-20): instructions PLUS the waits the emulator does not know.

    python -B tools\\vox_cf\\vs_cycles.py v1|v2        # prints a table; the waits from ADI's SHARC+ Core Programming Reference Rev 1.5

Every instruction of a few settled frames is stepped in digikit's native engine, in the order the 16-voice loop runs them, and priced:
  1 cycle each; +1 when a float result is used by the very next compute (table 4-36); an index register loaded less than 5 instructions before its use: the rest of
  4 cycles (4-38); a jump, call or return 6 (4-39, no branch prediction counted); a conditional jump 11 when a 2-bit predictor would miss; the end of a hardware loop 11 (4-41).
  Reads of the sound data go through a model of the 16 KB data cache (2 ways, 64-byte lines, least recently used); a miss is priced at MISS cycles, a GUESS.
An estimate, not a measurement: the sheet's readings decide. Our own code (Digivoice, AGPL-3.0-or-later); engine: digikit (ElekLabs, AGPL-3.0-or-later)."""
from __future__ import annotations
import collections, importlib.util, json, pathlib, re, struct, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vs_engine as S, vs_ref as R                # noqa: E402,E401
E, VT = S.E, S.VT
H = E._H()
MISS, FRAME = 100, 666667


def load(which):
    if which == "v2":
        return S.load_spec(), S.D
    sp = importlib.util.spec_from_file_location("vs_data_v1", HERE / "singtest_v1_261220" / "vs_data.py")
    D = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(D)
    f = HERE / "vseng_261220-000415"
    return {**json.loads((f / "vs_engine.json").read_text(encoding="utf-8")), "folder": str(f)}, D


def decode(spec):
    """pc -> (text, compute reads, float results, index written, index used, kind)"""
    text = (pathlib.Path(spec["folder"]) / "vs_l1.asm").read_text(encoding="utf-8")
    code, offs = E.assemble_text(H, text, "cyc", pathlib.Path(tempfile.mkdtemp()))
    assert code.hex() == spec["l1"], "the assembled text is not the engine's code"
    out, k, lab = {}, 0, {}
    for line in text.splitlines():
        t = line.split("//", 1)[0].strip()
        while (m := re.match(r"^([A-Za-z_][\w.]*):\s*", t)):
            lab[m.group(1)] = E.L1_CODE_SW + offs[k] // 2
            t = t[m.end():]
        if not t or t.startswith("."):
            continue
        reads, fl, iw, iu = set(), set(), None, set()
        body = re.sub(r"^LCNTR.*", "", t)
        for part in [x.strip(" ;") for x in re.split(r",(?![^()]*\))", body)]:
            iu |= set(re.findall(r"DM\([^)]*\b(I\d)\b", part))
            if (m := re.match(r"(I\d) = (R|F|DM)", part)):
                iw = m.group(1)
            if "DM(" in part or iw:
                continue
            m = re.match(r"(?:COMP\((.*)\)|([RF])(\d+) = (.*))", part)
            if m:
                rhs = m.group(1) or m.group(4)
                if re.match(r"-?(0x)?[0-9A-F]+$", rhs):
                    continue
                reads |= {int(x) for x in re.findall(r"\b[RF](\d+)", rhs)}
                if m.group(2) and (m.group(2) == "F" or "TRUNC" in rhs):
                    fl.add(int(m.group(3)))
        kind = "cond" if t.startswith("IF") else "jump" if re.match(r"JUMP|CALL|RTS", t) else "do" if "DO " in t else ""
        out[E.L1_CODE_SW + offs[k] // 2] = (t, reads, fl, iw, iu, kind)
        k += 1
    ends = set()
    for pc, x in out.items():
        if x[5] == "do":
            ends.add(lab[re.search(r"DO (\w+) UNTIL", x[0]).group(1)])
    return out, ends, {v: k for k, v in lab.items()}


class Cache:
    def __init__(s):
        s.sets = [[] for _ in range(128)]
        s.miss = s.hit = 0

    def read(s, a):
        ln = a >> 6
        w = s.sets[ln & 127]
        if ln in w:
            w.remove(ln)
            s.hit += 1
        else:
            s.miss += 1
            if len(w) > 1:
                w.pop(0)
        w.append(ln)


def scene(spec, D, dec, rows, frames=140, take=30):
    from tools.sharc_dev import sharc_transpile_run as nr     # noqa: PLC0415
    ins, ends, _ = dec
    lay = spec["layout"]
    t = D.tables()
    mem = H.sharcldr.LoadedMemory.from_stream(S.section7(S.stock7(), spec, extra_blocks=[(D.BASE, t), (VT.AREA, VT.header(t))], check_size=False))
    core = nr.NativeCore(nr.pack_image(mem), str(H.NATIVE))
    nr.to_native(core, H.sr.make_state(mem, spec["frame_sw"], regs={"MODE1": H.MODE1_RND32, **H.FIXED}))
    core.set_option(nr.OPT_RUNTIME_DECODE, 1)
    I4 = H.st.UREG_CODES["I4"]
    P, cache, pred, res, peak = lay["P"], Cache(), {}, collections.Counter(), 0
    loop_lo = spec["symbols"]["vs_loop"]
    for k in range(frames):
        core.poke(E.FRAME_COPY, R.make_frame(rows, on=sum(1 << v for v in rows) if k == 0 else 0), 4)
        fr = 0
        for v in rows:
            for at, w in {P + 4: v, P + 8: 4, P + 16: lay["HEAD"] + 12 * v, P + 72: 0x80810000, P + 104: 0x80810000}.items():
                core.poke(at, w.to_bytes(4, "little"), 4)
            core.fresh_call(spec["frame_sw"], H.RETURN_SW)
            core.set_reg(H.st.UREG_CODES["R4"], H.st.Const(P))
            core.set_reg(H.st.UREG_CODES["I7"], H.st.Const(0x80820000))
            if k < frames - take:
                core.run(3_000_000)
                continue
            lastf, idx, n, pc = set(), {}, 0, core.pc()
            c0 = dict(res)
            while pc != H.RETURN_SW:
                tx, reads, fl, iw, iu, kind = ins[pc]
                n += 1
                res["instructions"] += 1
                if reads & lastf:
                    res["float waits"] += 1
                for i in iu:
                    if i in idx:
                        res["index waits"] += max(0, 4 - (n - idx[i] - 1))
                if iu and "I4" in iu and "M6" in tx and tx.count("DM(I4") and (a := core.get_reg(I4)) is not None:
                    a = getattr(a, "value", 0)
                    if a >= 0x80601000:
                        cache.read(a)
                lastf = fl
                if iw:
                    idx[iw] = n
                core.run(1)
                new = core.pc()
                follow = new != pc + 3 and new != pc + 2 and new != pc + 1
                if kind == "jump":
                    res["jumps"] += 6
                elif kind == "cond":
                    s = pred.get(pc, 1)
                    if (s > 1) != follow:
                        res["missed branches"] += 11
                    pred[pc] = min(3, s + 1) if follow else max(0, s - 1)
                elif pc in ends and not follow:
                    res["loop ends"] += 11
                pc = new
            fr += sum(res.values()) - sum(c0.values())
        peak = max(peak, fr)
    m = cache.miss / take
    return {k: round(v / take) for k, v in res.items()}, m, peak


def main() -> int:
    which = sys.argv[1]
    spec, D = load(which)
    dec = decode(spec)
    print(f"{which}, engine {pathlib.Path(spec['folder']).name}; cycles a frame, settled; a frame is {FRAME:,}; a cache miss priced {MISS} (a guess)")
    for nm, src, notes in (("1 note, 1 singer", 0, (57,)), ("1 note, 16 singers", 0x7800, (57,)), ("1 high note, 16 singers", 0x7800, (79,)), ("4 notes, 8 singers", 0x3800, (48, 55, 60, 64)), ("4 notes, 16 singers", 0x7800, (48, 55, 60, 64))):
        r, m, pk = scene(spec, D, dec, {i: dict(note=n, SRC=src) for i, n in enumerate(notes)}, take=30 if len(notes) == 1 else 12)
        core = sum(r.values())
        print(f"{nm:24} core {core:7,} ({100 * core / FRAME:4.1f} %)  worst frame {100 * pk / FRAME:4.1f} %  cache misses {m:5.0f} (+{100 * m * MISS / FRAME:4.1f} %)  |", ", ".join(f"{k} {v:,}" for k, v in r.items()), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
