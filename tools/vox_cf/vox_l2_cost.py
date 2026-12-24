"""What running VOX's L2 code may cost (stage 5.5 part 2, 2026-12-16; since the re-split the same day, L2 holds the
record copy, the loop's stubs and every unit the split plan did not put in L1): an instruction-cache estimate with dnfw's
cycle model's own cache and price.

    python -B tools\\vox_cf\\vox_l2_cost.py [--eng tools\\vox_cf\\eng_<stamp>] [--groups 24]

L1 code runs straight from L1; L2 code is fetched through the 16 KB two-way instruction cache (64-byte lines, LRU),
the size the stock start-up sets. dnfw's `dnfw.sharccycles` model touches the cache once a step at the instruction's
byte address (pc x 2) and prices a miss from L2 at 30 cycles (`costs.py` "icache_miss_l2", a guess, not yet fitted to
the instrument); a hit costs nothing. This script does the same, with dnfw's `Cache` class, on the real placement:
kernel 17 is run from the image's memory (as vox_engine_check.py step 1), one instruction at a time in digikit's
native engine, and every fetch from the L2 range is recorded in order.

A 16-voice frame is modelled as 16 consecutive frames of one scenario in which the voice sounds or starts (16 voices
run one after another in vx_loop; no other L2 code runs between them inside the loop). Two bounds:
- **cold**: the cache empty at the start of every 16-voice frame (everything else the DSP runs between frames evicted it):
  an upper bound;
- **warm**: the cache carried from frame to frame (nothing else evicts it): a lower bound.
- **same path** (added with the re-split): all 16 voices take the path of one recorded voice block (as when the 16 voices
  of one track see the same knob words): the cache empty at the frame's start, then 16 times that block's lines: a lower
  bound for that frame. Voice blocks only (no note starts: at most 4 a frame).
The 16-voice loop's own per-voice lines (vx_loop, in L2 since the re-split, a few lines a voice) are not traced (kernel
17 is called directly); they are the same for every voice and stay cached.
Load points = misses x 30 cycles / 666,667 cycles a frame x 100. Writes a NEW tools/vox_cf/l2cost_<stamp>/report.txt.

Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): `dnfw.sharccycles.cache.Cache` and the miss price
from `costs.py`, imported unchanged; digikit (ElekLabs/digikit, AGPL-3.0-or-later): the native engine. See CREDITS.md.
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import vox_engine as E                            # noqa: E402
import vox_engine_check as C                      # noqa: E402

H = C.H
FRAME_CYCLES = 666_667


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=None)
    ap.add_argument("--groups", type=int, default=24, help="16-voice frames per scenario")
    a = ap.parse_args()
    from dnfw.sharccycles.cache import Cache       # noqa: PLC0415
    from dnfw.sharccycles.costs import DEFAULTS    # noqa: PLC0415
    from tools.sharc_dev import sharc_transpile_run as nr   # noqa: PLC0415
    miss_cost = DEFAULTS["icache_miss_l2"].value
    spec = E.load_spec(a.eng)
    lay = spec["layout"]
    _, mem = C.test_memory(spec)
    lo = spec["l2_code_sw"]
    hi = lo + len(bytes.fromhex(spec["l2"])) // 2
    out = HERE / f"l2cost_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    rows = [f"VOX L2 code through the instruction cache, {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"engine {pathlib.Path(spec['folder']).name}; L2 code sw {lo:#x}..{hi:#x}; dnfw Cache 16 KB 2-way 64 B lines LRU; "
            f"miss {miss_cost} cycles (dnfw costs.py icache_miss_l2, '{DEFAULTS['icache_miss_l2'].source}')", "",
            "| scenario | 16-voice frames | L2 instructions a frame (mean) | distinct L2 lines a frame (mean, max) | "
            "misses a frame cold: mean / max | load pts cold: mean / max | misses warm: mean / max | load pts warm: mean / max |"
            " same path: misses mean / max | same path: load pts max |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    worst = {"cold": 0.0, "warm": 0.0, "same": 0.0}
    per_kind = ["", "Per voice block (a voice's own L2 lines; if they all miss, as when the 16 voices' code does not stay "
                "in the cache, 16 such blocks cost the last column):", "",
                "| scenario | frame | voice blocks | L2 instructions (mean) | (max) | L2 lines touched (mean) | (max) | "
                "x 16 voices, load pts |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    t0 = time.time()
    for scen in H.FRAME_SCEN:
        vi, frames = H.frames_input(H.FRAMES_DIR / f"{scen}.vxf")
        cres = H.frames_c(H.FRAMES_DIR / f"{scen}_frames_c.bin")
        state = H.sr.make_state(mem, spec["frame_sw"], regs={"MODE1": H.MODE1_RND32, **H.FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(H.NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        traces, n_l2, kinds = [], [], []
        for f, (budget, fr) in enumerate(frames):
            if len(traces) >= 16 * a.groups:
                break
            for at, val in C.per_voice(spec, vi, budget).items():
                core.poke(at, val.to_bytes(4, "little"), 4)
            core.poke(E.FRAME_COPY, fr, 4)
            core.fresh_call(spec["frame_sw"], H.RETURN_SW)
            core.set_reg(H.st.UREG_CODES["R4"], H.st.Const(lay["P"]))
            core.set_reg(H.st.UREG_CODES["I7"], H.st.Const(C.STACK))
            hc = cres[f][0]
            record = bool(hc[10] or hc[11])
            tr, last, k = [], None, 0
            for _ in range(3_000_000):
                pc = core.pc()
                if pc == H.RETURN_SW:
                    break
                if record and lo <= pc < hi:
                    k += 1
                    line = (pc * 2) // 64
                    if line != last:
                        tr.append(pc * 2)
                        last = line
                if core.run(1) != 1:
                    raise SystemExit(f"{scen} frame {f}: stopped at {core.pc():#x} ({core._halted_reason})")
            if record:
                traces.append(tr)
                n_l2.append(k)
                kinds.append("start" if hc[10] else "block")
        groups = [traces[i:i + 16] for i in range(0, len(traces) - 15, 16)]
        same = []
        for tr, kd in zip(traces, kinds):
            if kd != "block":                     # 16 voices never start notes in one frame (4 a frame at most)
                continue
            c = Cache()
            for _ in range(16):
                for addr in tr:
                    c.access(addr)
            same.append(c.misses)
        cold, warm, lines = [], [], []
        wc = Cache()
        for grp in groups:
            c = Cache()
            m0 = wc.misses
            for tr in grp:
                for addr in tr:
                    c.access(addr)
                    wc.access(addr)
            cold.append(c.misses)
            warm.append(wc.misses - m0)
            lines.append(len({x // 64 for tr in grp for x in tr}))
        pts = lambda m: m * miss_cost / FRAME_CYCLES * 100    # noqa: E731
        for kind in ("block", "start"):
            sel = [(len({x // 64 for x in tr}), n) for tr, n, kd in zip(traces, n_l2, kinds) if kd == kind]
            if sel:
                per_kind.append(f"| {scen} | {kind} | {len(sel)} | {statistics.mean(n for _, n in sel):,.0f} | "
                                f"{max(n for _, n in sel):,} | {statistics.mean(l for l, _ in sel):,.0f} | "
                                f"{max(l for l, _ in sel):,} | {pts(statistics.mean(l for l, _ in sel)) * 16:.2f} |")
        if groups:
            rows.append(f"| {scen} (voice {vi}) | {len(groups)} | {statistics.mean(n_l2) * 16:,.0f} | "
                        f"{statistics.mean(lines):,.0f}, {max(lines):,} | {statistics.mean(cold):,.0f} / {max(cold):,} | "
                        f"{pts(statistics.mean(cold)):.2f} / {pts(max(cold)):.2f} | {statistics.mean(warm):,.0f} / "
                        f"{max(warm):,} | {pts(statistics.mean(warm)):.2f} / {pts(max(warm)):.2f} | "
                        f"{statistics.mean(same):,.0f} / {max(same):,} | {pts(max(same)):.2f} |")
            worst["cold"] = max(worst["cold"], pts(max(cold)))
            worst["warm"] = max(worst["warm"], pts(max(warm[1:] or warm)))
            worst[scen] = (pts(max(cold)), pts(max(warm[1:] or warm)), pts(max(same)))
    rows += per_kind
    rows += ["", "Per scenario, worst 16-voice frame, load points (cold / warm / same path): " + "; ".join(
        f"{k} {v[0]:.2f} / {v[1]:.2f} / {v[2]:.2f}" for k, v in worst.items() if isinstance(v, tuple)),
             f"Worst 16-voice frame: cold +{worst['cold']:.2f} load points, warm (after the first) "
             f"+{worst['warm']:.2f}. The 16 KB cache holds 256 lines; L2 code is {(hi - lo) * 2:,} B "
             f"({(hi - lo) * 2 // 64:,} lines).",
             f"Against the 70 % budget: W3's worst frame est. 70.0 % (kernel 15's load, all code counted as L1) "
             f"-> about {70.0 + worst['warm']:.1f} % (warm) .. {70.0 + worst['cold']:.1f} % (cold), if a miss costs "
             f"{miss_cost} cycles (unmeasured), plus any instructions the placement added (vox_engine_check.py's counts). "
             "The scenarios are single-voice recordings grouped by 16, not the W3 chord "
             "itself; the W3 case's control step takes the same paths (QUAL 5 high notes: 'colour').",
             f"({time.time() - t0:.0f} s)"]
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
