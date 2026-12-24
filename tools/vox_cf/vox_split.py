"""VOX's DSP code split between L1 and L2 by measurement (stage 5.5 part 2, re-split; owner's choice B, 2026-12-16).

The kernels in engine/asm/ are not changed. At link time, vox_engine.py cuts their concatenated source into **units**
(basic blocks: a new unit at every label and after every JUMP or RTS, conditional or not; a hardware loop, from its DO
to its end instruction, is always kept in one unit) and places each unit in L1 or L2 as a **plan** says. Units keep
their source lines unchanged (comments too: `// @DP`, `// @CVT` markers drive the opcode patches), so every instruction
is assembled exactly as before; only branches between the two regions change, to the absolute form (vox_engine.py).

Where a unit could fall through into the next one in source order and that unit is not placed right after it, a
`JUMP <its first label>;` is added (a unit without a label gets one, `vx_sp_<n>:`). Labels and the .COMPRESS /
.NOCOMPRESS mode at each unit's start are kept.

    python -B tools\\vox_cf\\vox_split.py --profile tools\\vox_cf\\hotprof_<stamp> [--l1-budget 20000]

makes a plan from a profile (vox_hot_profile.py's trace.json.gz) and writes a NEW tools/vox_cf/split_<stamp>/ with
plan.json and report.txt: the units sorted by how often a voice block runs them (the worst of the five scenarios),
the hottest into L1 up to the budget, the rest into L2, hot first (in source order), then the ones never run in a
voice block (note start and cold paths). It also prices the plan with dnfw's cache model on the recorded order of
execution (relocated to the plan's addresses), as vox_l2_cost.py does on a real build.

Our own code (Digivoice, AGPL-3.0-or-later). The cache model is dnfw's `dnfw.sharccycles.cache.Cache`
(angellinares/dn2_firmware_explore, AGPL-3.0-or-later), imported unchanged. See CREDITS.md.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime
import gzip
import hashlib
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True

LABEL = re.compile(r"^([A-Za-z_][\w.]*):")
BRANCH_END = re.compile(r"^(?:IF\s+\w+\s+)?(?:JUMP|RTS|RTI)\b", re.IGNORECASE)       # ends a unit after it
UNCOND_END = re.compile(r"^(?:JUMP|RTS|RTI)\b", re.IGNORECASE)                       # no fall-through after it
DO_LOOP = re.compile(r"\bDO\s+([A-Za-z_][\w.]*)\s+UNTIL\b", re.IGNORECASE)


class SplitError(ValueError):
    pass


def parse_part(name: str, text: str) -> list[dict]:
    """One part's source -> its units, in order. Each unit: part, k0 (the part's instruction number of its first
    instruction), n (instructions), lines (source lines, labels included), labels, mode (True = .COMPRESS at its start),
    falls (it can run on into the next unit), globals (the .GLOBAL lines naming its labels are kept apart)."""
    if "/*" in text:
        raise SplitError(f"{name}: block comments are not handled")
    units, cur, k, mode = [], None, 0, None       # every part sets .COMPRESS or .NOCOMPRESS before its code
    pending = []                                  # comment/blank/label lines waiting for the next instruction
    loops = []                                    # [start unit index, end label]
    globals_ = []

    def new_unit():
        nonlocal cur
        cur = {"part": name, "k0": k, "n": 0, "lines": [], "labels": [], "head": [], "mode": mode, "falls": True}
        units.append(cur)

    end_next = True                               # the next instruction starts a unit
    for line in text.splitlines():
        t = line.split("//", 1)[0].strip()
        if not t:
            pending.append(line)
            continue
        if t.startswith("."):
            low = t.lower()
            if low.startswith(".nocompress"):
                mode, end_next = False, True
            elif low.startswith(".compress"):
                mode, end_next = True, True
            elif low.startswith(".global"):
                globals_.append(line)
            elif low.startswith(".section"):
                pass
            else:
                raise SplitError(f"{name}: directive not handled: {line!r}")
            continue
        m = LABEL.match(t)
        body = t[len(m.group(0)):].strip() if m else t
        if m:
            end_next = True
        if not body:                              # a label on its own line
            pending.append(line)
            continue
        if mode is None:
            raise SplitError(f"{name}: code before any .COMPRESS / .NOCOMPRESS")
        if end_next or cur is None:
            new_unit()
            end_next = False
        for p in pending:
            mm = LABEL.match(p.split("//", 1)[0].strip())
            if mm:
                cur["labels"].append(mm.group(1))
        if m:
            cur["labels"].append(m.group(1))
        if cur["n"] == 0:
            cur["head"] = list(cur["labels"])     # the labels on the unit's first instruction (jump targets for it)
        cur["lines"] += pending + [line]
        pending = []
        cur["n"] += 1
        k += 1
        d = DO_LOOP.search(body)
        if d:
            loops.append([len(units) - 1, d.group(1)])
        if BRANCH_END.match(body):
            end_next = True
            cur["falls"] = not UNCOND_END.match(body)
    if units and pending:
        units[-1]["lines"] += pending
    # merge every hardware loop into one unit: from its DO's unit to the unit holding its end label
    where = {lab: i for i, u in enumerate(units) for lab in u["labels"]}
    spans = []
    for i0, lab in loops:
        if lab not in where:
            raise SplitError(f"{name}: loop end {lab} not found")
        spans.append((i0, where[lab]))
    reach = {}
    for a, b in spans:
        reach[a] = max(reach.get(a, a), b)
    merged, i = [], 0
    while i < len(units):
        hi, j = reach.get(i, i), i
        while j <= hi:                            # nested and overlapping loops: grow to cover them all
            hi = max(hi, reach.get(j, j))
            j += 1
        if hi == i:
            merged.append(units[i])
        else:
            u = dict(units[i])
            u["lines"] = [x for j in range(i, hi + 1) for x in units[j]["lines"]]
            u["labels"] = [x for j in range(i, hi + 1) for x in units[j]["labels"]]
            u["n"] = sum(units[j]["n"] for j in range(i, hi + 1))
            u["falls"] = units[hi]["falls"]
            if any(units[j]["mode"] != u["mode"] for j in range(i, hi + 1)):
                raise SplitError(f"{name}: a loop crosses a .COMPRESS change")
            merged.append(u)
        i = hi + 1
    for u in merged:
        u["globals"] = []
    gl = {}
    for g in globals_:
        for lab in re.findall(r"[A-Za-z_][\w.]*", g.split("//", 1)[0].split(None, 1)[1]):
            gl[lab] = f".GLOBAL {lab};"
    for u in merged:
        u["globals"] = [gl[lab] for lab in u["labels"] if lab in gl]
    return merged


def units_of(parts: list[tuple[str, str]]) -> list[dict]:
    out = []
    for name, text in parts:
        us = parse_part(name, text)
        for j, u in enumerate(us):
            u["id"] = f"{name}:{u['k0']}"
            u["src_next"] = f"{name}:{us[j + 1]['k0']}" if j + 1 < len(us) else None
        if us and us[-1]["falls"]:
            raise SplitError(f"{name}: its last instruction can fall through out of the part")
        out += us
    return out


def emit(units: list[dict], order: list[str], header: str, synth: dict[str, str]) -> str:
    """The units ORDER (ids), in that order, as one source: .SECTION once, every .GLOBAL of the labels it holds, each
    unit's mode set when it changes, a JUMP added where a unit fell through in the source and its successor is not next."""
    by = {u["id"]: u for u in units}
    rows = [header, ".SECTION/PM seg_pmco;"]
    for i in order:
        rows += by[i]["globals"]
    mode = None
    for j, i in enumerate(order):
        u = by[i]
        if u["mode"] != mode:
            rows.append(".COMPRESS;" if u["mode"] else ".NOCOMPRESS;")
            mode = u["mode"]
        if i in synth:
            rows.append(f"{synth[i]}:")
        rows += u["lines"]
        nxt = u["src_next"]
        if u["falls"] and nxt is not None and (j + 1 >= len(order) or order[j + 1] != nxt):
            target = by[nxt]["head"][0] if by[nxt]["head"] else synth[nxt]
            rows.append(f"      JUMP {target};                  // vx_split: fall-through to the next unit, placed apart")
    return "\n".join(rows) + "\n"


def synth_labels(units: list[dict], placement: dict[str, list[str]]) -> dict[str, str]:
    """Labels for units that are fall-through targets of a unit placed apart and have none of their own."""
    by = {u["id"]: u for u in units}
    out = {}
    for order in placement.values():
        for j, i in enumerate(order):
            u = by[i]
            nxt = u["src_next"]
            if u["falls"] and nxt is not None and (j + 1 >= len(order) or order[j + 1] != nxt) \
                    and not by[nxt]["head"]:
                out[nxt] = "vx_sp_" + re.sub(r"\W", "_", nxt)
    return out


def fallthrough_jumps(units: list[dict], placement: dict[str, list[str]]) -> list[str]:
    by = {u["id"]: u for u in units}
    out = []
    for order in placement.values():
        for j, i in enumerate(order):
            u = by[i]
            if u["falls"] and u["src_next"] is not None and (j + 1 >= len(order) or order[j + 1] != u["src_next"]):
                out.append(i)
    return out


# -- planning from a profile ---------------------------------------------------------------------------------------

JUMP_CYCLES = 5        # an added unconditional JUMP: 1 issue + 2 (in the BTB) .. 6 (not) cycles (dnfw costs.py), say 5
MISS_CYCLES = 30       # dnfw costs.py icache_miss_l2 ("guess")
FRAME_CYCLES = 666_667
HOT = 0.5              # L2 order: units run in >= HOT of the voice blocks (worst scenario) first, then the pinned
                       # stubs, then units run less often, then units never run in a voice block


class Profile:
    """vox_hot_profile.py's trace, at unit level: for each recorded voice frame, its runs as (part, first instruction
    number, count); per scenario, the share of voice blocks that run each unit and the fall-through counts a block."""

    def __init__(self, trace_path: pathlib.Path, units: list[dict]):
        blob = json.load(gzip.open(trace_path, "rt", encoding="utf-8"))
        self.engine = blob["engine"]
        imap = {int(k): tuple(v) for k, v in blob["map"].items()}
        pcs = sorted(imap)
        ordinal, per_part = {}, collections.defaultdict(list)
        for pc in pcs:
            per_part[imap[pc][1]].append(pc)
        for part, ps in per_part.items():
            for j, pc in enumerate(ps):
                ordinal[pc] = (part, j)
        self.size = {(p, j): imap[pc][3] for pc, (p, j) in ordinal.items()}
        self.units = units
        self.k0s = collections.defaultdict(list)          # part -> sorted unit starts
        self.uid = {}
        for u in units:
            self.k0s[u["part"]].append(u["k0"])
            self.uid[(u["part"], u["k0"])] = u["id"]
        self.frames = {}
        for scen, d in blob["scenarios"].items():
            out = []
            for fr in d["frames"]:
                runs = []
                for pc, n in fr["runs"]:
                    part, o = ordinal[pc]
                    if part in self.k0s:
                        runs.append((part, o, n))
                    else:
                        runs.append((None, pc, n))         # the old build's record copy: not placed by the plan
                out.append((fr["kind"], runs))
            self.frames[scen] = out
        self.heat, self.edges, self.nblocks = {}, {}, {}
        for scen, frs in self.frames.items():
            touch, edge, nb = collections.Counter(), collections.Counter(), 0
            for kind, runs in frs:
                if kind != "block":
                    continue
                nb += 1
                seen = set()
                for piece in self.pieces(runs):
                    if piece[0] is None:
                        continue
                    uid, o, n, entered_by_fall = piece
                    seen.add(uid)
                    if entered_by_fall:
                        edge[entered_by_fall, uid] += 1
                for x in seen:
                    touch[x] += 1
            self.nblocks[scen] = nb
            self.heat[scen] = {k: v / nb for k, v in touch.items()}
            self.edges[scen] = {k: v / nb for k, v in edge.items()}

    def pieces(self, runs):
        """Runs cut at unit starts -> (unit id, first instruction number, count, the unit fallen through from or None)."""
        for part, o, n in runs:
            if part is None:
                yield (None, o, n, None)
                continue
            ks = self.k0s[part]
            i = bisect.bisect_right(ks, o) - 1
            prev = None
            while n > 0:
                k0 = ks[i]
                end = ks[i + 1] if i + 1 < len(ks) else 1 << 30
                take = min(n, end - o)
                uid = self.uid[(part, k0)]
                yield (uid, o, take, prev)
                prev, o, n, i = uid, o + take, n - take, i + 1


def unit_bytes(units, prof: Profile) -> dict[str, int]:
    return {u["id"]: sum(prof.size[(u["part"], u["k0"] + q)] for q in range(u["n"])) for u in units}


def make_plan(units, prof: Profile, nbytes: dict[str, int], budget: int, pinned: dict[str, str], heat_kind: str,
              merge: float):
    """Units joined into groups along fall-through edges run MERGE times a block or more (worst scenario), so a hot path
    is not cut by an added JUMP; groups ranked by heat a byte (HEAT_KIND "max": the worst scenario's share of voice blocks
    that run the unit, "mean": the mean over scenarios); the densest into L1 until the budget (the added JUMPs' 6 B
    counted), the rest into L2 (see HOT). PINNED parts are placed whole. -> {"L1": [ids], "L2": [ids]}"""
    ids = [u["id"] for u in units]
    pos = {i: n for n, i in enumerate(ids)}
    scen = list(prof.heat)
    hmax = {i: max(prof.heat[s].get(i, 0.0) for s in scen) for i in ids}
    hmean = {i: sum(prof.heat[s].get(i, 0.0) for s in scen) / len(scen) for i in ids}
    h = hmax if heat_kind == "max" else hmean
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    emax = collections.Counter()
    for s in scen:
        for e, c in prof.edges[s].items():
            emax[e] = max(emax[e], c)
    for (a, b), c in emax.items():
        if c >= merge and _part(a) not in pinned and _part(b) not in pinned:
            parent[find(a)] = find(b)
    groups = collections.defaultdict(list)
    for i in ids:
        if _part(i) not in pinned:
            groups[find(i)].append(i)
    dens = {g: sum(h[i] * nbytes[i] for i in m) / max(1, sum(nbytes[i] for i in m)) for g, m in groups.items()}
    ranked = sorted(groups, key=lambda g: (-dens[g], min(pos[i] for i in groups[g])))
    l1 = {u["id"] for u in units if pinned.get(u["part"]) == "L1"}
    for g in ranked:
        if dens[g] <= 0:
            break
        trial = l1 | set(groups[g])
        order = [x for x in ids if x in trial]
        cost = sum(nbytes[x] for x in order) + 6 * len(fallthrough_jumps(units, {"L1": order}))
        if cost <= budget:
            l1 = trial
    l1_order = [x for x in ids if x in l1]
    rest = [x for x in ids if x not in l1]
    pin2 = [x for x in rest if pinned.get(_part(x)) == "L2"]
    hot = [x for x in rest if hmax[x] >= HOT and x not in set(pin2)]
    warm = [x for x in rest if 0 < hmax[x] < HOT and x not in set(pin2)]
    cold = [x for x in rest if hmax[x] <= 0 and x not in set(pin2)]
    return {"L1": l1_order, "L2": hot + pin2 + warm + cold}


def _part(uid: str) -> str:
    return uid.rsplit(":", 1)[0]


def price(plan, units, nbytes, prof: Profile, l2_base_byte: int, groups: int = 24):
    """dnfw's cache model on the recorded runs, relocated to the plan's L2 addresses (each unit's instructions in order,
    an added JUMP as 6 B after its unit), and the added JUMPs run. -> (rows, {scenario: (cold max pts, warm max pts,
    jump pts)})"""
    sys.path.insert(0, str(HERE.parents[1] / "external" / "dn2_firmware_explore" / "src"))
    from dnfw.sharccycles.cache import Cache     # noqa: PLC0415
    by = {u["id"]: u for u in units}
    jumps = set(fallthrough_jumps(units, plan))
    start, cum = {}, {}
    at = l2_base_byte
    for i in plan["L2"]:
        u = by[i]
        start[i] = at
        c, acc = [], 0
        for q in range(u["n"]):
            c.append(acc)
            acc += prof.size[(u["part"], u["k0"] + q)]
        cum[i] = c + [acc]
        at += acc + (6 if i in jumps else 0)
    rows, res = [], {}
    for scen, frs in prof.frames.items():
        traces, njump = [], []
        for kind, runs in frs:
            tr, last, nj = [], None, 0
            for uid, o, n, prev in prof.pieces(runs):
                if uid is None:
                    last = None
                    continue
                if prev is not None and prev in jumps:
                    nj += 1
                    if prev in start:                      # the JUMP itself, after its unit in L2
                        a = start[prev] + cum[prev][-1]
                        if a // 64 != last:
                            tr.append(a)
                            last = a // 64
                if uid not in start:
                    last = None
                    continue
                k = o - by[uid]["k0"]
                a0, a1 = start[uid] + cum[uid][k], start[uid] + cum[uid][k + n] - 1
                for line in range(a0 // 64, a1 // 64 + 1):
                    if line != last:
                        tr.append(line * 64)
                        last = line
            traces.append((kind, tr))
            njump.append(nj)
        grp = [traces[i:i + 16] for i in range(0, len(traces) - 15, 16)][:groups]
        jgrp = [sum(njump[i:i + 16]) for i in range(0, len(traces) - 15, 16)][:groups]
        wc = Cache()
        cold, warm, lines = [], [], []
        for g in grp:
            c = Cache()
            m0 = wc.misses
            for _, tr in g:
                for a in tr:
                    c.access(a)
                    wc.access(a)
            cold.append(c.misses)
            warm.append(wc.misses - m0)
            lines.append(len({a // 64 for _, tr in g for a in tr}))
        same = []                                  # 16 voices in step: one voice block's path 16 times, cache empty first
        for kind, tr in traces:
            if kind != "block":
                continue
            c = Cache()
            for _ in range(16):
                for a in tr:
                    c.access(a)
            same.append(c.misses)
        pts = lambda m: m * MISS_CYCLES / FRAME_CYCLES * 100      # noqa: E731
        jp = max(jgrp) * JUMP_CYCLES / FRAME_CYCLES * 100
        per_block = [len({a // 64 for a in tr}) for k, tr in traces if k == "block"]
        w = max(warm[1:] or warm)
        rows.append(f"| {scen} | {sum(per_block) / max(1, len(per_block)):.0f} / {max(per_block, default=0)} | "
                    f"{max(lines)} | {sum(cold) / len(cold):.0f} / {max(cold)} | {pts(max(cold)):.2f} | "
                    f"{sum(warm[1:]) / max(1, len(warm) - 1):.0f} / {w} | {pts(w):.2f} | {max(jgrp) / 16:.1f} | "
                    f"{jp:.2f} | {pts(max(same)):.2f} |")
        res[scen] = (pts(max(cold)), pts(w), jp, pts(max(same)))
    return rows, res


def objective(res: dict) -> tuple:
    """The worst scenario but note starts (the worse of cold misses and voices in step, + added JUMPs), then note starts."""
    held = max(max(c, sm) + j for s, (c, w, j, sm) in res.items() if s != "starts")
    return (round(held, 3), round(max(res["starts"][0], res["starts"][3]) + res["starts"][2], 3))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", type=pathlib.Path, required=True)
    ap.add_argument("--l1-budget", type=int, default=20_000)
    ap.add_argument("--heat", default="max,mean", help="heat kinds to try")
    ap.add_argument("--merge", default="0.05,0.2,0.5,1.0,1e9", help="fall-through merge thresholds to try")
    a = ap.parse_args()
    import vox_engine as E                        # noqa: PLC0415
    parts = E.split_parts_text()
    units = units_of(parts)
    prof = Profile(a.profile / "trace.json.gz", units)
    nbytes = unit_bytes(units, prof)
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M%S")
    out = HERE / f"split_{stamp}"
    out.mkdir()
    head = ["| scenario | L2 lines a voice block (mean / max) | lines a 16-voice frame (max) | misses cold (mean / max) |"
            " load pts cold (max) | misses warm (mean / max) | load pts warm (max) | added JUMPs run a voice block (worst"
            " frame) | their load pts | 16 voices in step: load pts (max) |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    tried, best = [], None
    for hk in a.heat.split(","):
        for mg in (float(x) for x in a.merge.split(",")):
            plan = make_plan(units, prof, nbytes, a.l1_budget, E.SPLIT_PINNED, hk, mg)
            rows_p, res = price(plan, units, nbytes, prof, E.L2_RANGE[0] + E.REC_SLOT)
            obj = objective(res)
            tried.append((hk, mg, plan, rows_p, res, obj))
            print(f"heat {hk}, merge {mg}: objective {obj}", flush=True)
            if best is None or obj < best[5]:
                best = tried[-1]
    hk, mg, plan, rows_p, res, obj = best
    jumps = fallthrough_jumps(units, plan)
    l1b = sum(nbytes[i] for i in plan["L1"]) + 6 * sum(1 for j in jumps if j in set(plan["L1"]))
    l2b = sum(nbytes[i] for i in plan["L2"]) + 6 * sum(1 for j in jumps if j in set(plan["L2"]))
    src_hash = hashlib.sha256("".join(t for n, t in parts if n not in E.SPLIT_PINNED).encode()).hexdigest()
    plan_doc = {"what": "VOX DSP code placement, units by id (part:first instruction number)",
                "profile": a.profile.name, "engine_profiled": prof.engine, "l1_budget": a.l1_budget, "heat": hk,
                "merge": mg, "kernel_sources_sha256": src_hash, "L1": plan["L1"], "L2": plan["L2"]}
    (out / "plan.json").write_text(json.dumps(plan_doc, indent=0) + "\n", encoding="utf-8")
    per_part = collections.defaultdict(lambda: [0, 0])
    for r in ("L1", "L2"):
        for i in plan[r]:
            per_part[_part(i)][0 if r == "L1" else 1] += nbytes[i]
    rows = [f"VOX code split plan, {datetime.datetime.now():%Y-%m-%d %H:%M}, profile {a.profile.name} "
            f"(engine {prof.engine})",
            f"chosen: heat {hk}, merge {mg} (objective: worst scenario but note starts, cold misses + added JUMPs, "
            f"in load points; then note starts): {obj}",
            f"units {len(units)}; L1 {len(plan['L1'])} units, {l1b:,} B (budget {a.l1_budget:,}); L2 {len(plan['L2'])} "
            f"units, {l2b:,} B; fall-through JUMPs added: {len(jumps)}",
            "", "| part | bytes in L1 | bytes in L2 |", "|---|---:|---:|"]
    rows += [f"| {p} | {v[0]:,} | {v[1]:,} |" for p, v in per_part.items()]
    rows += ["", "Priced on the recorded runs (dnfw Cache 16 KB 2-way LRU, 64 B lines, 30-cycle miss; an added JUMP 5 "
                 "cycles; 16 frames of one scenario = one 16-voice frame; model addresses, not a build):", ""]
    rows += head + rows_p
    rows += ["", "All tried:", "", "| heat | merge | objective | " + " | ".join(f"{s} cold/warm/jumps/in step" for s in res)
             + " |", "|---|---:|---|" + "---|" * len(res)]
    for hk_, mg_, _, _, res_, obj_ in tried:
        rows.append(f"| {hk_} | {mg_:g} | {obj_} | " + " | ".join(f"{c:.2f}/{w:.2f}/{j:.2f}/{sm:.2f}"
                                                                 for c, w, j, sm in res_.values())
                    + " |")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"plan: {out / 'plan.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
