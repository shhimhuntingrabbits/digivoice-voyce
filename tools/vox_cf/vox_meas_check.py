"""The measuring build's counters, checked in digikit's SHARC runner (step 2 of docs/vox_next_step_plan_261216.md,
2026-12-17). The gate that says the counters measure what they say and change nothing else.

    python -B tools\\vox_cf\\vox_meas_check.py [--eng tools\\vox_cf\\eng_<stamp>] [--frames 70]

Two engines run the firmware's own per-block routine (sw 0x1c2712, as tools/vox_cf/sharc_vox_engine.py does) on the
same frames: section 7 with VOX's "emu" variant (the third hardware run's code: core record copy) and with the "meas"
variant (the same code with 22 calls and jumps pointed at the counters' stubs). Both step one instruction at a time
(dnfw's `sharc_native.Engine.run` loop, adapted: it also records the trace and feeds the clock).

**The fed clock.** digikit's emulator has no cycle clock. Before every instruction this gate writes EMUCLK = the number
of instructions executed so far that are NOT the counters' own (their code is sw 0xbf0000 onwards), in both engines.
So every EMUCLK read of the stock firmware sees the same value in both runs, and the counters' figures in the emulator
are VOX's own instruction counts with the counters' cost left out (on the chip, the "null" segment measures that cost
and the reader subtracts it).

| step | must hold |
|---|---|
| A frames | the "starts" scenario (voice 7, 4 note starts in 70 frames) with the tables' header: (1) the meas run's trace with the counters' instructions removed = the emu run's trace, block by block; (2) at every return from the counters' code to VOX's, all 128 registers but EMUCLK/EMUCLK2 equal the emu run's at the same place; (3) after every block, all 16 track buffers, reply words 0-5 of both pages and VOX's whole L1 data area equal the emu run's; (4) the counters' data (state, 24 records, 8-press ring, SNAP) equals a Python twin of their code fed by the meas trace, word for word, after every block; (5) the 24 records equal the same twin fed by the EMU trace (marks placed at the emu run's site instructions): the counters measure exactly the code between their sites; (6) reply word 6: the emu value until the gate opens, then the twin's tagged halves, both pages; the halves decode back to SNAP |
| B no tables | 6 blocks without the header: traces and registers as A (1)(2), the publisher runs (block count), word 6 untouched, magic count 0 |
| C cost | the counters' own instructions a mark, a press and a publish (for the reader's null correction and the sheet) |

The engine-init snapshot starts with STKYX's SSEM bit (24, "status stack empty") clear although the emulator's status
stack is empty; the counters' PUSH STS / POP STS make the emulator set it. On the chip a push and a pop leave the
stack, and so the flag, as they were. This gate sets SSEM in both engines before the first block, so every register
is still compared strictly.

Set-up pokes (meas run only, at the first block): block count 32768 - 40 (a SNAP at the 40th block), magic count
MAGIC_GATE - 45 (word 6 opens at the 45th block), press count 6 (the ring wraps), SNAP sequence 63 (the tag's 6-bit
sequence wraps to 0); at the 60th block the half index is set to HALVES - 3 (the halves wrap).

Writes a NEW folder tools/vox_cf/measchk_<stamp>/ with report.txt. Exit 0 = PASS.

Uses dnfw (angellinares/dn2_firmware_explore, AGPL-3.0-or-later): sharc_waverider_m5/m4 set-up and block call, and
its native Engine's stepping loop (scripts/sharc_native.py), adapted here; digikit (ElekLabs/digikit,
AGPL-3.0-or-later): the emulator. See CREDITS.md.
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import sys
import time
import types

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import sharc_vox_engine as SVE                    # noqa: E402  (sets up dnfw's and digikit's paths)
import vox_engine as E                            # noqa: E402
import vox_meas as VM                             # noqa: E402
import vox_tables as VT                           # noqa: E402

H = E._H()
M32 = 0xFFFFFFFF
EMUCLK_CODE, EMUCLK2_CODE = 105, 106
REG_CODES = [c for c in range(128) if c not in (EMUCLK_CODE, EMUCLK2_CODE)]
STKYX_CODE, SSEM = 120, 1 << 24                   # STKYX bit 24: the status stack is empty


# -- the Python twin of the counters' code (tools/vox_cf/vox_meas.py ms_source), word for word -----------------------

class Twin:
    """The counters' data as the DSP keeps it. `mark(k, t)`, `press(read)`, `publish(read)` follow the assembly line
    by line; read(addr) gives a DSP word (the frame, P, HEAD, the overrun count, the tables' header)."""

    def __init__(self, pokes: dict[str, int] | None = None, rings: bool = True):
        self.rings = rings                         # False: records only (the twin fed by the emu run)
        self.st = {n: 0 for n in VM.STATE_NAMES}
        self.rec = [[0] * VM.REC_WORDS for _ in range(VM.N)]
        self.ring = [[0] * VM.RING_WORDS for _ in range(VM.RING)]
        self.snap = [0] * VM.SNAP_WORDS
        self.word6 = None                          # the last value published, or None
        for n, v in (pokes or {}).items():
            self.st[n] = v

    def mark(self, k: int, t: int) -> int:
        s = self.st
        d = (t - s["last"]) & M32
        s["last"] = t
        prev = s["cur"] // (4 * VM.REC_WORDS)
        s["cur"] = 4 * VM.REC_WORDS * k
        if k == VM.K["loop"]:
            s["t_entry"] = t
        r = self.rec[prev]
        r[0] = (r[0] + d) & M32
        r[1] = (r[1] + 1) & M32
        r[2] = max(r[2], d)
        r[3] = (r[3] + d) & M32
        if self.rings and prev in (VM.K["start"], VM.K["start_copy"]):
            slot = (s["press_ptr"] - VM.RING_AT) // (4 * VM.RING_WORDS)
            j = 2 if prev == VM.K["start"] else 3
            self.ring[slot][j] = (self.ring[slot][j] + d) & M32
        return prev

    @staticmethod
    def rd16(read, off: int) -> int:
        a = E.FRAME_COPY + off
        w = read(a & ~3)
        return (w >> 16 if a & 2 else w) & 0xFFFF

    def press(self, read, i_over: int, p: int):
        s = self.st
        s["presses"] = (s["presses"] + 1) & M32
        slot = s["presses"] & (VM.RING - 1)
        s["press_ptr"] = VM.RING_AT + 4 * VM.RING_WORDS * slot
        v = read(p + 4)
        s["last_voice"] = v
        w = [0] * VM.RING_WORDS
        w[0] = s["presses"]
        note = self.rd16(read, VM.NOTE_AT + 2 * v) & 0xFF00
        vel = (self.rd16(read, VM.VEL_AT + 2 * v) & 0xFF00) << 8
        w[1] = (note | v | vel | VM.WATCH << 24) & M32
        w[7] = read(i_over)
        w[9] = s["blocks"]
        base = VM.SLOT_STRIDE * v + VM.SLOT_AT
        w[10] = self.rd16(read, base) | self.rd16(read, base + 2) << 16
        w[11] = self.rd16(read, base + 4) | self.rd16(read, base + 6) << 16
        self.ring[slot] = w

    def publish(self, read, i_over: int, head: int, magic_at: int, magic: int):
        s = self.st
        s["blocks"] = (s["blocks"] + 1) & M32
        loopc = (s["last"] - s["t_entry"]) & M32
        s["loopc"] = loopc
        intv = (s["t_entry"] - s["t_prev"]) & M32
        s["t_prev"] = s["t_entry"]
        s["intv"] = intv
        s["loop_sum"] = (s["loop_sum"] + loopc) & M32
        s["loop_max"] = max(s["loop_max"], loopc)
        s["int_max"] = max(s["int_max"], intv)
        if intv >= VM.LATE_LIMIT:
            s["late"] = (s["late"] + 1) & M32
        for r in self.rec:
            r[4] = max(r[4], r[3])
            r[3] = 0
        for w in self.ring:
            left = w[1] >> 24
            if not left:
                continue
            if left == VM.WATCH:
                w[4] = loopc
            w[5] = max(w[5], loopc)
            w[6] = max(w[6], intv)
            w[1] = (w[1] - (1 << 24)) & M32
            if not w[1] >> 24:
                w[8] = read(i_over)
        b = s["blocks"]
        if not b & (VM.WINDOW - 1):
            if not b & (VM.WINDOW * VM.SNAP_WINDOWS - 1):
                s["seq"] = (s["seq"] + 1) & M32
                hd = [VM.MAGIC, s["seq"], b, VM.WINDOW, read(i_over), s["presses"], s["loop_sum"], s["loop_max"],
                      s["int_max"], s["late"]]
                segs = []
                for r in self.rec:
                    segs += [r[0], r[1], r[2], r[4]]
                ring = [x for w in self.ring for x in w]
                v, sounding = s["last_voice"], 0
                for vv in range(16):
                    if read(head + 12 * vv) == 0:
                        v, sounding = vv, 0x100
                        break
                kw = [self.rd16(read, VM.MACHINE_AT + 2 * v) << 16 | v | sounding,
                      self.rd16(read, VM.NOTE_AT + 2 * v) | self.rd16(read, VM.VEL_AT + 2 * v) << 16]
                base = VM.SLOT_STRIDE * v + VM.SLOT_AT
                for j in range(20):
                    kw.append(self.rd16(read, base + 4 * j) | self.rd16(read, base + 4 * j + 2) << 16)
                self.snap = hd + segs + ring + kw
                s["pubi"] = 0
            for r in self.rec:
                r[0] = r[1] = r[2] = r[4] = 0
            for n in ("loop_sum", "loop_max", "int_max", "late"):
                s[n] = 0
        if read(magic_at) != magic:
            s["magic_n"] = 0
            return
        if s["magic_n"] < VM.MAGIC_GATE:
            s["magic_n"] += 1
            return
        if not s["seq"]:
            return
        i = s["pubi"]
        word = self.snap[i >> 1]
        half = (word >> 16 if i & 1 else word) & 0xFFFF
        tag = 0x8000 | (s["seq"] & 0x3F) << 9 | i
        self.word6 = (half << 16 | tag) & M32
        s["pubi"] = i + 1 if i + 1 < VM.HALVES else 0

    def words(self) -> dict[int, int]:
        out = {VM.ST[n]: v & M32 for n, v in self.st.items()}
        for k, r in enumerate(self.rec):
            for j, x in enumerate(r):
                out[VM.RECORDS + 4 * (VM.REC_WORDS * k + j)] = x & M32
        for k, w in enumerate(self.ring):
            for j, x in enumerate(w):
                out[VM.RING_AT + 4 * (VM.RING_WORDS * k + j)] = x & M32
        for j, x in enumerate(self.snap):
            out[VM.SNAP_AT + 4 * j] = x & M32
        return out


# -- stepping (dnfw's sharc_native.Engine.run, adapted: trace, fed clock, register snapshots) ------------------------

def run_block(eng, frame: bytes, stop_at: int, ms_lo: int, ms_hi: int, clock: list[int], on_ms=None, at_site=None,
              sites: frozenset = frozenset(), max_steps: int = 8_000_000):
    """One block call to STOP_AT. Before every instruction EMUCLK = clock[0] (instructions outside [MS_LO, MS_HI)
    so far). -> (ok, trace of non-MS pcs, regs at every MS -> VOX return (meas) or after every site (emu), the MS pcs
    executed, in order with their position)."""
    eng.block_call(frame)
    lib, handle, kind = eng.core._lib, eng.core._handle, eng.kind
    get_pc, step, set_reg = lib.sharc_native_get_pc, lib.sharc_native_step, lib.sharc_native_set_reg
    trace, regs, ms = [], [], []
    prev_ms, prev_site = False, False
    for _ in range(max_steps):
        pc = get_pc(handle)
        if pc == stop_at:
            return True, trace, regs, ms
        in_ms = ms_lo <= pc < ms_hi
        if (prev_ms and not in_ms) or prev_site:
            regs.append((len(trace), pc, [eng.native_reg(c) for c in REG_CODES]))
        prev_ms, prev_site = in_ms, pc in sites
        set_reg(handle, EMUCLK_CODE, 1, clock[0] & M32, M32)
        if in_ms:
            ms.append((len(trace), pc))
            if on_ms:
                on_ms(pc)
        else:
            trace.append(pc)
            clock[0] += 1
        try:
            pre = kind[pc]
        except KeyError:
            pre = kind[pc] = eng.classify(pc)
        post = pre(eng) if pre else None
        if step(handle, 1) != 1:
            return False, trace, regs, ms
        if post:
            post()
    return False, trace, regs, ms


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eng", type=pathlib.Path, default=None)
    ap.add_argument("--frames", type=int, default=70)
    a = ap.parse_args()
    g = SVE.setup()
    m2, m4 = g.m2, g.m4
    spec = E.load_spec(a.eng)
    if "meas" not in spec:
        raise SystemExit("this engine build has no meas variant")
    ms_spec = spec["meas"]
    if ms_spec["sha256"] != VM.source_sha256():
        raise SystemExit("tools/vox_cf/vox_meas.py changed since this engine was built: rebuild it")
    lay, P = spec["layout"], spec["layout"]["P"]
    S = lambda k: lay["STATE"] + spec["state"][k]           # noqa: E731
    dk = g.m1.Digikit(SVE.DIGIKIT)
    g.fx.bind(str(SVE.DIGIKIT / "tools"))
    import sharc_native                            # noqa: PLC0415
    from dnfw import sharcemu                      # noqa: PLC0415
    stock = g.m1.dn2_section7(SVE.STOCK)
    data = VT.tables()
    tables = [(VT.AREA + VT.TABLES_OFFSET, data)]
    imgs = {}
    for v in ("emu", "meas"):
        for hdr in (True, False):
            extra = tables + ([(VT.AREA, VT.header(data))] if hdr else [])
            imgs[v, hdr] = g.Image(dk, E.section7(stock, spec, v, extra_blocks=extra, check_size=False))
    out = HERE / f"measchk_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    snap, m2mach = g.snapshot_path(dk, stock, out)

    def engine(image):
        init = g.init_on(snap, m2mach, image)
        return sharc_native.Engine(sharcemu.native_library(), image.memory, init)

    n_ms = ms_spec["ms_bytes"] // 6
    ms_lo, ms_hi = VM.MS_SW, VM.MS_SW + 3 * n_ms
    stub_k = {VM.stub_sw(k): k for k in range(VM.N)}
    after_clk, press_sw, pub_sw = ms_spec["after_emuclk_sw"], ms_spec["press_sw"], ms_spec["pub_sw"]
    site_k = {sw: VM.K[seg] for seg, sw in ms_spec["site_sw"].items()}
    sites = frozenset(site_k)
    i_over = S("i_over")
    reply = E.REPLY
    rows = [f"VOX measuring build: the counters in digikit's SHARC runner, {datetime.datetime.now():%Y-%m-%d %H:%M}",
            f"engine {pathlib.Path(spec['folder']).name} (variants emu and meas, vox_meas v{VM.VERSION} "
            f"{ms_spec['sha256'][:12]}); recordings {H.FRAMES_DIR.name}; counters' code sw {ms_lo:#x}..{ms_hi:#x} "
            f"({n_ms} instructions)"]
    results = {}
    t0 = time.time()
    data_lo, data_hi = lay["STATE"], lay["END"]
    tb_reg = g.V.TRACK_BUFFERS

    def words(eng, lo, hi):
        return [eng.native_word(x) for x in range(lo, hi, 4)]

    def block_view(eng):
        ptr = [eng.native_word(tb_reg + 4 * t) or 0 for t in range(16)]
        bufs = [words(eng, p, p + 128) for p in ptr]
        rep = [words(eng, r, r + 0x18) for r in reply]
        return bufs, rep, words(eng, data_lo, data_hi)

    def emu_marks(trace, clock0):
        """The marks the counters would make on the emu run: at each site instruction (t = its position + 1)."""
        out_ = []
        for i, pc in enumerate(trace):
            k = site_k.get(pc)
            if k is None:
                continue
            t = clock0 + i + 1
            if k == VM.K["publish"]:                # the publisher runs between mark 22 and mark 23
                out_ += [(VM.K["publish"], t), ("pub", t), (VM.K["null"], t), (VM.K["outside"], t)]
            else:
                out_.append((k, t))
        return out_

    def run_pair(scen, n, hdr, pokes, late_pokes):
        vi, frames = H.frames_input(H.FRAMES_DIR / f"{scen}.vxf")
        e_emu, e_meas = engine(imgs["emu", hdr]), engine(imgs["meas", hdr])
        for e in (e_emu, e_meas):                  # SSEM: the status stack is empty (see the docstring)
            e.set_reg(STKYX_CODE, (e.native_reg(STKYX_CODE) or 0) | SSEM)
        clk_emu, clk_meas = [0], [0]
        twin = Twin(pokes)
        twin_emu = Twin(pokes, rings=False)
        for name, v in pokes.items():
            e_meas.poke(VM.ST[name], v)
        bad = {k: [] for k in ("trace", "regs", "view", "twin", "twin_emu", "word6", "clock", "run")}
        cost = {"mark": [], "press": [], "pub": []}
        w6_emu0 = None
        halves_seen, published, presses = {}, 0, 0
        for f in range(n):
            budget, fr = frames[f]
            for e in (e_emu, e_meas):
                e.poke(S("budget"), budget)
            for name, v in late_pokes.get(f, {}).items():
                e_meas.poke(VM.ST[name], v)
                twin.st[name] = v
            c_emu0, c_meas0 = clk_emu[0], clk_meas[0]
            ok1, tr1, rg1, _ = run_block(e_emu, fr, m4.UNPACK_RETURN, ms_lo, ms_hi, clk_emu, sites=sites)
            events = []                            # (kind, payload) in the meas run's order

            def on_ms(pc, ev=events, e=e_meas):
                if pc == after_clk:
                    ev.append(("clk", e.native_reg(8)))
                elif pc in stub_k:
                    ev.append(("stub", stub_k[pc]))
                elif pc == press_sw:
                    ev.append(("press", (e.native_word(P + 4), e.native_word(i_over))))
                elif pc == pub_sw:
                    ev.append(("pub", None))
            ok2, tr2, rg2, ms = run_block(e_meas, fr, m4.UNPACK_RETURN, ms_lo, ms_hi, clk_meas, on_ms=on_ms)
            if not (ok1 and ok2):
                bad["run"].append(f"block {f}: emu {ok1}, meas {ok2}")
                break
            if tr1 != tr2:
                j = next((i for i, (x, y) in enumerate(zip(tr1, tr2)) if x != y), min(len(tr1), len(tr2)))
                bad["trace"].append(f"block {f}: first difference at instruction {j} of {len(tr1)}/{len(tr2)}")
            if [(i, r) for i, _, r in rg1] != [(i, r) for i, _, r in rg2]:
                for (i1, p1, r1), (i2, p2, r2) in zip(rg1, rg2):
                    if (i1, r1) != (i2, r2):
                        diff = [f"code {c}: {x} vs {y}" for c, x, y in zip(REG_CODES, r1, r2) if x != y][:4]
                        bad["regs"].append(f"block {f}: at pc {p2:#x} (instr {i2}): {'; '.join(diff) or 'position'}")
                        break
                else:
                    bad["regs"].append(f"block {f}: {len(rg1)} vs {len(rg2)} returns")
            v1, v2 = block_view(e_emu), block_view(e_meas)
            if v1[0] != v2[0]:
                bad["view"].append(f"block {f}: a track buffer differs")
            if [r[:6] for r in v1[1]] != [r[:6] for r in v2[1]]:
                bad["view"].append(f"block {f}: reply words 0-5 differ")
            if v1[2] != v2[2]:
                j = next(i for i, (x, y) in enumerate(zip(v1[2], v2[2])) if x != y)
                bad["view"].append(f"block {f}: VOX L1 data differs at {data_lo + 4 * j:#x}")
            # the twin, fed by the meas run's events
            read = e_meas.native_word
            pend_k = None
            for kind_, val in events:
                if kind_ == "stub":
                    pend_k = val
                elif kind_ == "clk":
                    if pend_k is None:
                        bad["twin"].append(f"block {f}: a clock read with no stub")
                        break
                    twin.mark(pend_k, val)
                    pend_k = None
                elif kind_ == "press":
                    at_press = {P + 4: val[0], i_over: val[1]}      # as they were when the note started
                    twin.press(lambda x, m=at_press: m[x] if x in m else read(x), i_over, P)
                    presses += 1
                elif kind_ == "pub":
                    twin.publish(read, i_over, lay["HEAD"], VT.AREA, VT.MAGIC)
            # the clock: every mark's read = the non-MS instructions before it
            clks = [v for k_, v in events if k_ == "clk"]
            if any(not (c_meas0 <= c <= clk_meas[0]) for c in clks) or clk_meas[0] - c_meas0 != len(tr2):
                bad["clock"].append(f"block {f}: clock reads outside the block's count")
            # the twin fed by the emu trace (records only)
            for k_, t in emu_marks(tr1, c_emu0):
                if k_ != "pub":
                    twin_emu.mark(k_, t)
                    continue
                # the publisher's record bookkeeping (no memory reads needed for the records)
                for r in twin_emu.rec:
                    r[4] = max(r[4], r[3])
                    r[3] = 0
                twin_emu.st["blocks"] += 1
                if not twin_emu.st["blocks"] & (VM.WINDOW - 1):
                    for r in twin_emu.rec:
                        r[0] = r[1] = r[2] = r[4] = 0
            want = twin.words()
            got = {x: e_meas.native_word(x) for x in want}
            if got != want:
                x = next(x for x in sorted(want) if got[x] != want[x])
                bad["twin"].append(f"block {f}: word {x:#x}: DSP {got[x]} vs twin {want[x]}")
            recs_dsp = [[got[VM.RECORDS + 4 * (VM.REC_WORDS * k + j)] for j in range(5)] for k in range(VM.N)]
            recs_emu = [r[:5] for r in twin_emu.rec]
            if recs_dsp != recs_emu:
                k = next(k for k in range(VM.N) if recs_dsp[k] != recs_emu[k])
                bad["twin_emu"].append(f"block {f}: segment {VM.SEGMENTS[k][0]}: DSP {recs_dsp[k]} vs emu {recs_emu[k]}")
            # reply word 6
            w6 = [e_meas.native_word(r + VM.WORD6) for r in reply]
            w6e = [e_emu.native_word(r + VM.WORD6) for r in reply]
            if w6_emu0 is None:
                w6_emu0 = w6e
            want6 = [twin.word6] * 2 if twin.word6 is not None else w6e
            if w6 != want6:
                bad["word6"].append(f"block {f}: {[hex(x or 0) for x in w6]} vs {[hex(x or 0) for x in want6]}")
            if twin.word6 is not None:
                word_cf = ((w6[0] & 0xFFFF) << 16) | (w6[0] >> 16)          # what the ColdFire reads
                got_h = VM.decode_half(word_cf)
                if got_h is None:
                    bad["word6"].append(f"block {f}: the ColdFire's word {word_cf:#010x} does not decode")
                else:
                    seq, i, half = got_h
                    want_word = twin.snap[i >> 1]
                    if half != ((want_word >> 16 if i & 1 else want_word) & 0xFFFF) or seq != twin.st["seq"] & 0x3F:
                        bad["word6"].append(f"block {f}: half {i} of seq {seq} wrong")
                    halves_seen[i] = half
                    published += 1
            # cost: MS instructions per kind of excursion
            runs, cur = [], None
            for pos, pc in ms:
                if cur and cur[0] == pos:
                    cur[1].append(pc)
                else:
                    cur = [pos, [pc]]
                    runs.append(cur)
            for _, pcs in runs:
                key = "pub" if pub_sw in pcs else ("press" if press_sw in pcs else "mark")
                cost[key].append(len(pcs))
        return {"bad": bad, "cost": cost, "twin": twin, "published": published, "halves": halves_seen,
                "presses": presses, "blocks": f + 1, "w6_emu0": w6_emu0}

    # A: frames with the tables
    pokes = {"blocks": 32768 - 40, "magic_n": VM.MAGIC_GATE - 45, "presses": 6, "seq": 63}
    late = {60: {"pubi": VM.HALVES - 3}}
    ta = time.time()
    rA = run_pair("starts", a.frames, True, pokes, late)
    badA = rA["bad"]
    twin = rA["twin"]
    snap_ok = False
    try:
        snapd = VM.snapshot(twin.snap)
        snap_ok = snapd["head"]["seq"] == 64 and snapd["head"]["blocks"] == 32768
    except ValueError as ex:
        badA["twin"].append(f"SNAP does not decode: {ex}")
        snapd = None
    halves_ok = all(twin.snap[i >> 1] >> (16 * (i & 1)) & 0xFFFF == h for i, h in rA["halves"].items())
    wrap_ok = {VM.HALVES - 3, VM.HALVES - 1, 0, 1} <= set(rA["halves"])
    for k, v in badA.items():
        rows.append(f"A {k}: " + ("ok" if not v else f"{len(v)} blocks differ; first: {v[0]}"))
    pr = snapd["presses"] if snapd else []
    rows.append(f"A starts (voice 7), {rA['blocks']} blocks with the tables ({time.time() - ta:.0f} s): "
                f"{rA['presses']} note starts counted; SNAP at block 32768 decodes: {snap_ok} (seq 64 -> tag "
                f"sequence {64 & 0x3F}); {rA['published']} halves published from block 45, all = SNAP: {halves_ok}; "
                f"the half index wraps ({VM.HALVES - 3}..1 seen): {wrap_ok}")
    if snapd:
        segs = {s["name"]: s for s in snapd["segments"]}
        rows.append("A SNAP (the window = the run's first 40 blocks, instructions, counters' cost excluded): "
                    + ", ".join(f"{n} {segs[n]['cycles']:,}/{segs[n]['passes']}" for n in
                                ("loop", "voice", "frame", "copy_in", "events", "start", "start_copy", "knobs",
                                 "window", "control", "a_source", "a_cascade", "copy_out", "publish", "null")))
        rows.append("A SNAP presses: " + "; ".join(
            f"#{p['press']} v{p['voice']} note {p['note']} vel {p['velocity']} start {p['start']:,} copy "
            f"{p['start_copy']:,} loop {p['loop']:,} block {p['block']} LANG {p['lang']:#x} BANK {p['bank']:#x}"
            for p in pr))
        kn = snapd["knobs"]
        rows.append(f"A SNAP knobs: voice {kn['voice']} sounding {kn['sounding']} machine {kn['machine']} note "
                    f"{kn['note']:#x} vel {kn['velocity']:#x}; LANG {kn['slots']['LANG']:#x} BANK {kn['slots']['BANK']:#x} "
                    f"SYL {kn['slots']['SYL']:#x} TYPE {kn['slots']['TYPE']:#x} AGE {kn['slots']['AGE']:#x}")
    results["A"] = (not any(badA.values()) and snap_ok and halves_ok and wrap_ok and rA["presses"] >= 4
                    and rA["published"] >= 20 and [p["press"] for p in pr] == [7, 8, 9])
    # (the SNAP at block 40 holds the presses before it: frames 1, 20, 37 with the count poked to 6; the 4th, frame 68,
    # is checked word for word by the twin every block)

    # B: no tables
    tb_ = time.time()
    rB = run_pair("presets", 6, False, {"blocks": 100}, {})
    badB = rB["bad"]
    keyB = ("trace", "regs", "view", "twin", "word6", "run")
    blocksB = rB["twin"].st["blocks"]
    okB = not any(badB[k] for k in keyB) and blocksB == 106 and rB["twin"].st["magic_n"] == 0 and \
        rB["twin"].word6 is None
    rows.append(f"B presets, 6 blocks without the header ({time.time() - tb_:.0f} s): "
                + ", ".join(f"{k} {'ok' if not badB[k] else badB[k][0]}" for k in keyB)
                + f"; block count 100 -> {blocksB}; word 6 untouched: {rB['twin'].word6 is None}")
    results["B"] = okB

    # C: cost
    c = rA["cost"]
    rng = lambda v: f"{min(v)}-{max(v)}" if v else "none"   # noqa: E731
    rows.append(f"C the counters' own instructions: a mark {rng(c['mark'])} (stub CALL to the JUMP back), a note "
                f"start's mark + press bookkeeping {rng(c['press'])}, the publish chain (marks 22, 23, 0 + publisher) "
                f"{rng(c['pub'])}; marks a block (16 voices, one sounding): {len(c['mark']) / max(1, rA['blocks']):.1f}")
    results["C"] = bool(c["mark"]) and bool(c["press"]) and bool(c["pub"])

    passed = all(results.values())
    rows.append(f"{'PASS' if passed else 'FAIL'} {sum(results.values())}/{len(results)} ({time.time() - t0:.0f} s)")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"report: {out / 'report.txt'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
