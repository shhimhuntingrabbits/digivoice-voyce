"""VOX's load command (engine/asm/vx_load.asm) in digikit's SHARC runner, through the firmware's own per-frame handler
(stage 5.5, 2026-12-16).

    python -B tools\\vox_cf\\sharc_vox_load.py [--dsp tools\\vox_cf\\dsp_<stamp> | --engine [--eng DIR]] [--skip-all]

--engine (stage 5.5 part 2): the section 7 is the whole DSP half as the build ships it (`vox_engine.section7`, chip
variant: the table path and VOX's engine); every part runs the same.

From the engine-init snapshot (dnfw's Milestone 2 post-init snapshot, cached in tools/sharc_emu/out/ since stage 3),
re-pointed at VOX's section 7 (`vox_dsp.section7`: stock + the table path). Writes a NEW folder
tools/vox_cf/dspload_<stamp>/ with report.txt. Exit 0 = PASS.

**Part 1, the handler to the render call** (dnfw's `scripts/sharc_load_command.py`, run with VOX's addresses): the
handler sw 0x1c9d6b runs on a frame placed where it reads it, and stops at case 3's render call (sw 0x1c9fbc) or at
case 0's code. Cases: a good chunk (in DDR, word 6 = the sequence, R12 = the frame copy 0x25c48c); one checksum bit
off (written, refused); a destination past the area; a destination that wraps; **a destination at the voices'
stores** (refused, nothing written: the stores lie past the area); a render frame (command 3: stock, vx_load not
run); command 5 (case 0's code, as stock).
**Part 2, the render from the copy** (dnfw's, unchanged): two calls of sw 0x1c2712, the second on the copy; every
byte it writes must be the control's but stack words that point into the frame.
**Part 3, every load frame the ColdFire sends** (`vox_tables.load_frames`: 432 chunks of the tables, then the
header), one after another through the handler on the same memory: each accepted (word 6 = its sequence), and at
the end DDR holds vox_data.bin at AREA + 0x1000 and the header at AREA, byte for byte.

Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): the gate functions of sharc_load_command.py and
sharc_waverider_m5.py, imported unchanged (their output folder is pointed at our tree, as tools/vox_cf/frame_census.py
does); digikit (ElekLabs/digikit, AGPL-3.0-or-later): the emulator. See CREDITS.md.
"""
from __future__ import annotations

import argparse
import datetime
import os
import pathlib
import struct
import sys
import time
import types

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
DIGIKIT = PROJECT / "external" / "digikit"
STOCK = PROJECT / "firmware" / "stock" / "Digitone_II_OS1.11.syx"
EMU_OUT = PROJECT / "tools" / "sharc_emu" / "out"
NATIVE = PROJECT / "tools" / "sharc_native" / "shared-core" / "target" / "release" / "sharc_native.dll"

sys.dont_write_bytecode = True
os.environ.setdefault("DNFW_SHARC_NATIVE_LIB", str(NATIVE))
os.environ["DNFW_DIGIKIT_SHARC"] = str(DIGIKIT)
sys.path[:0] = [str(DNFW / "src"), str(DNFW / "scripts"), str(HERE)]
sys.path.append(str(PROJECT / "tools" / "pyvenv_digikit" / "Lib" / "site-packages"))

import vox_dsp as VD                              # noqa: E402
import vox_tables as VT                           # noqa: E402


def setup():
    import importlib
    for name in ("sharc_waverider_render", "sharc_waverider_voice", "sharc_waverider_m3", "sharc_waverider_m4",
                 "sharc_waverider_m5"):
        mod = importlib.import_module(name)
        if hasattr(mod, "OUT"):
            mod.OUT = EMU_OUT
        if hasattr(mod, "IMAGE"):
            mod.IMAGE = STOCK
    import sharc_load_command as LC
    # the gate's dsp names, VOX's values (only these four are read by the functions used here)
    LC.dsp = types.SimpleNamespace(LOAD_SW=VD.VX_LOAD_SW, LOAD_AREA=(VT.AREA, VT.AREA + VT.AREA_BYTES),
                                   LOAD_MAX_WORDS=668, LOAD_ALIAS=VD.WD.LOAD_ALIAS)
    return LC


def chained_handler(LC, prev, frame: bytes, i7: int, seen: dict):
    """The handler on FRAME with memory carried from PREV (its stack pointer from the snapshot, I7) -> runner, stop."""
    g = LC.g
    page = g.m2.word(prev.state, LC.RX_PAGE_WORD) or 0
    r = prev.fresh_call(LC.HANDLER, regs={"I6": i7, "I7": i7 - 16}, return_address=LC.HANDLER_CALLER)
    rx = LC.RX_BASE + (page << 12)
    for k in range(0, len(frame), 4):
        g.m2.poke(r.state, rx + k, struct.unpack_from("<I", frame, k)[0])

    def at_load(runner):
        seen["load"] = seen.get("load", 0) + 1
    res = g.fx.run(r, 20_000_000, g.fixups({VD.VX_LOAD_SW: at_load}), stop_at=(LC.RENDER_CALL, LC.CASE0))
    return r, res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dsp", type=pathlib.Path, default=None)
    ap.add_argument("--skip-all", action="store_true", help="parts 1 and 2 only")
    ap.add_argument("--engine", action="store_true", help="the build's whole DSP half (vox_engine, chip variant)")
    ap.add_argument("--eng", type=pathlib.Path, default=None, help="a tools/vox_cf/eng_<stamp>/ folder (default newest)")
    ap.add_argument("--variant", choices=["chip", "emu", "meas"], default="chip",
                    help="with --engine: which code variant (meas: the measuring build, 2026-12-17)")
    a = ap.parse_args()
    LC = setup()
    g = LC.g
    dk = g.m1.Digikit(DIGIKIT)
    g.fx.bind(str(DIGIKIT / "tools"))
    stock = g.m1.dn2_section7(STOCK)
    if a.engine:
        import vox_engine as VE                   # noqa: PLC0415
        espec = VE.load_spec(a.eng)
        image = g.Image(dk, VE.section7(stock, espec, a.variant))
        what = f"stock + table path + VOX engine ({a.variant} variant) from {pathlib.Path(espec['folder']).name}"
    else:
        spec = VD.load_spec(a.dsp)
        image = g.Image(dk, VD.section7(stock, spec))
        what = f"stock + table path from {(a.dsp or VD.newest()).name}"
    out = HERE / f"dspload_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    rows = [f"VOX load command through the firmware's handler, {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"section 7: {what} (vx_load at sw {VD.VX_LOAD_SW:#x})"]
    results = {}
    t0 = time.time()

    snap, m2mach = g.snapshot_path(dk, stock, out)
    init = g.init_on(snap, m2mach, image)
    i7 = g.m2.word_reg(init, "I7")
    area, area_end = VT.AREA, VT.AREA + VT.AREA_BYTES
    answer = LC.REPLY_BASE + 0x18
    REFUSED = 0x8000
    payload = [(0x01000100 * (i + 1)) & 0xFFFFFFFF for i in range(668)]
    dest = 0x1230
    # a render frame: dnfw's model of the instrument's frame (sharc_waverider_m4.make_frame), the firmware's own init
    # sound on track 0 as FM Tone (type 0), triggered, so the render sounds a voice (dnfw's gate used a frame read from
    # its instrument, which is not in the clone)
    sound, machines = g.m4.init_sound(STOCK)
    live = bytearray(g.m4.make_frame(sound, 0, trig=True, machine_params=machines.get(0)))
    struct.pack_into("<H", live, 0, 3)            # command 3, render: the instrument's frames start 0x0003 (dnfw)
    live = bytes(live)

    def lf(d, sum_delta=0, cmd=4):
        return LC.load_frame(d, payload, sum_delta=sum_delta, cmd=cmd)
    cases = {"load": lf(dest), "bad sum": lf(dest, 1), "out of range": lf(VT.AREA_BYTES - 8),
             "wraps": lf(0xFFFFFFF0), "the voices' stores": lf(VT.STORE - VT.AREA),
             "render frame": live, "command 5": lf(dest, cmd=5)}
    for name, frame in cases.items():
        seen = {}
        r, res = chained_handler(LC, init, frame, i7, seen)
        before = dict(init.state.overlay)
        if res[0] != "stop":
            rows.append(f"1 {name}: stopped early ({res[0]})")
            results[name] = False
            continue
        at = res[1]
        written = {x: v for x, v in r.state.overlay.items() if before.get(x) != v}
        r12 = g.m2.word_reg(r, "R12")
        in_ddr = [LC.word_at(r, area + dest + 4 * i) for i in range(len(payload))] == payload
        nothing = not any(VD.WD.LOAD_ALIAS * 0 + area <= x < area_end + 0x100000 for x in written)
        w6 = LC.word_at(r, answer)
        to_copy = at == LC.RENDER_CALL and r12 == LC.FRAME_COPY
        if name == "load":
            checks = {"vx_load ran": bool(seen), "chunk in DDR": in_ddr, "word 6 = the sequence": w6 == LC.swapped(LC.SEQ),
                      "R12 = the frame copy": to_copy}
        elif name == "bad sum":
            checks = {"chunk written": in_ddr, "word 6 = the refused sequence": w6 == LC.swapped(LC.SEQ) ^ REFUSED,
                      "R12 = the frame copy": to_copy}
        elif name in ("out of range", "wraps", "the voices' stores"):
            checks = {"nothing in DDR": nothing, "word 6 = the refused sequence": w6 == LC.swapped(LC.SEQ) ^ REFUSED,
                      "R12 = the frame copy": to_copy}
        elif name == "render frame":
            checks = {"vx_load did not run": not seen, "nothing in DDR": nothing,
                      "R12 = the receive page (stock)": at == LC.RENDER_CALL and r12 != LC.FRAME_COPY}
        else:
            checks = {"case 0's code": at == LC.CASE0, "vx_load did not run": not seen, "nothing in DDR": nothing}
        rows.append(f"1 {name}: " + ", ".join(f"{k} {'ok' if v else 'FAIL'}" for k, v in checks.items()))
        results[name] = all(checks.values())

    def two(second):
        """dnfw's two_renders, also returning the last runner (final memory, not only what changed)."""
        state, written = init, None
        for frame in (live, second):
            r = LC.render_call(state, frame)
            before = dict(r.state.overlay)
            res = g.fx.run(r, 20_000_000, g.fixups())
            if not (res[0] == "halt" and res[1].pc_sw == g.m4.UNPACK_RETURN):
                return None, None, f"{res[0]}"
            written = {x: v for x, v in r.state.overlay.items() if before.get(x) != v}
            state = r
        return written, state, None
    ref, rref, err = two(live)
    got, rgot, err2 = two(None)
    if err or err2:
        rows.append(f"2 render from the copy: {err or err2}")
        results["render from the copy"] = False
    else:
        diff = sorted({x & ~3 for x in set(ref) | set(got)})
        rx = g.m4.RX_BASE + ((g.m2.word(init.state, g.m4.RX_INDEX) or 0) << 8)
        top = VD.WD.LOAD_ALIAS + i7
        # internal memory is written at its load alias; the measuring build's counters write L2 (0x200e6000..), which
        # is addressed as it is (2026-12-17)
        dm = lambda x: x - VD.WD.LOAD_ALIAS if x >= VD.WD.LOAD_ALIAS else x     # noqa: E731
        differ = [x for x in diff if LC.word_at(rref, dm(x)) != LC.word_at(rgot, dm(x))]
        pointers = [x for x in differ if VD.WD.LOAD_ALIAS + 0x2F0000 <= x < top
                    and LC.word_at(rref, dm(x)) - rx == LC.word_at(rgot, dm(x)) - LC.FRAME_COPY]
        import vox_meas as VM                     # noqa: PLC0415
        counters = [x for x in differ if a.variant == "meas" and VM.MS_DATA <= x < VM.MS_DATA_END]
        rest = [x for x in differ if x not in pointers and x not in counters]
        rows.append(f"2 render from the copy: the control's second call changed {len(ref):,} bytes; of the {len(diff):,} "
                    f"words either call wrote, {len(differ)} end different, {len(pointers)} of them stack words that "
                    f"point into each call's own frame"
                    + (f", {len(counters)} the measuring build's counters' own words (their clock readings; the counters "
                       f"are checked by vox_meas_check.py)" if a.variant == "meas" else "")
                    + f"; {len(rest)} other words differ")
        results["render from the copy"] = not rest and len(ref) > 0
        rows += [f"    {x:#010x}: control {LC.word_at(rref, dm(x)):#010x}, copy {LC.word_at(rgot, dm(x)):#010x}"
                 for x in rest[:20]]

    if not a.skip_all:
        frames = VT.load_frames()
        data = VT.tables()
        r, bad, seen = init, [], {}
        for k, frame in enumerate(frames):
            r, res = chained_handler(LC, r, frame, i7, seen)
            seq = struct.unpack_from("<I", frame, 8)[0]
            if res[0] != "stop" or res[1] != LC.RENDER_CALL or LC.word_at(r, answer) != LC.swapped(seq):
                bad.append(k)
        got_tables = b"".join(struct.pack("<I", LC.word_at(r, area + VT.TABLES_OFFSET + 4 * i))
                              for i in range(len(data) // 4))
        got_head = b"".join(struct.pack("<I", LC.word_at(r, area + 4 * i)) for i in range(VT.HEADER_BYTES // 4))
        checks = {"every frame accepted": not bad and seen.get("load") == len(frames),
                  "DDR holds vox_data.bin": got_tables == data, "the header": got_head == VT.header(data)}
        rows.append(f"3 all {len(frames)} load frames in order: " + ", ".join(
            f"{k} {'ok' if v else 'FAIL'}" for k, v in checks.items()) + (f" (refused or stopped: {bad[:8]})" if bad else ""))
        results["all load frames"] = all(checks.values())

    passed = all(results.values())
    rows.append(f"{'PASS' if passed else 'FAIL'} {sum(results.values())}/{len(results)} ({time.time() - t0:.0f} s)")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
