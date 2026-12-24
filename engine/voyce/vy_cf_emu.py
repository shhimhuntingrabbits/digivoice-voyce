"""Voyce stage 3 (2026-12-22): the ColdFire half of the built image in digikit's emulator, booted from reset.

    python -B engine/voyce/vy_cf_emu.py [part ...]        # parts: good damaged blank silent bus defaults turns notes picks names; none = all, six at a time
                                                          # -> engine/voyce/checks/<time>_cf/ (REPORT.md, screens); exit 0 = PASS

good      the +Drive holds the four parts: every one of the ~3,960 chunks the loader sends is, byte for byte, what the engine's tables ask for (vy_sound.stream), then the header; state DONE
damaged   part 2 has one wrong byte, part 4 is missing: their places are zeros, the header says so, everything else as before
blank     nothing on the +Drive: tables and zeros, state DONE
silent    the sound chip never answers: eight timeouts, FAILED, no header
bus       tables and sound loaded, then a project made (LOAD PROJECT > CREATE NEW), a MIDI CC and an NRPN: no fault, dnfw's hook bus untouched, its three handlers run
defaults  MACHINE SEL gives Voyce; the 24 values at their rests in the sound and in the frames of a held note; three pages drawn
turns     every knob turned up: only its own place in the frame moves
notes     notes played over MIDI at velocities 1 to 127: every word of the frame the engine reads is the word the PC synth's own frames have for that note, velocity and rest of the knobs
picks     REL, SUS and TAIL of a fresh Voyce sound: picked, left again, kept if the player set REL higher, after CLEAR of the track, of the AMP page and of one knob; other machines and tracks as stock
names     every voice's name and syllables, headers, the LFO destinations (screens to look at)

In all of them: the card outside Voyce's place, and the place itself, stay as they were (the image cannot write there).
The exchange is played as tools/vox_cf/emu_vox_load.py does (from dnfw's scripts/emu_waverider_pool.py, angellinares/dn2_firmware_explore, AGPL-3.0-or-later). Emulators: digikit's panel_drive
(ElekLabs/digikit, AGPL-3.0-or-later) and our copy of it with a card, tools/vy_emu. See CREDITS.md."""
from __future__ import annotations
import concurrent.futures as CF, datetime, json, pathlib, struct, subprocess, sys, tempfile, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools/vox_cf")]
import vy_sound as SND, make_fw as M, vy_pages as VP                   # noqa: E402,E401
import emu_vox_check as EC, emu_vox_load as EL, vox_tables as X, vy_store_emu as SE      # noqa: E402,E401
ST = "magic state queued sent resent acked refused timeouts held unpacked words want sum parts_good parts_bad read_errors header_acked store_state begun ended".split()
NAMES = "WAITING UNPACKING TABLES SOUND ANNOUNCED DONE FAILED BAD_TABLES".split()
CC, NRPN = "b0" + "17" + "40", "b06301" + "b06208" + "b00640"


def frames(good) -> list[bytes]:
    s, out, w = SND.stream(good), [], 0
    for size in [len(SND.tables().words)] + [p[1] for p in SND.parts()[0]]:
        end = w + size
        while w < end:
            n = min(SND.CHUNK, end - w)
            out.append(X.load_frame(SND.OFFSET + 4 * w, s[w:w + n].tobytes(), len(out) + 1))
            w += n
    return out + [X.load_frame(0, SND.header(good).tobytes(), len(out) + 1)]


def drive(syx, sym, steps, out, name, card=None, extra=(), timeout=1500) -> dict:
    d = out / name
    d.mkdir()
    (d / "steps.txt").write_text("\n".join(steps) + "\n")
    with tempfile.TemporaryDirectory(prefix="vycard_", dir=HERE / "work") as t:
        exe = [str(SE.DRIVE), str(syx), *card.extents(pathlib.Path(t))] if card is not None else [str(EC.PANEL), str(syx)]
        r = subprocess.run([*exe, "--out", str(d), "--call-at", f"{EL.UI_LOOP:#x}", "--call-fn", f"{sym['vx_frame_src']:#x}", *extra, "--steps", "@" + str(d / "steps.txt")], capture_output=True, text=True,
                           timeout=timeout)
    L = r.stdout.strip().splitlines()
    if not L:
        raise SystemExit(f"{name}: the emulator said nothing: {r.stderr[-1500:]}")
    return json.loads(L[-1])


def status(h) -> dict:
    return dict(zip(ST, struct.unpack(f">{len(ST)}I", bytes.fromhex(h)[:4 * len(ST)])))


def card_of(kind):
    P = {n: SE.part_file(n) for n in range(1, 5)}
    if kind == "blank":
        return SE.Card()
    good = {n: P[n] for n in (P if kind == "good" else (1, 2, 3))}
    c = SE.place_model({0: (4, good)}, good)
    if kind == "damaged":
        s = SE.part_start(2) + 100
        c[s] = bytes([c[s][0] ^ 1]) + c[s][1:]
    return c


def exchange(n):
    q = lambda k: f"peek:{SND.CF_QUEUE + X.FRAME_BYTES * (k % 16):#x}:{X.FRAME_BYTES}"             # noqa: E731
    out = []
    for k in range(n):
        out += [f"send:{EL.QUIET}", f"send:{EL.QUIET}", q(k), f"poke:{EL.REPLY_ACK:#x}:{X.SEQ_TAG | k + 1:08x}"]
    return out


def load_run(kind, syx, sym, out):
    good = dict(good=(1, 2, 3, 4), damaged=(1, 3), blank=())[kind]
    want, card = frames(good), card_of(kind)
    peek = f"peek:{sym['vy_sound']:#x}:80"
    dump = HERE / "work" / f"dump_{kind}_{time.time_ns()}.bin"
    steps = ["wait:1000M", peek] + exchange(len(want)) + [f"send:{EL.QUIET}"] * 4 + [peek, f"peek:{sym['vy_store']:#x}:104", f"carddump:{dump}"]
    r = drive(syx, sym, steps, out, kind, card)
    h = [x["hex"] for x in r["results"] if "hex" in x]
    got, s, store = h[1:-2], status(h[-2]), SE.decode(h[-1])
    bad = [k for k, (g, w) in enumerate(zip(got, want)) if EL.swap16(bytes.fromhex(g)) != w]
    raw = dump.read_bytes()
    place = [struct.unpack_from(">I", raw, i)[0] for i in range(0, len(raw), 580)]
    inside = [x for x in place if SE.REGION <= x < SE.REGION + SE.REGION_SECTORS]
    dump.unlink()
    f = sum(1 << n - 1 for n in good)
    C = {f"ran to its end ({r.get('outcome')}, fault {r.get('fault')})": r.get("outcome") == "done" and not r.get("fault"),
         f"all {len(want):,} chunks as they should be, byte for byte ({len(bad)} differ {bad[:4]})": len(got) == len(want) and not bad,
         f"state {NAMES[s['state']]}, header taken": NAMES[s["state"]] == "DONE" and s["header_acked"] == 1,
         f"each sent and answered once ({s['queued']}, {s['sent']}, {s['acked']}; resent {s['resent']}, refused {s['refused']}, timeouts {s['timeouts']})":
             (s["queued"], s["sent"], s["acked"], s["resent"], s["refused"], s["timeouts"]) == (len(want),) * 3 + (0, 0, 0),
         f"words {s['words']:,} of {s['want']:,}, their sum": s["words"] == s["want"] == len(SND.stream()) and (s["sum"] - int(SND.header(good).astype(np.uint64).sum())) % 2 ** 32 == int(SND.header(good)[2]),
         f"parts taken {s['parts_good']:04b}, refused {s['parts_bad']:04b}, read errors {s['read_errors']}": (s["parts_good"], s["parts_bad"], s["read_errors"]) == (f, 15 - f, 0),
         f"the store looked and wrote nothing: {store['state_name']}, {store['action_name']}, parts {store['parts']}; {len(inside)} sectors written in Voyce's place": store["writes"] == 0 and not inside
             and store["build_part"] == 0 and store["state_name"] == "DONE"}
    return C, f"after start-up: {status(h[0])}\nat the end: {s}"


def silent_run(syx, sym, out):
    r = drive(syx, sym, ["wait:1000M"] + [f"send:{EL.QUIET}"] * 300 + [f"peek:{sym['vy_sound']:#x}:80"], out, "silent", card_of("good"))
    s = status([x["hex"] for x in r["results"] if "hex" in x][-1])
    return {f"never answered: {NAMES[s['state']]}, {s['timeouts']} timeouts, header not taken": r.get("outcome") == "done" and (NAMES[s["state"]], s["timeouts"], s["header_acked"]) == ("FAILED", 8, 0)}, str(s)


def bus_run(syx, sym, out):
    plat = json.loads(EL.PLATFORM_JSON.read_text(encoding="utf-8"))["bus"]
    code, ent = bytes.fromhex(plat["code"]), {k: plat["symbols"][k] for k in ("ev_param_slot", "ev_param_cc", "ev_param_nrpn")}
    bus, peek = f"peek:{plat['load']:#x}:{len(code)}", f"peek:{sym['vy_sound']:#x}:80"
    n = len(frames((1, 2, 3, 4)))
    ex = [x for x in exchange(n) if not x.startswith("peek")]
    steps = ["wait:1000M", bus] + ex + [f"send:{EL.QUIET}"] * 4 + [peek, bus] + EL.create_new_project() + ["wait:200M", f"midi:{CC}", "wait:200M", f"midi:{NRPN}", "wait:200M", peek, bus]
    r = drive(syx, sym, steps, out, "bus", card_of("good"), ["--regs-at", ",".join(f"{v:#x}" for k, v in ent.items() if k != "ev_param_slot"), "--count", f"{ent['ev_param_slot']:#x}"])
    h = [x for x in r["results"] if "hex" in x]
    b = [bytes.fromhex(h[i]["hex"]) for i in (0, 2, 4)]
    done = h[1]["icount"]
    # the parameter handler runs thousands of times while a project loads and would fill the emulator's record (4,096): counted only
    hits = {k: sum(1 for x in r.get("regs", []) if int(x["pc"], 16) == v and x["icount"] > done) for k, v in ent.items() if k != "ev_param_slot"}
    hits["ev_param_slot, the whole run"] = sum(x["hits"] for x in r["watched"] if int(x["pc"], 16) == ent["ev_param_slot"])
    s = status(h[1]["hex"])
    return {f"ran to its end ({r.get('outcome')}, fault {r.get('fault')})": r.get("outcome") == "done" and not r.get("fault"), f"sound loaded first ({NAMES[s['state']]}, parts {s['parts_good']:04b})": s["state"] == 5 and s["parts_good"] == 15,
            "dnfw's hook bus is as it was, before, after the load and at the end": b[0] == b[1] == b[2] and b[0][0x60:] == code[0x60:], f"its handlers run after the load: {hits}": all(hits.values())}, ""


def panel(kind, syx, code, out):
    """as emu_vox_check.py, for Voyce's three pages; the two hooks' frames are the real audio interrupt's"""
    slots, pages, at = {int(k): v for k, v in code["slots"].items()}, code["pages"], EC.SOUND1 + 20 + 50
    snd = f"peek:{at}:80"
    if kind == "defaults":
        s = EC.setup()
        for p in range(3):
            s += [f"frame:page{p + 1}", f"tap:{EC.SRC}", "wait:80M"]
        s += [f"peek:{EC.SOUND1}:{0xDF}", snd, "wait:20M", f"press:{EC.TRIG1}", "wait:150M", snd, "frame:held", f"release:{EC.TRIG1}", "wait:60M"]
        r = EC.run(syx, s, out, kind)
        pk = EC.peeks(r)
        bad = [(slots[k]["knob"], hex(EC.u16(bytes.fromhex(p["hex"]), 2 * (k - 25)))) for p in pk[1:3] for k in slots if EC.u16(bytes.fromhex(p["hex"]), 2 * (k - 25)) != slots[k]["default"]]
        sn = EC.sounding(r["frames"], pk[1]["icount"])
        bf = {(slots[k]["knob"], hex(EC.u16(f, EC.slot_at(v, k)))) for _, v, f in sn for k in slots if EC.u16(f, EC.slot_at(v, k)) != slots[k]["default"]}
        return {f"no fault ({r.get('outcome')}, {r.get('fault')})": not r.get("fault"), "machine 5 in the sound": bytes.fromhex(pk[0]["hex"])[0xDE] == 5, f"24 values at their rests in the sound {bad[:5]}": len(pk) >= 3 and not bad,
                f"and in {len(sn)} frames of a held note {sorted(bf)[:5]}": len(sn) > 50 and not bf and all(EC.u16(f, 148 + 2 * v) == 5 for _, v, f in sn)}, ""
    if kind == "notes":
        import vy_ref, vc_ref as R                    # noqa: PLC0415,E401
        N = [(48, 1), (60, 32), (61, 64), (72, 100), (84, 127)]
        s = EC.setup()
        for n, vel in N:
            s += [f"midi:90{n:02x}{vel:02x}", "wait:80M", f"midi:80{n:02x}40", "wait:80M"]
        r = EC.run(syx, s, out, kind)
        F = [np.frombuffer(f, ">u2").astype("<u2").tobytes() for _, f in r["frames"]]
        F = [f for f in F if f[0] == 3]
        on = [i for i, f in enumerate(F) if f[34:36] != b"\0\0"]
        bad, seen = [], []
        for i, (n, vel) in zip(on, N):
            m = struct.unpack_from("<H", F[i], 34)[0]
            v = m.bit_length() - 1
            want = R.make_frame({v: dict(VP.REST, note=n, vel=vel)}, on=1 << v)
            read = [2 + 2 * v, 34, 52 + 2 * v, 148 + 2 * v] + [146 * v + 218 + 2 * (k - 25) for k in slots]
            d = [(at, F[i][at:at + 2].hex(), want[at:at + 2].hex()) for at in read if F[i][at:at + 2] != want[at:at + 2]]
            off = [j for j in range(i, len(F)) if F[j][36:38] != b"\0\0"]
            one = F[i + 1][34:36] == b"\0\0" and off and struct.unpack_from("<H", F[off[0]], 36)[0] == 1 << v
            seen.append(f"note {n} velocity {vel}: chip voice {v}, velocity word {F[i][53 + 2 * v]:#x} {F[i][52 + 2 * v]:#x}, held {off[0] - i if off else '?'} frames")
            bad += [(n, vel, d)] if d or not one else []
        return {f"no fault ({r.get('outcome')}, {r.get('fault')})": not r.get("fault"), f"{len(on)} of {len(N)} notes arrived": len(on) == len(N),
                f"every word read ({4 + len(slots)} a note) as in the PC synth's frames, one frame of key down, then key up {bad}": bool(on) and not bad}, "\n".join(seen)
    if kind == "picks":
        # each stop: what was done, and (machine, REL, TAIL, SUS) as they must be then; None = not looked at
        FN, UP, TRK, PLAY, AMP = EC.FUNC, 11, 16, 20, 4
        S2 = EC.SOUND1 + VP.SOUND_STRIDE
        pick = lambda key, n: [f"press:{FN}", f"tap:{EC.SRC}", f"release:{FN}", "wait:60M"] + ["tap:%d" % key, "wait:20M"] * n + [f"tap:{EC.YES}", "wait:200M", f"tap:{EC.SRC}", "wait:80M"]      # noqa: E731    the last SRC closes the list
        put = lambda sl, c, b=EC.SOUND1: f"poke:{b + 20 + 2 * sl:#x}:{c:02x}00"          # noqa: E731
        both = lambda a, b: [f"press:{a}", "wait:20M", f"tap:{b}", "wait:20M", f"release:{a}", "wait:100M"]      # noqa: E731
        J = [("fresh project: track 1", ["wait:1500M", f"tap:{EC.NO}", "wait:60M"], EC.SOUND1, (0, 24, None, 96)),
             ("Voyce picked", EC.setup()[3:], EC.SOUND1, (5, 100, 76, 127)),
             ("a note", [f"press:{EC.TRIG1}", "wait:100M", f"release:{EC.TRIG1}", "wait:60M"], EC.SOUND1, (5, 100, 76, 127)),
             ("left for FM Tone", pick(UP, 4), EC.SOUND1, (0, 24, None, 96)),
             ("REL 40 set on FM Tone, Voyce picked", [put(85, 40)] + pick(EC.DOWN, 4), EC.SOUND1, (5, 100, 76, 127)),
             ("REL turned down by hand on Voyce", [f"tap:{AMP}", "wait:60M"] + ["turn:4:-20", "wait:60M"] * 2, EC.SOUND1, (5, 94, 76, 127)),
             ("and left: REL stays, SUS goes back", pick(UP, 4), EC.SOUND1, (0, 94, None, 96)),
             ("REL 110 set, Voyce picked", [put(85, 110)] + pick(EC.DOWN, 4), EC.SOUND1, (5, 110, 76, 127)),
             ("REL 10 and TAIL 3 set, track cleared (TRK + PLAY)", [put(85, 10), put(32, 3)] + both(TRK, PLAY), EC.SOUND1, (5, 100, 76, 127)),
             ("REL 10 set, AMP page cleared (AMP + PLAY)", [put(85, 10)] + both(AMP, PLAY), EC.SOUND1, (5, 100, 76, 127)),
             ("REL 10 set, the REL knob held and NO", [f"tap:{AMP}", "wait:60M", put(85, 10), "wait:20M", "frame:p_amp"] + both(44, EC.NO) + ["frame:p_amp2"], EC.SOUND1, (5, 100, 76, 127)),
             ("TAIL 3 set, the TAIL knob held and NO", [f"tap:{EC.SRC}", "wait:80M", f"tap:{EC.SRC}", "wait:80M", put(32, 3), "wait:20M", "frame:p_tail"] + both(43, EC.NO) + ["frame:p_tail2"], EC.SOUND1, (5, 100, 76, 127)),
             ("track 2 in front and cleared: FM Tone's own", both(TRK, 26) + [put(85, 10, S2)] + both(TRK, PLAY) + ["frame:p_track2"], S2, (0, 24, None, 96)),
             ("and track 1 is still as it was", [], EC.SOUND1, (5, 100, 76, 127)),
             ("track 1 again, WaveTone picked", both(TRK, 25) + pick(UP, 2), EC.SOUND1, (1, 24, None, 96)),
             ("REL 10 set on WaveTone, the REL knob held and NO", [f"tap:{AMP}", "wait:60M", put(85, 10), "wait:20M"] + both(44, EC.NO), EC.SOUND1, (1, 24, None, 96)),
             ("WaveTone's track cleared", [put(85, 10)] + both(TRK, PLAY), EC.SOUND1, (1, 24, None, 96)),
             ("SUS 127 chosen on WaveTone, Voyce picked", [put(84, 127)] + pick(EC.DOWN, 2), EC.SOUND1, (5, 100, 76, 127)),
             ("left: the chosen SUS stays", pick(UP, 4), EC.SOUND1, (0, 24, None, 127)),
             ("SUS 50 chosen on FM Tone, Voyce picked: it stays", [put(84, 50)] + pick(EC.DOWN, 4), EC.SOUND1, (5, 100, 76, 50)),
             ("the SUS knob held and NO", [f"tap:{AMP}", "wait:60M"] + both(43, EC.NO), EC.SOUND1, (5, 100, 76, 127)),
             ("REL 60 set on Voyce, left", [put(85, 60)] + pick(UP, 4), EC.SOUND1, (0, 60, None, None))]
        s = [x for _, t, b, _ in J for x in [*t, f"peek:{b}:{0xDF}"]]
        r = EC.run(syx, s, out, kind)
        pk = [bytes.fromhex(p["hex"]) for p in EC.peeks(r)]
        C, rows = {f"no fault ({r.get('outcome')}, {r.get('fault')})": not r.get("fault"), "every stop reached": len(pk) == len(J)}, []
        for (what, _, _, want), b in zip(J, pk):
            got = (struct.unpack_from("b", b, 0xDE)[0], EC.u16(b, VP.REL_AT) >> 8, EC.u16(b, 20 + 64) >> 8, EC.u16(b, VP.SUS_AT) >> 8)
            C[f"{what}: machine {got[0]}, REL {got[1]:g}, TAIL's place {got[2]:g}, SUS {got[3]}"] = all(w is None or w == g for w, g in zip(want, got))
        sn = EC.sounding(r["frames"], 0)
        amp = {EC.u16(f, 146 * v + 218 + 110 + 2 * (85 - 80)) for _, v, f in sn}              # dnfw's frame.SLOT_BLOCKS, as in vy_amp.py
        C[f"in {len(sn)} frames of the note, the REL the sound chip gets: {sorted(x / 256 for x in amp)}"] = amp == {VP.REL_BOTH}
        return C, ""
    if kind == "turns":
        s, order = EC.setup() + [f"press:{EC.TRIG1}", "wait:100M"], []
        down = {"SING"}                                # rests at the top: turned down
        for p in range(3):
            for k in range(8):
                s += [f"peek:{EC.SOUND1}:4"] + [f"turn:{k + 1}:{-20 if pages[p][k] in down else 20}", "wait:40M"] * 3
                order.append(pages[p][k])
            s += [f"frame:t_page{p + 1}", f"tap:{EC.SRC}", "wait:60M"]
        s += [f"peek:{EC.SOUND1}:4", snd, f"release:{EC.TRIG1}", "wait:40M"]
        r = EC.run(syx, s, out, kind)
        pk = EC.peeks(r)
        mark, sn, bad, rows = [p["icount"] for p in pk[:25]], EC.sounding(r["frames"], 0), [], []
        own = {v["knob"]: k for k, v in slots.items()}
        for i, kn in enumerate(order):
            seg = [q for q in sn if mark[i] <= q[0] <= mark[i + 1]]
            if len(seg) < 2:
                bad.append(f"{kn}: no frames")
                continue
            v, a, z = seg[0][1], seg[0][2], seg[-1][2]
            mv = sorted({k for _, _, f in seg for k in range(25, 65) if EC.u16(f, EC.slot_at(v, k)) != EC.u16(a, EC.slot_at(v, k))})
            note = any(EC.u16(f, 2 + 2 * v) != EC.u16(a, 2 + 2 * v) for _, _, f in seg)
            rows.append(f"{kn} (place {own[kn]}): {EC.u16(a, EC.slot_at(v, own[kn])) >> 8} -> {EC.u16(z, EC.slot_at(v, own[kn])) >> 8}")
            if mv != [own[kn]] or note:
                bad.append(f"{kn}: places that moved {mv}, note {note}")
        return {f"no fault ({r.get('outcome')}, {r.get('fault')})": not r.get("fault"), f"{24 - len(bad)} of 24 knobs move their own place and nothing else {bad}": not bad and len(rows) == 24}, "\n".join(rows)
    s, put = EC.setup(), lambda k, c: f"poke:{at + 2 * (k - 25):#x}:{c:02x}00"                # the sound's own word; a knob step then redraws
    n = [len(x) for x in VP.SYL_NAMES]
    for v in range(6):                                 # each voice: its first syllable, its last, one past the last
        s += [put(25, v), put(27, 1), "turn:2:-20", "wait:60M", f"frame:n_voice{v}_first", put(27, n[v] - 2), "turn:2:20", "wait:60M", f"frame:n_voice{v}_last", "turn:2:20", "wait:60M", f"frame:n_voice{v}_past"]
    s += [put(25, 5), "turn:1:20", "wait:60M", "frame:n_voice_top", "turn:1:-20", "wait:60M", "frame:n_voice_down"]
    for c in (0, 60, 64, 72, 127):
        s += [put(48, c), "turn:3:20", "wait:60M", f"frame:n_ptch{c}"]
    s += ["turn:8:-20", "wait:60M", "frame:n_ptch_turn"]
    for p in (1, 2):
        s += [f"tap:{EC.SRC}", "wait:80M", f"turn:5:{-20 if p == 1 else 20}", "wait:60M", f"frame:n_page{p + 1}_k5", "turn:4:20", "wait:60M", f"frame:n_page{p + 1}_k4"]
    s += [f"tap:{EC.MOD}", "wait:80M", "frame:n_lfo"]
    for i in range(36):
        s += ["turn:4:28", "wait:30M", f"frame:n_dest{i:02}"]
    r = EC.run(syx, s, out, kind)
    return {f"no fault ({r.get('outcome')}, {r.get('fault')}); the screens are for looking at": not r.get("fault")}, ""


def main() -> int:
    parts = sys.argv[1:] or "good damaged blank silent bus defaults turns notes picks names".split()
    f = M.newest()
    b = json.loads(sorted(f.glob("build_*.json"))[-1].read_text(encoding="utf-8"))
    syx, code = M.PROJECT / b["syx"], json.loads((f / "vox_code.json").read_text(encoding="utf-8"))
    sym = {k: v[0] for k, v in code["load"]["tables"]["all_symbols"].items()}
    out = HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_cf{"_" + "_".join(sys.argv[1:]) if sys.argv[1:] else ""}"
    out.mkdir(parents=True)
    SND.stream()
    t0, ok, R = time.time(), True, [f"# Voyce's ColdFire half in the emulator, {datetime.datetime.now():%Y-%m-%d %H:%M}", "", f"Image `{syx.name}`, sha256 {b['sha256'][:16]}.", ""]

    def one(p):
        t = time.time()
        q = load_run(p, syx, sym, out) if p in ("good", "damaged", "blank") else silent_run(syx, sym, out) if p == "silent" else bus_run(syx, sym, out) if p == "bus" else panel(p, syx, code, out)
        return p, q, time.time() - t
    with CF.ThreadPoolExecutor(6) as ex:
        for p, (C, more), t in ex.map(one, parts):
            R += [f"## {p} ({t:.0f} s)"] + [f"- {'ok  ' if v else 'FAIL'} {k}" for k, v in C.items()] + (["", "```", more, "```"] if more else []) + [""]
            ok &= all(C.values())
            print("\n".join(R[-len(C) - (6 if more else 2):]), flush=True)
    R.append(f"**{'PASS' if ok else 'FAIL'}** ({time.time() - t0:.0f} s)")
    (out / "REPORT.md").write_text("\n".join(R) + "\n", encoding="utf-8")
    print(R[-1], out)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
