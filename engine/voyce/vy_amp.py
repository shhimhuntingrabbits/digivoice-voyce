"""Voyce stage 3, final check (2026-12-22): what the instrument's own AMP envelope leaves of the end of a syllable.   python -B engine/voyce/vy_amp.py [frames after the key goes up]

A P, a T or an M closes AFTER the key goes up, and the AMP page's release runs over it from the moment the key goes up. Here the firmware's own per-frame routine plays a note with the frames the main
processor sends for a fresh Voyce track (vy_cf_emu.py's newest `notes` run: every filter, amp and level word as it is there), and the voice is read just before and just after the amp stage
(sw 0xb80345, back at 0x1c99d3; dnfw's scripts/sharc_waverider_m5.py, angellinares/dn2_firmware_explore, AGPL-3.0-or-later). Own code, AGPL-3.0-or-later."""
import datetime, pathlib, struct, sys, tempfile, time
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import vy_firmware as W                                # noqa: E402
AMP, BACK = 0xB80345, 0x1C99D3
AT = {"ATK": 81, "HOLD": 82, "DEC": 83, "SUS": 84, "REL": 85, "MODE": 91, "VOL": 90}
slot = lambda v, k: 146 * v + 218 + (110 + 2 * (k - 80))      # noqa: E731    dnfw's frame.SLOT_BLOCKS


def real_frame():
    f = sorted((HERE / "checks").glob("*_cf*/notes/frames.bin"))[-1]
    d = np.memmap(f, np.uint8, "r")
    F = d[:len(d) // 2696 * 2696].reshape(-1, 2696)[:, 8:]
    k = next(int(k) for k in np.nonzero((F[:, 0] == 0) & (F[:, 1] == 3))[0] if F[k, 34:36].any())
    fr = W.swap(F[k].tobytes())
    v = struct.unpack_from("<H", fr, 34)[0].bit_length() - 1
    return f, fr, v


def one(a):
    voice, syl, note, held, after, amp = a
    import vc_sylls as Y
    _, fr, v = real_frame()
    b = bytearray(fr)
    p = lambda at, x: struct.pack_into("<H", b, at, x)        # noqa: E731
    for u in range(16):
        p(148 + 2 * u, 5)                              # the other rows idle Voyces: quick
    p(2 + 2 * v, note * 256); p(52 + 2 * v, 100 * 256)
    p(146 * v + 218, Y.VOICES.index(voice) << 8); p(146 * v + 222, Y.LISTS[voice].index(syl) << 8)
    for k, x in amp.items():
        p(slot(v, AT[k]), x << 8)
    was = {k: struct.unpack_from("<H", b, slot(v, n))[0] >> 8 for k, n in AT.items()}
    out = pathlib.Path(tempfile.mkdtemp(dir=HERE / "work"))
    r = W.Rig(out)
    eng, g = r.engine(W.blocks()), r.g
    w = lambda x: g.m2.word(eng.state, x) or 0         # noqa: E731
    rows, raw = [], []
    for i in range(-1, held + after):
        if i == 0:                                     # the first frame of all wipes the header (vy_link.py)
            for k, h in enumerate(W.SND.header()):
                eng.poke(W.AREA + 4 * k, int(h))
        p(34, 1 << v if i == 0 else 0); p(38, 1 << v if i == 0 else 0)
        p(36, 1 << v if i == held else 0); p(40, 1 << v if i == held else 0)
        t = {}
        rd = lambda q: np.array([w(q + 4 * k) for k in range(32)], "<u4").view("<f4").astype(float)      # noqa: E731

        def before(z):
            q = w(g.V.TRACK_BUFFERS + 4 * v)
            if "a" not in t and g.m2.word_reg(z, "R12") == q:
                t["q"], t["a"] = q, rd(q)

        def back(z):
            if "a" in t and "b" not in t:
                t["b"] = rd(t["q"])
        eng.block_call(bytes(b))
        def sung(z):
            t["r"] = rd(w(g.V.TRACK_BUFFERS + 4 * v))
        z = eng.run(12_000_000, {AMP: before, BACK: back, W.E.RESUME_SW: sung}, g.m4.UNPACK_RETURN)
        assert z[0] == "halt" and z[1].pc_sw == g.m4.UNPACK_RETURN, (i, z)
        if i < 0:
            continue
        raw.append(t["r"])
        rows.append((t.get("a", np.zeros(32)), t.get("b", np.zeros(32))))
    x, y = (np.concatenate([q[k] for q in rows]) for k in (0, 1))
    return (voice, syl, held, amp), was, x, y, np.concatenate(raw)


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    after = int(sys.argv[1]) if len(sys.argv) > 1 else 420
    t0 = time.time()
    J = [("BASS", "BOP", 48, 60, after, dict(REL=r)) for r in (24, 64, 80, 100)] + [("BASS", "BOM", 48, 60, after, dict(REL=r)) for r in (80, 100)]
    out = HERE / "checks" / f"{datetime.datetime.now():%y%m%d-%H%M%S}_amp"
    out.mkdir()
    L = [f"frames from {real_frame()[0].parent}"]
    db = lambda q: 20 * np.log10(max(q, 1e-9))         # noqa: E731
    with ProcessPoolExecutor(6) as ex:
        for (vo, sy, held, amp), was, x, y, raw in ex.map(one, J):
            np.savez(out / f"{vo}_{sy}_{amp.get('REL', 'as sent')}.npz", x=x, y=y, raw=raw)
            L.append(f"\n{vo} {sy}, key held {held / 1.5:.0f} ms; the AMP page: {was}")
            A = [np.abs(np.fft.rfft(q[:32 * held + 3200])) ** 2 for q in (raw, x)]          # from the voice to the amp: the filter page as it stands
            fr = np.fft.rfftfreq(32 * held + 3200, 1 / 48000)
            L.append("  voice to amp, by octave: " + ", ".join(f"{c} Hz {10 * np.log10(A[1][m].sum() / max(A[0][m].sum(), 1e-30)):.1f} dB" for c in (125, 250, 500, 1000, 2000, 4000, 8000, 16000) for m in [(fr > c * .7) & (fr < c * 1.41)]))
            n = 480 * 2                                # 20 ms
            for k in range(0, len(x) // n):
                a, b = (float(np.sqrt((q[k * n:k * n + n] ** 2).mean())) for q in (x, y))
                L.append(f"  {(k * n / 48) - held / 1.5:6.0f} ms after the key went up: Voyce {db(a):6.1f} dB, after the amp {db(b):6.1f} dB, the amp {db(b) - db(a) if a > 1e-6 else 0:6.1f} dB")
    L.append(f"{time.time() - t0:.0f} s")
    print("\n".join(L))
    (out / "report.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
