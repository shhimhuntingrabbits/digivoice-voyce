"""Gate for the load test singers (2026-12-19): the chip code from the built image's own memory against vs_ref.py, every output bit for bit.

    python -B tools\\vox_cf\\vs_check.py [--eng tools\\vox_cf\\vseng_<stamp>]       # a NEW tools/vox_cf/vschk_<stamp>/report.txt, exit 0 = PASS

Ten scenes of 260-600 frames: notes over the whole useful range, bends, the singers knob, SIZE and SYL turned while a note is held, note off, a note over a sounding one, the row
changing machine; since version 2 also octave jumps without a new note, singers taken off and put back, the measuring tone, note words at both ends of the 16 bits, garbage in every knob. The native emulator runs all of them, digikit's Python runner the first frames of one (both must agree). Also: the guard gaps between the data buffers and the
code stay untouched, and how many chip instructions a block takes per singer (a count, NOT a load figure: the emulator does not know the chip's waits)."""
from __future__ import annotations
import argparse, datetime, pathlib, struct, sys, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vs_engine as S, vs_ref as R, vs_gen as G  # noqa: E402,E401
E, VT = S.E, S.VT
H = E._H()
STACK, OUT, CAN = 0x80820000, 0x80810000, 0xA5A5A5A5


def scenes():
    r = np.random.default_rng(11)
    X = {}
    def seq(v, n, ev):                                         # ev(k) -> (row, on, off)
        return v, [R.make_frame({v: a}, on=b << v, off=c << v) for a, b, c in map(ev, range(n))]
    notes = [36, 43, 48, 53, 54, 59, 60, 66, 67, 72, 79, 84]
    X["notes, one singer"] = seq(3, 12 * 40, lambda k: (dict(note=notes[k // 40], SYL=0x100 * (1 + k // 40 % 3)), k % 40 == 0, k % 40 == 30))
    X["16 singers"] = seq(0, 260, lambda k: (dict(note=[50, 57, 64, 70][k // 65], SRC=0x7F00, SYL=0x100 + 0x100 * (k // 65 % 2)), k % 65 == 0, k == 240))
    X["knobs while held"] = seq(15, 300, lambda k: (dict(note=55, SRC=min(0x7F00, 110 * k), SIZE=int(0x3F80 + 0x3F00 * np.sin(k / 20.))), k == 0, k == 280))
    X["bend"] = seq(7, 300, lambda k: (dict(note=60 + 7 * np.sin(k / 30.), SRC=0x1800), k == 0, 0))
    z = r.integers(0, 127, (80, 5))
    X["random"] = seq(9, 480, lambda k: (dict(note=30 + z[k // 12][0] % 60, SRC=int(z[k // 12][1]) << 8, SIZE=int(z[k // 12][2]) << 8, SYL=0x100 * (1 + int(z[k // 12][3]) % 4)), k % 12 == 0 and z[k // 12][4] > 40, k % 12 == 7 and z[k // 12][4] % 3 == 0))
    X["jumps, no new note"] = seq(2, 360, lambda k: (dict(note=[36, 84, 48, 72, 60, 24][k // 30 % 6], SRC=0x3800), k == 0, 0))
    X["singers off and on"] = seq(4, 420, lambda k: (dict(note=43, SRC=[0x7F00, 0, 0x3800, 0x1000][k // 30 % 4] if k < 200 else 0x7F00 if k < 230 else 0), k == 0, 0))
    X["singers turned down slowly"] = seq(8, 600, lambda k: (dict(note=[24, 43][k // 300], SRC=max(0, 0x7F00 - 0x800 * (k % 300 // 14))), k % 300 == 0, 0))
    X["measuring tone"] = seq(6, 260, lambda k: (dict(note=50 + k // 65 * 7, SRC=0x7F00 if k % 130 < 65 else 0x1800, SYL=0x300), k % 65 == 0, k == 250))
    g = r.integers(0, 65536, (60, 4))
    X["garbage words"] = seq(1, 480, lambda k: (dict(word=[0, 65535, int(g[k // 8][0]), int(g[k // 8][0])][k // 8 % 4], SRC=int(g[k // 8][1]), SIZE=int(g[k // 8][2]), SYL=int(g[k // 8][3])), k % 24 == 0, k % 72 == 60))
    X["the Bass voice"] = seq(10, 390, lambda k: (dict(note=[36, 41, 45, 52, 57, 48][k // 65], SRC=[0, 0, 0x3800][k // 130], SYL=[0x400, 0x500, 0x400, 0x500, 0x600, 0x400][k // 65]), k % 65 == 0, k == 380))
    X["machine changes"] = seq(5, 260, lambda k: (dict(note=52, SRC=0x0800, machine=5 if k // 60 % 2 == 0 else 2), k % 120 == 0 or k % 120 == 65, 0))
    return X


def per_voice(lay, v):
    P = lay["P"]
    return {P + 4: v, P + 8: 4, P + 16: lay["HEAD"] + 12 * v, P + 72: OUT, P + 104: OUT}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eng", type=pathlib.Path)
    a = ap.parse_args()
    spec = S.load_spec(a.eng)
    lay = spec["layout"]
    out = HERE / f"vschk_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    from tools.sharc_dev import sharc_transpile_run as nr     # noqa: PLC0415
    t = S.D.tables()
    s7 = S.section7(S.stock7(), spec, extra_blocks=[(S.D.BASE, t), (VT.AREA, VT.header(t))], check_size=False)
    mem = H.sharcldr.LoadedMemory.from_stream(s7)
    T, rows, ok = R.Tables(), [f"Load test singers against the reference, {datetime.datetime.now():%Y-%m-%d %H:%M}", f"engine {pathlib.Path(spec['folder']).name}"], True
    sizes = dict(S.ITEMS)
    names = [n for n, _ in S.ITEMS] + ["END"]
    gaps = [(n, lay[n] + (sizes[n] + 3 & ~3), lay[names[i + 1]]) for i, n in enumerate(names[:-1])]
    code = bytes.fromhex(spec["l1"])
    entry, u32 = spec["frame_sw"], lambda y: struct.unpack("<32I", np.asarray(y, "<f4").tobytes())
    X = scenes()
    total = 0
    for nm, (v, fr) in X.items():
        V = R.Voice(T, v)
        core = nr.NativeCore(nr.pack_image(mem), str(H.NATIVE))
        nr.to_native(core, H.sr.make_state(mem, entry, regs={"MODE1": H.MODE1_RND32, **H.FIXED}))
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        for _, lo, hi in gaps:
            for at in range(lo, hi, 4):
                core.poke(at, CAN.to_bytes(4, "little"), 4)
        bad, n, peak, t0, step = [], [], 0., time.time(), 0.
        for k, f in enumerate(fr):
            for at, w in per_voice(lay, v).items():
                core.poke(at, w.to_bytes(4, "little"), 4)
            core.poke(E.FRAME_COPY, f, 4)
            core.fresh_call(entry, H.RETURN_SW)
            core.set_reg(H.st.UREG_CODES["R4"], H.st.Const(lay["P"]))
            core.set_reg(H.st.UREG_CODES["I7"], H.st.Const(STACK))
            g0 = V.grains_run
            V.lo = V.hi = None
            c = core.run(3_000_000)
            y = V.frame(R.word(f))
            n.append((c, V.grains_run - g0))
            if V.hi is not None and not (0 <= V.lo and V.hi < 2 * S.D.NS):
                bad.append(f"frame {k}: reads outside its recording ({V.lo}..{V.hi})")
            if not np.isfinite(y).all():
                bad.append(f"frame {k}: not a number")
            peak = max(peak, float(np.abs(y).max()))
            got, want = [core.peek(OUT + 4 * i, 4) for i in range(32)], list(u32(y))
            if got != want or core.pc() != H.RETURN_SW:
                i = next((i for i in range(32) if got[i] != want[i]), -1)
                bad.append(f"frame {k} sample {i}: {got[i]:#010x} vs {want[i]:#010x}, pc {core.pc():#x}")
        if V.cut:
            bad.append(f"{V.cut} grains cut short")
        broken = [g for g, lo, hi in gaps if any(core.peek(at, 4) != CAN for at in range(lo, hi, 4))]
        same = all(core.peek(E.L1_CODE_DM + i, 4) == struct.unpack_from("<I", code, i)[0] for i in range(0, len(code) & ~3, 4))
        rows.append(f"native, {nm} (voice {v}): {len(fr)} frames, {len(bad)} differ{' (first: ' + bad[0] + ')' if bad else ''}; peak {peak:.2f}; guard gaps "
                    f"{'intact' if not broken else 'BROKEN after ' + ', '.join(broken)}; code unchanged: {same}; instructions a frame {min(c for c, _ in n):,}-{max(c for c, _ in n):,}; {time.time() - t0:.0f} s")
        ok &= not bad and not broken and same and peak > .02
        total += len(fr)
    rows.append(f"total {total:,} frames")
    v, fr = X["bend"]
    V, run, bad = R.Voice(T, v), H.sr.Runner(mem, entry, regs={"MODE1": H.MODE1_RND32, **H.FIXED}), 0
    for f in fr[:12]:
        run = run.fresh_call(entry, regs={"R4": lay["P"], "I7": STACK}, return_address=H.RETURN_SW)
        for at, w in {**per_voice(lay, v), **{E.FRAME_COPY + 4 * i: struct.unpack_from("<I", f, 4 * i)[0] for i in range(672)}}.items():
            H._dm_write(run.state, at, 4, H.st.Const(w))
        res = run.run(3_000_000)
        got = [getattr(H._dm_read(run.state, OUT + 4 * i, 4), "value", None) for i in range(32)]
        bad += got != list(u32(V.frame(R.word(f)))) or res.final_pc_sw != H.RETURN_SW
    rows.append(f"digikit's Python runner, bend, 12 frames: {bad} differ")
    ok &= bad == 0
    rows.append("PASS" if ok else "FAIL")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows) + f"\n{out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
