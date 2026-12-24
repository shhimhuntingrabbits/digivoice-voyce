"""Gate for stage 5.5 part 2 (2026-12-16): VOX's engine as placed in section 7, run from the image's own memory.

    python -B tools\\vox_cf\\vox_engine_check.py [--eng tools\\vox_cf\\eng_<stamp>] [--python-frames N] [--scen a,b]

Writes a NEW folder tools/vox_cf/engchk_<stamp>/ with report.txt. Exit 0 = PASS.

1. **Kernel 17 from the image, every recorded frame.** The memory is the "emu" section 7 (`vox_engine.section7`: stock +
   the table path + the engine, the core copy in place of the MDMA) loaded as the DSP's boot loader would, plus
   vox_data.bin at DDR AREA + 0x1000 (where the ColdFire's load puts it). Code runs where the image puts it (L1 at
   0x2DDC00, L2 at 0x200D0000, the five L1 -> L2 calls absolute); data is VOX's own L1 layout (P with its boot words,
   HEAD with done = 1, the slot, buffers, tables). For each of stage 5.3's five scenarios (tools/vox_asm/frames_
   261215-194223, 53,601 frames), frame after frame: the frame goes where the unpack copies it (0x25C48C), P's per-voice
   words are written as vx_loop writes them (voice, budget, HEAD, store, output buffer), kernel 17 is called, and the
   frame's results are compared with the C's frame mode (dump kind 13): budget, note count, HEAD's pend and pend_off,
   started, sounded, the 32 outputs, and the whole record in the voice's DDR store after every frame it sounded in.
   Native engine for all frames, digikit's Python runner for the first frames of "presets" (both must agree).
2. **Nothing written outside its buffer.** Every guard gap after each L1 data buffer holds a pattern before the run and
   must hold it after every scenario; the L1 code, the L2 code and the constant tables must be unchanged.
3. **The chip's copy wrapper** (vx_rec_shim + vx_rec_mdma): for go and wait calls, the wrapper writes the same job words
   and channel registers as vx_rec_mdma alone and keeps R4-R15 and I0-I5 but R0-R3 (the core copy's clobbers include
   R0-R3); the job pointer is still in I1 after go (kernel 17 reads it there).

Uses scripts/vox_asm_check.py's recordings and helpers (our own), digikit's emulators (ElekLabs/digikit,
AGPL-3.0-or-later) and dnfw's boot-stream helpers (angellinares/dn2_firmware_explore, AGPL-3.0-or-later). See CREDITS.md.
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import struct
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import vox_engine as E                            # noqa: E402
import vox_tables as VT                           # noqa: E402

H = E._H()
STACK = 0x80820000                                # DDR, past the stores: the harness's I7 for direct calls
TESTBUF = 0x80810000                              # the "track buffer" for direct calls
CANARY = 0xA5A5A5A5


def stock7():
    from dnfw.cli.files import read_image         # noqa: PLC0415
    from dnfw.firmware.load import load           # noqa: PLC0415
    return load(read_image(PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx")).container.find(7).unpack()


def test_memory(spec, variant="emu", with_header=False):
    data = VT.tables()
    extra = [(VT.AREA + VT.TABLES_OFFSET, data)]
    if with_header:
        extra.append((VT.AREA, VT.header(data)))
    s7 = E.section7(stock7(), spec, variant, extra_blocks=extra, check_size=False)
    return s7, H.sharcldr.LoadedMemory.from_stream(s7)


def gaps(lay):
    names = [n for n, _, _ in E.DATA_ITEMS]
    sizes = {n: s for n, s, _ in E.DATA_ITEMS}
    out = []
    for n in names:
        lo = lay[n] + sizes[n]
        hi = lay[names[names.index(n) + 1]] if n != names[-1] else lay["END"]
        out.append((n, lo, hi))
    return out


def per_voice(spec, vi, budget):
    lay, P = spec["layout"], spec["layout"]["P"]
    return {P + 4: vi, P + 8: budget, P + 16: lay["HEAD"] + 12 * vi, P + 24: spec["store"] + spec["store_stride"] * vi,
            P + 72: TESTBUF, P + 104: TESTBUF}


def compare(get, spec, vi, cres, skip, offs, slot_words):
    head_c, outs_c, rec_c = cres
    lay, P = spec["layout"], spec["layout"]["P"]
    hd = lay["HEAD"] + 12 * vi
    store = spec["store"] + spec["store_stride"] * vi
    bad = []
    want = (head_c[3], head_c[5], head_c[8], head_c[9], head_c[10], head_c[11])
    got = (get(P + 8), get(P + 12), get(hd + 4), get(hd + 8), get(P + 112), get(P + 116))
    for name, g, w in zip(("budget", "notes", "pend", "pend_off", "started", "sounded"), got, want):
        if g != w:
            bad.append(f"{name} {g} vs {w}")
    sounded, started = head_c[11], head_c[10]
    if get(hd) != rec_c[offs["done"]] and (sounded or started):
        bad.append(f"HEAD done {get(hd)} vs {rec_c[offs['done']]}")
    for k in range(32):
        if get(TESTBUF + 4 * k) != outs_c[k]:
            bad.append(f"output {k}: {get(TESTBUF + 4 * k):#010x} vs {outs_c[k]:#010x}")
            break
    if sounded or started:
        for k in range(slot_words):
            if k not in skip and get(store + 4 * k) != rec_c[k]:
                bad.append(f"store word {k}: {get(store + 4 * k):#010x} vs {rec_c[k]:#010x}")
                break
    return bad


def check_frames(spec, mem, scen_names, npy, rows, variant="emu"):
    from tools.sharc_dev import sharc_transpile_run as nr   # noqa: PLC0415
    lay = spec["layout"]
    offs, slot_words = H.record_slot_offsets()
    skip = {offs["scan_tab"]}
    for rg in H.asm_word_ranges():
        skip |= set(rg)
    ok = True
    canary_pokes = {a: CANARY for _, lo, hi in gaps(lay) for a in range(lo, hi, 4)}
    code_l1 = bytes.fromhex(spec[f"l1_{variant}"])
    code_l2 = bytes.fromhex(spec[f"l2_{variant}"])          # meas: with the counters' code (not their data)
    consts = {n: (lay[n], s) for n, s, _ in E.DATA_ITEMS if n in ("TAB", "GRID")}
    entry = spec["frame_sw"]
    import vox_engine as _E                          # noqa: PLC0415
    blob = _E.data_blocks(lay)[0][2]
    const_bytes = [blob[at - lay["STATE"]:at - lay["STATE"] + n] for at, n in consts.values()]

    def mem_bytes(get, at, n):
        return b"".join(struct.pack("<I", get(at + 4 * k) or 0) for k in range(n // 4))

    if npy:
        vi, frames = H.frames_input(H.FRAMES_DIR / "presets.vxf")
        cres = H.frames_c(H.FRAMES_DIR / "presets_frames_c.bin")
        first = next(i for i, c in enumerate(cres) if c[0][10])
        last = first + 1 + npy
        run = H.sr.Runner(mem, entry, regs={"MODE1": H.MODE1_RND32, **H.FIXED})
        nbad, steps = 0, []
        for f in range(last + 1):
            budget, fr = frames[f]
            run = run.fresh_call(entry, regs={"R4": lay["P"], "I7": STACK}, return_address=H.RETURN_SW)
            pk = per_voice(spec, vi, budget)
            if f == 0:
                pk.update(canary_pokes)
            for k in range(672):
                pk[E.FRAME_COPY + 4 * k] = struct.unpack_from("<I", fr, 4 * k)[0]
            for at, val in pk.items():
                H._dm_write(run.state, at, 4, H.st.Const(val))
            res = run.run(3_000_000)
            steps.append(res.instructions)

            def get(a):
                v_ = H._dm_read(run.state, a, 4)
                return v_.value if isinstance(v_, H.st.Const) else None
            d = compare(get, spec, vi, cres[f], skip, offs, slot_words)
            nbad += bool(d) or res.final_pc_sw != H.RETURN_SW
        rows.append(f"1 Python runner: presets frames 0..{last} (note start at frame {first}), {nbad} differ; "
                    f"{min(steps)}-{max(steps)} instructions a frame")
        ok &= nbad == 0
    total = 0
    for scen in scen_names:
        vi, frames = H.frames_input(H.FRAMES_DIR / f"{scen}.vxf")
        cres = H.frames_c(H.FRAMES_DIR / f"{scen}_frames_c.bin")
        state = H.sr.make_state(mem, entry, regs={"MODE1": H.MODE1_RND32, **H.FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(H.NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        for at, val in canary_pokes.items():
            core.poke(at, val.to_bytes(4, "little"), 4)
        nbad, first, cnt, t0 = 0, None, {"silent": [], "block": [], "start": []}, time.time()
        for f, (budget, fr) in enumerate(frames):
            for at, val in per_voice(spec, vi, budget).items():
                core.poke(at, val.to_bytes(4, "little"), 4)
            core.poke(E.FRAME_COPY, fr, 4)
            core.fresh_call(entry, H.RETURN_SW)
            core.set_reg(H.st.UREG_CODES["R4"], H.st.Const(lay["P"]))
            core.set_reg(H.st.UREG_CODES["I7"], H.st.Const(STACK))
            n = core.run(3_000_000)
            hc = cres[f][0]
            cnt["start" if hc[10] else ("block" if hc[11] else "silent")].append(n)
            diff = compare(lambda a: core.peek(a, 4), spec, vi, cres[f], skip, offs, slot_words)
            if core.pc() != H.RETURN_SW:
                diff.append(f"stopped at pc {core.pc():#x}")
            if diff:
                nbad += 1
                if first is None:
                    first = (f, diff[:4])
        get = lambda a: core.peek(a, 4)            # noqa: E731
        broken = [n for n, lo, hi in gaps(lay) if any(get(a) != CANARY for a in range(lo, hi, 4))]
        code_ok = (mem_bytes(get, E.L1_CODE_DM, len(code_l1) & ~3) == code_l1[:len(code_l1) & ~3]
                   and mem_bytes(get, E.L2_RANGE[0], len(code_l2) & ~3) == code_l2[:len(code_l2) & ~3])
        tab_ok = all(mem_bytes(get, at, n) == want for (at, n), want in zip(consts.values(), const_bytes))
        rows.append(f"1 native, {scen} (voice {vi}): {len(frames)} frames, {nbad} differ"
                    + (f" (first: frame {first[0]}: {'; '.join(first[1])})" if first else "")
                    + "; instructions a frame: " + ", ".join(f"{k} {min(v)}-{max(v)} (mean {sum(v) / len(v):.0f})"
                                                             for k, v in cnt.items() if v)
                    + f" ({time.time() - t0:.0f} s)")
        rows.append(f"2 {scen}: guard gaps intact: {'yes' if not broken else 'NO: after ' + ', '.join(broken)}; "
                    f"L1 and L2 code unchanged: {'yes' if code_ok else 'NO'}; cosine table and grid unchanged: "
                    f"{'yes' if tab_ok else 'NO'}")
        ok &= nbad == 0 and not broken and code_ok and tab_ok
        total += len(frames)
    rows.append(f"1 total: {total:,} frames")
    return ok


def check_shim(spec, rows, work):
    """The chip wrapper against vx_rec_mdma alone, in the Python runner and the native engine."""
    lay = spec["layout"]
    save = lay["STATE"] + E.STATE["shim"]
    shim = E.shim_source(save)
    mdma = (E.ASM / "vx_rec_mdma.asm").read_text(encoding="utf-8")
    # the wrapper first (so the call enters at CODE_SW), then vx_rec_mdma; vx_rec_mdma alone for the control
    code_w, offs_w = E.assemble_text(H, shim + "\n" + mdma, "shim_test", work)
    code_m, offs_m = E.assemble_text(H, mdma, "mdma_test", work)
    job_dm = lay["JOB"]
    pieces = [(lay["SLOT"], VT.STORE, 900), (VT.STORE + 3600, lay["WIN"], 102)]
    job = H.rec_job(pieces, poll=50)               # wait: the destination's STAT reads 1 (IRQDONE)
    pack = lambda w: b"".join(x.to_bytes(4, "little") for x in w)   # noqa: E731
    regs0 = {f"R{k}": 0x11110000 + k for k in range(16)}
    regs0.update({f"I{k}": 0x2E0000 + 0x100 * k for k in range(6)})
    regs0["I1"] = job_dm + 0x40                    # what kernel 17 holds: P (any pointer), read back after go
    ok = True
    outs = [job_dm + 4 * k for k in range(84)] + [b + o for b in (H.REC_SRC, H.REC_DST) for o in (0, 8, 0x30)]
    for op in (0, 1):
        got = {}
        for name, code in (("wrapper", code_w), ("vx_rec_mdma", code_m)):
            mem = H.image(code, [(H.REC_ALIAS + job_dm, pack(job)), (H.REC_DST + 0x30, (1).to_bytes(4, "little"))])
            s, res = H.call(mem, {**regs0, "R4": job_dm, "R8": op}, H.MODE1_RND32)
            got[name] = (res, {a: H.words(s, a, 1)[0] for a in outs}, None, s)
        res_w, mem_w, _, s_w = got["wrapper"]
        res_m, mem_m, _, _ = got["vx_rec_mdma"]
        kept = []
        for r in [f"R{k}" for k in range(4, 16)] + [f"I{k}" for k in range(6)]:
            v = s_w.uregs.get(H.st.UREG_CODES[r])
            v = v.value if isinstance(v, H.st.Const) else None
            want = {"R4": job_dm, "R8": op}.get(r, regs0.get(r))
            if v != want:
                kept.append(f"{r} {v} vs {want}")
        same = mem_w == mem_m
        native = H.native_call(H.image(code_w, [(H.REC_ALIAS + job_dm, pack(job)),
                                                (H.REC_DST + 0x30, (1).to_bytes(4, "little"))]),
                               {**regs0, "R4": job_dm, "R8": op}, H.MODE1_RND32, {}, outs)
        nat_same = native[2] == "returned" and native[0] == mem_w
        rows.append(f"3 wrapper, {'go' if op == 0 else 'wait'}: returned {res_w.final_pc_sw == H.RETURN_SW}; job words and "
                    f"channel registers as vx_rec_mdma alone: {same}; R4-R15, I0-I5 kept: "
                    f"{'yes' if not kept else 'NO ' + ', '.join(kept)}; native engine agrees: {nat_same}; "
                    f"{res_w.instructions} instructions (vx_rec_mdma alone {res_m.instructions})")
        ok &= res_w.final_pc_sw == H.RETURN_SW and same and not kept and nat_same
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=None)
    ap.add_argument("--python-frames", type=int, default=1)
    ap.add_argument("--scen", default=",".join(H.FRAME_SCEN))
    ap.add_argument("--variant", choices=["emu", "meas"], default="emu",
                    help="emu (core copy, default) or meas (emu + the cycle counters, 2026-12-17)")
    a = ap.parse_args()
    spec = E.load_spec(a.eng)
    out = HERE / f"engchk_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    work = out / "work"
    work.mkdir()
    rows = [f"VOX engine from the image, {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"engine {pathlib.Path(spec['folder']).name}; variant {a.variant} "
            f"({'core copy' if a.variant == 'emu' else 'core copy + cycle counters'}); recordings {H.FRAMES_DIR.name}"]
    t0 = time.time()
    _, mem = test_memory(spec, a.variant)
    ok = check_shim(spec, rows, work)
    ok &= check_frames(spec, mem, [s for s in a.scen.split(",") if s], a.python_frames, rows, a.variant)
    rows.append(f"{'PASS' if ok else 'FAIL'} ({time.time() - t0:.0f} s)")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
