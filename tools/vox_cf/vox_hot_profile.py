"""Which of VOX's DSP code runs on every voice block (stage 5.5 part 2, re-split, 2026-12-16): the profile that decides
what goes in L1 and what in L2.

    python -B tools\\vox_cf\\vox_hot_profile.py [--eng tools\\vox_cf\\eng_<stamp>] [--groups 24]

Runs kernel 17 from the image's memory (the "emu" section 7, as vox_engine_check.py step 1 and vox_l2_cost.py), one
instruction at a time in digikit's native engine, on stage 5.3's five recorded scenarios, and keeps for every voice
frame (a note start or a sounding block; the same frames vox_l2_cost.py groups by 16) the order in which code ran, as
runs of consecutive instructions (start pc, count). Writes a NEW tools/vox_cf/hotprof_<stamp>/ with
- `trace.json.gz`: the runs per frame and scenario, with the engine's instruction map (pc -> part, label, bytes), so a
  placement can be priced afterwards without re-running (vox_split_plan.py);
- `report.txt`: per part (source file) and per label: bytes, share of voice blocks that run it, instructions a block.

Uses digikit's native engine (ElekLabs/digikit, AGPL-3.0-or-later) through scripts/vox_asm_check.py's helpers. See
CREDITS.md.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import gzip
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import vox_engine as E                            # noqa: E402
import vox_engine_check as C                      # noqa: E402

H = C.H


def instruction_map(spec: dict, work: pathlib.Path) -> dict[int, tuple[str, str, str, int]]:
    """pc (sw) -> (region, part, label, bytes) for every instruction of the L1 (emu) and L2 objects."""
    folder = pathlib.Path(spec["folder"])
    out = {}
    objs = [("L1", folder / "vox_l1_emu.asm", spec["l1_code_dm"] // 2, bytes.fromhex(spec["l1_emu"]),
             E.L1_PARTS + ["vx_loop", "vx_count", "vx_idle", "vx_rec"]),
            ("L2", folder / "vox_l2.asm", spec["l2_code_sw"], bytes.fromhex(spec["l2"]), E.L2_PARTS)]
    for region, path, base, code, parts in objs:
        text = path.read_text(encoding="utf-8")
        offs = sorted(set(_offsets(region, text, work)))
        ends = offs[1:] + [len(code)]
        lines = text.splitlines()
        part_at = _part_starts(lines, parts)
        label, part, idx = "?", parts[0], 0
        for n, line in enumerate(lines):
            if n in part_at:
                part = part_at[n]
            t = line.split("//", 1)[0].strip()
            import re                              # noqa: PLC0415
            m = re.match(r"^([A-Za-z_][\w.]*):", t)
            if m:
                label = m.group(1)
            if t and not t.startswith(".") and not t.endswith(":"):
                if idx < len(offs):
                    pc = base + offs[idx] // 2
                    out[pc] = (region, part, label, ends[idx] - offs[idx])
                idx += 1
    return out


def _offsets(region, text, work):
    """The assembler's own instruction offsets: the engine's saved source assembled again (into WORK)."""
    name = "vox_l1_emu" if region == "L1" else "vox_l2"
    _, offs = E.assemble_text(E._H(), text, name, work)
    return offs


def _part_starts(lines, parts):
    """Line numbers where each part's source begins (its first line is its '// <name>.asm' header)."""
    import re                                      # noqa: PLC0415
    out, want = {}, list(parts)
    for n, line in enumerate(lines):
        if not want:
            break
        m = re.match(r"^//\s*(vx_\w+)\.asm\s+--", line.strip())
        if m and m.group(1) == want[0]:
            out[n] = want.pop(0)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=None)
    ap.add_argument("--groups", type=int, default=24)
    a = ap.parse_args()
    from tools.sharc_dev import sharc_transpile_run as nr   # noqa: PLC0415
    spec = E.load_spec(a.eng)
    lay = spec["layout"]
    out = HERE / f"hotprof_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    (out / "work").mkdir()
    imap = instruction_map(spec, out / "work")
    nxt = {}
    by_region = collections.defaultdict(list)
    for pc, (rg, _, _, nb) in imap.items():
        by_region[rg].append(pc)
    for rg, pcs in by_region.items():
        pcs.sort()
        for p0, p1 in zip(pcs, pcs[1:]):
            nxt[p0] = p1
    _, mem = C.test_memory(spec)
    t0 = time.time()
    scen_out = {}
    for scen in H.FRAME_SCEN:
        vi, frames = H.frames_input(H.FRAMES_DIR / f"{scen}.vxf")
        cres = H.frames_c(H.FRAMES_DIR / f"{scen}_frames_c.bin")
        state = H.sr.make_state(mem, spec["frame_sw"], regs={"MODE1": H.MODE1_RND32, **H.FIXED})
        core = nr.NativeCore(nr.pack_image(mem), str(H.NATIVE))
        nr.to_native(core, state)
        core.set_option(nr.OPT_RUNTIME_DECODE, 1)
        rec = []
        for f, (budget, fr) in enumerate(frames):
            if len(rec) >= 16 * a.groups:
                break
            for at, val in C.per_voice(spec, vi, budget).items():
                core.poke(at, val.to_bytes(4, "little"), 4)
            core.poke(E.FRAME_COPY, fr, 4)
            core.fresh_call(spec["frame_sw"], H.RETURN_SW)
            core.set_reg(H.st.UREG_CODES["R4"], H.st.Const(lay["P"]))
            core.set_reg(H.st.UREG_CODES["I7"], H.st.Const(C.STACK))
            hc = cres[f][0]
            record = bool(hc[10] or hc[11])
            runs, want = [], None
            for _ in range(3_000_000):
                pc = core.pc()
                if pc == H.RETURN_SW:
                    break
                if record:
                    if pc == want:
                        runs[-1][1] += 1
                    else:
                        if pc not in imap:
                            raise SystemExit(f"{scen} frame {f}: pc {pc:#x} not in the instruction map")
                        runs.append([pc, 1])
                    want = nxt.get(pc)
                if core.run(1) != 1:
                    raise SystemExit(f"{scen} frame {f}: stopped at {core.pc():#x}")
            if record:
                rec.append({"frame": f, "kind": "start" if hc[10] else "block", "runs": runs})
        scen_out[scen] = {"voice": vi, "frames": rec}
        print(f"{scen}: {len(rec)} voice frames ({time.time() - t0:.0f} s)", flush=True)
    blob = {"engine": pathlib.Path(spec["folder"]).name, "map": {str(k): v for k, v in imap.items()},
            "scenarios": scen_out}
    with gzip.open(out / "trace.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(blob, fh)
    rows = report(blob)
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows[:80]))
    print(f"report: {out / 'report.txt'}")
    return 0


def expand(runs, imap_sorted_next):
    for pc, n in runs:
        for _ in range(n):
            yield pc
            pc = imap_sorted_next.get(pc, pc)


def report(blob) -> list[str]:
    imap = {int(k): tuple(v) for k, v in blob["map"].items()}
    pcs = sorted(imap)
    nxt = {}
    for rg in ("L1", "L2"):
        r = [p for p in pcs if imap[p][0] == rg]
        nxt.update(zip(r, r[1:]))
    part_bytes = collections.Counter()
    label_bytes = collections.Counter()
    for pc, (rg, part, lab, nb) in imap.items():
        part_bytes[part] += nb
        label_bytes[(part, lab)] += nb
    rows = [f"VOX DSP code profile, {datetime.datetime.now():%Y-%m-%d %H:%M}, engine {blob['engine']}", ""]
    for kind in ("block", "start"):
        frames = [(s, fr) for s, d in blob["scenarios"].items() for fr in d["frames"] if fr["kind"] == kind]
        if not frames:
            continue
        nfr = len(frames)
        touched_part = collections.Counter()
        execs_part = collections.Counter()
        frac_pc = collections.Counter()
        for _, fr in frames:
            seen = set()
            for pc in expand(fr["runs"], nxt):
                execs_part[imap[pc][1]] += 1
                seen.add(pc)
            for pc in seen:
                frac_pc[pc] += 1
            for pc in seen:
                touched_part[imap[pc][1]] += imap[pc][3]
        rows += [f"## {kind} frames: {nfr}", "",
                 "| part | region now | bytes | bytes run a frame (mean) | instructions a frame (mean) | "
                 "bytes run in >=50 % of frames | >=90 % | any |", "|---|---|---:|---:|---:|---:|---:|---:|"]
        for part in sorted(part_bytes, key=lambda p: -execs_part[p]):
            ps = [pc for pc in pcs if imap[pc][1] == part]
            b50 = sum(imap[pc][3] for pc in ps if frac_pc[pc] >= 0.5 * nfr)
            b90 = sum(imap[pc][3] for pc in ps if frac_pc[pc] >= 0.9 * nfr)
            bany = sum(imap[pc][3] for pc in ps if frac_pc[pc] > 0)
            rows.append(f"| {part} | {imap[ps[0]][0]} | {part_bytes[part]:,} | {touched_part[part] / nfr:,.0f} | "
                        f"{execs_part[part] / nfr:,.0f} | {b50:,} | {b90:,} | {bany:,} |")
        rows.append("")
    return rows


if __name__ == "__main__":
    raise SystemExit(main())
