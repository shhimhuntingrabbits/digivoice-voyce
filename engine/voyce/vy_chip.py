"""Voyce stage 3 (2026-12-22): the chip code in digikit's emulator (its fast native engine) against the PC build of the same engine, every output sample bit for bit, and what the engine keeps in memory.

    python -B engine/voyce/vy_chip.py [part of a scene's name ...]            -> engine/voyce/checks/<time>_chip.txt, exit 0 = the same

The PC build equals the approved reference (vy_check.py). Also: the gaps between the data stay untouched, the code stays as it was, and how many instructions a frame takes (a count, not a load: the
emulator does not know the chip's waits). Our own code (Digivoice, AGPL-3.0-or-later). digikit: ElekLabs/digikit, used as a tool."""
from __future__ import annotations
import datetime, pathlib, struct, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import vy_link as L, vy_pc as PC, vy_check as CK      # noqa: E402,E401
E, VT = L.E, L.VT
STACK, OUT, DRV, CAN = 0x80820000 + 0x1000000, 0x200E7000, 0x200E6000, 0xA5A5A5A5
_c = {}


def driver(sym: dict) -> str:
    R = ["      R0 = 0;", "      DM(0x200E6F00) = R0;", "vd_row:", "      R0 = DM(0x200E6F00);", "      R1 = LSHIFT R0 BY 7;", f"      R2 = {OUT:#x};", "      R1 = R1 + R2;", "@ARGS", f"      CALL {sym['voice.']:#x};",
         "      R0 = DM(0x200E6F00);", "      R1 = 1;", "      R0 = R0 + R1;", "      DM(0x200E6F00) = R0;", "      R1 = 16;", "      COMP(R0, R1);", "      IF LT JUMP vd_row;", "      RTS;"]
    return "\n".join([".SECTION/PM seg_pmco;", ".NOCOMPRESS;", ".GLOBAL vd_boot.;", "vd_boot.:", f"      CALL {sym['boot.']:#x};", "      RTS;", ".GLOBAL vd_one.;", "vd_one.:", f"      CALL {sym['ctl.']:#x};"] + R) + "\n"


def args_of(lay, sym):
    """the lines by which the loop hands voice(v, out) its arguments, from R0 and R1"""
    u, _ = L.PC.unit(sym, lay["G"], L.SHOTS_AT)
    done = L.CC.to_sharc(u, lay["SPILL"])[3]
    put = lambda w, r: f"      DM({w[1]:#x}) = {r};" if w[0] in "mM" else f"      {w[0].upper()}{w[1]} = {'PASS ' if w[0] == 'r' else ''}{r};"        # noqa: E731
    return "\n".join(["      R12 = PASS R0;", "      R13 = PASS R1;"] + [put(w, r) for w, r in zip(done["voice"]["args"], ("R12", "R13")) if w])


class Chip:
    def __init__(s, spec):
        import tempfile
        H = s.H = E._H()
        from tools.sharc_dev import sharc_transpile_run as nr     # noqa: PLC0415
        s.nr, lay = nr, spec["layout"]
        s.T = VT.tables()
        t = driver(spec["symbols"]).replace("@ARGS", args_of(lay, s.T.sym))
        base = E.L2_SW + (DRV - E.L2_LOAD) // 2
        work = pathlib.Path(tempfile.mkdtemp())
        code, offs = E.assemble_text(H, t, "drv", work)
        lab = E.scan(t)[0]
        s.boot, s.one = (base + offs[lab[n]] // 2 for n in ("vd_boot.", "vd_one."))
        s.l1, s.l2 = bytes.fromhex(spec["l1"]), bytes.fromhex(spec["l2"])
        bk = E.bootstream.block
        mem = H.sharcldr.LoadedMemory.from_stream(b"".join([bk(E.WD.dm_to_load(E.L1_CODE_DM), s.l1 + bytes(-len(s.l1) % 4)), bk(E.WD.dm_to_load(lay["STATE"]), bytes(E.L1_REGION[1] - lay["STATE"])),
                                                          bk(E.L2_RANGE[0], s.l2 + bytes(-len(s.l2) % 4)), bk(L.SHOTS_AT, bytes(1280)), bk(DRV, code + bytes(0x2000 - len(code))), bk(VT.BASE, s.T.words.tobytes()),
                                                          bk(s.T.xbase, np.ascontiguousarray(s.T.x, "<f4").tobytes()), bk(PC.FRAME & ~3, bytes(2688))]))
        s.core = nr.NativeCore(nr.pack_image(mem), str(H.NATIVE))
        nr.to_native(s.core, H.sr.make_state(mem, s.one, regs={"MODE1": H.MODE1_RND32, **H.FIXED}))
        s.core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        s.lay = lay
        names = ["STATE", "MISC", "SPILL", "G", "END"]
        s.ends = {}
        words = (L.PC.places(lay["G"], L.SHOTS_AT)[1] - lay["G"]) // 4
        size = dict(STATE=0x100, MISC=4 * L.MISC, G=4 * words)
        s.gaps = [(n, lay[n] + size[n], lay[names[i + 1]]) for i, n in enumerate(names[:-1]) if n in size]
        s.words = words
        for _, lo, hi in s.gaps:
            for at in range(lo, hi, 4):
                s.core.poke(at, CAN.to_bytes(4, "little"), 4)

    def call(s, sw):
        c = s.core
        c.fresh_call(sw, s.H.RETURN_SW)
        c.set_reg(s.H.st.UREG_CODES["I7"], s.H.st.Const(STACK))
        n = c.run(5_000_000)
        if c.pc() != s.H.RETURN_SW:
            raise RuntimeError(f"stopped at {c.pc():#x} after {n}: {c._halted_reason}")
        return n

    def run(s, frames):
        o, n = np.empty((len(frames), 512), "<u4"), []
        for k, fr in enumerate(frames):
            s.core.poke(PC.FRAME, fr, 4)
            n.append(s.call(s.one))
            for i in range(512):
                o[k, i] = s.core.peek(OUT + 4 * i, 4)
        return o, n

    def intact(s):
        bad = [g for g, lo, hi in s.gaps if any(s.core.peek(a, 4) != CAN for a in range(lo, hi, 4))]
        for at, code in ((E.L1_CODE_DM, s.l1), (E.L2_RANGE[0], s.l2)):
            if any(s.core.peek(at + i, 4) != struct.unpack_from("<I", code, i)[0] for i in range(0, len(code) & ~3, 4)):
                bad.append(f"code at {at:#x}")
        return bad


def work(a):
    nm, sc = a
    import vc_ref as R, vy_ref
    t0 = time.time()
    c = _c.get("c") or _c.setdefault("c", Chip(L.load_spec()))
    e = _c.get("e") or _c.setdefault("e", PC.Engine())
    F = CK.rough(*sc) if nm.startswith("rough") else R.play(*sc)
    e.reset()
    c.call(c.boot)
    old = nm.startswith("held")
    pcrun = lambda F: e.run(F, True)                       # noqa: E731
    y = np.concatenate(CK.aged(e, F, lambda a, x=None: e.d.peek(a) if x is None else e.d.poke(a, x), e.u.places["NOTES"], pcrun), 1) if old else pcrun(F)
    y = np.ascontiguousarray(y).view("<u4").reshape(16, len(F), 32).transpose(1, 0, 2).reshape(len(F), 512)
    try:
        if old:
            P = CK.aged(e, F, lambda a, x=None: c.core.peek(a, 4) if x is None else c.core.poke(a, x.to_bytes(4, "little"), 4), e.u.places["NOTES"] - 0x280000 + c.lay["G"], c.run)
            o, n = np.concatenate([p[0] for p in P]), P[0][1] + P[1][1]
        else:
            o, n = c.run(F)
    except RuntimeError as x:
        return nm, len(F), str(x), [0], 0
    own = np.array([np.frombuffer(fr, "<u2", 16, 148) == 5 for fr in F]).repeat(32, 1)
    d = (o != y) & own
    msg = ""
    if d.any():
        k, i = (int(q[0]) for q in np.nonzero(d))
        msg = f"first at frame {k} voice {i // 32} sample {i % 32}: {o[k, i]:#010x} for {y[k, i]:#010x}; {int(d.sum())} samples"
    g, pc = c.lay["G"], 0x280000                       # what is kept, word for word (addresses into the store moved to the chip's)
    dif = []
    lo, hi = pc, pc + 4 * c.words
    for i in range(c.words):
        x, z = c.core.peek(g + 4 * i, 4), e.d.peek(pc + 4 * i)
        if x != z and not (lo <= z < hi and x - g == z - pc):
            dif.append(i)
    if dif:
        msg += f"; {len(dif)} kept words differ, first {dif[:6]}"
    b = c.intact()
    if b:
        msg += f"; written over: {b}"
    return nm, len(F), msg, n, time.time() - t0


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    PC.build()
    spec = L.load_spec()
    J = list(CK.scenes().items()) + [(f"rough {i}", (700, i)) for i in range(11)]
    if len(sys.argv) > 1:
        J = [j for j in J if any(a in j[0] for a in sys.argv[1:])]
    t0, bad, rows = time.time(), 0, [f"chip code {pathlib.Path(spec['folder']).name} in digikit's native emulator against the PC build"]
    with ProcessPoolExecutor(6) as ex:
        for nm, n, msg, c, t in ex.map(work, J):
            bad += bool(msg)
            rows.append(f"{nm:24} {n:5} frames, instructions a frame: mean {np.mean(c):8,.0f}, most {max(c):8,}: {msg or 'the same'}  ({t:.0f} s)")
            print(rows[-1], flush=True)
    rows.append(f"{len(J)} scenes, {bad} differ, {time.time() - t0:.0f} s: {'PASS' if not bad else 'FAIL'}")
    print(rows[-1])
    if len(sys.argv) == 1:
        (HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_chip.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    raise SystemExit(bool(bad))
