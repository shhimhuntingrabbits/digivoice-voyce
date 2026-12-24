"""Sound data for the one-singer load test ("singtest", 2026-12-19; version 2, 2026-12-20: periods, loudness and delays for singers that run at 24 kHz): ten real singers, two vowels each, the Bass voice's singer (version 3, 2026-12-20: OH and OOH), and the small tables its chip code reads.

Not the final voice bank. An update has only about 200 KB to spare under dnfw's 2 MB limit (its `safety.UPDATE_MAX`), so each recording is 0.12 s at
24 kHz, 16 bits (about 127 KB in all). The ColdFire doubles the rate to 48 kHz and turns the samples into floats while it
sends them to the DSP's memory (csrc/vs_load.c); `expand()` here is the same arithmetic, and both are exact (no rounding).

    chunk()  -> what rides in the update at CF_PACKED: 'VSPK', constant words, samples, word sum, then the words, then the 16-bit samples (big-endian)
    tables() -> what the DSP has in DDR at AREA + 0x1000 when the load is done (little-endian words)

Voice data: VocalSet (Wilkins, Seetharaman, Wahl, Pardo, ISMIR 2018, https://zenodo.org/records/1442513, CC BY 4.0), cut, levelled and re-sampled.
Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import math, pathlib, pickle, struct, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
BANK = HERE / "singtest_bank_261220.npz"                  # made by make_bank(): the recordings of singtest_bank_261219.npz unchanged, plus EXTRA
OLD = HERE / "singtest_bank_261219.npz"
BASE = 0x80601000                                         # vox_tables.AREA + TABLES_OFFSET
REC = [("m2", 52), ("f1", 67), ("m1", 48), ("m6", 50), ("m4", 57), ("m8", 60), ("f3", 60), ("f7", 64), ("f5", 69), ("f2", 67)]
EXTRA = [("m3", 49, "o"), ("m3", 49, "u")]                # the Bass voice, SYL 4 = OH and 5 = OOH: recordings 20 and 21
VOWELS = "au"                                             # SYL 1 = AH, SYL 2 = OOH (bank CHOR's first two names)
NS = 2880                                                 # 24 kHz samples a recording
NAMES = [f"{v}{i}" for v in VOWELS for i in range(len(REC))] + [f"b{i}" for i in range(len(EXTRA))]
MEN, WOM = [2, 3, 4, 5], [6, 7, 8, 9]
MAGIC = 0x5653504B                                        # 'VSPK'
W_SINGER, W_CLASS, W_NORM, W_HEAD, W_MARKS = 0, 128, 192, 209, 385    # word offsets of the tables


def make_bank(pkl: pathlib.Path) -> None:
    """EXTRA from data/voice_packs/voice_synth3_bank_*.pkl, the rest from the older bank"""
    b = pickle.load(open(pkl, "rb"))
    out = dict(np.load(OLD))
    for v in "b":
        for i, (s, n, w) in enumerate(EXTRA):
            k = b[s]["v"][w, n]
            x, q, p = k["x"], k["q"], k["p"]
            a = max(0, (len(x) - NS) // 2)
            y = x[a:a + NS]
            y = np.round(y / np.abs(y).max() * 30000).astype(np.int16)
            P = 2 * float(np.median(p))                   # one period, in 48 kHz samples
            m = 2 * (q[(q >= a) & (q < a + NS)] - a)
            m = m[(m >= 1.2 * P + 4) & (m <= 2 * NS - 1.2 * P - 6)]
            out[f"{v}{i}_x"], out[f"{v}{i}_m"], out[f"{v}{i}_P"] = y, m.astype(np.float32), np.float32(P)
    np.savez_compressed(BANK, **out)


def f32(x) -> int:
    return struct.unpack("<I", struct.pack("<f", float(x)))[0]


def parts() -> tuple[list[int], np.ndarray]:
    """-> (the constant words, all samples as one int16 array)"""
    z = np.load(BANK)
    W: list[int] = []
    r = np.random.default_rng(16)
    off = r.permutation(np.linspace(-26, 26, 16))         # cents
    for s in range(16):
        c = 0.0 if s == 0 else float(off[s])
        sz = 1.0 if s == 0 else [.97, 1.03, 1., 1.05, .95, 1.02, .98, 1.04][s % 8] * (1. if s < 8 else [1.05, .96, 1.06, .95][s % 4])
        late = 0.0 if s == 0 else float(r.uniform(0, 1700)) / 2        # 24 kHz samples
        W += [f32(2 ** (-c / 1200)), f32(2 ** (c / 1200)), f32(sz), f32(1 / sz), f32(late), f32(r.uniform(.1, .9)), 0, 0]
    for men, lead in ((16, 0), (12, 0), (8, 0), (4, 1)):  # notes below 54, 60, 67, and above: as the choirs of voices3.py
        W += [lead] + [(MEN[i % 4] if i < men else WOM[i % 4]) for i in range(1, 16)]
    W += [0] + [f32(1 / math.sqrt(n)) for n in range(1, 17)]
    names = NAMES
    marks = [z[f"{k}_m"] for k in names]
    at_s = W_MARKS + sum(map(len, marks))
    at_s += -at_s % 16
    at_m = W_MARKS
    X = []
    for r_, k in enumerate(names):
        x, m, P = z[f"{k}_x"], z[f"{k}_m"], float(z[f"{k}_P"]) / 2     # one period in 24 kHz samples
        rms = float(np.sqrt(np.mean((x / 32768.) ** 2)))
        W += [BASE + 4 * (at_s + 2 * NS * r_), BASE + 4 * at_m, f32(P), f32(1 / P), f32(.2 / rms * .5 / math.sqrt(P)), f32(len(m) - 1), 0, 0]
        at_m += len(m)
        X.append(x)
    assert len(W) == W_MARKS, len(W)
    for m in marks:
        W += [f32(x) for x in m]
    W += [0] * (at_s - len(W))
    return W, np.concatenate(X)


def expand(x: np.ndarray) -> np.ndarray:
    """int16 at 24 kHz -> float32 at 48 kHz: each sample, then the point half way to the next ((-1, 9, 9, -1) / 16), exactly"""
    x = x.astype(np.int64)
    n = len(x)
    g = lambda k: x[np.clip(np.arange(n) + k, 0, n - 1)]                        # noqa: E731
    v = np.empty(2 * n, np.int64)
    v[0::2] = 16 * x
    v[1::2] = -g(-1) + 9 * x + 9 * g(1) - g(2)
    return (v / 524288.).astype(np.float32)


def tables() -> bytes:
    W, X = parts()
    return struct.pack(f"<{len(W)}I", *W) + b"".join(expand(X[a:a + NS]).astype("<f4").tobytes() for a in range(0, len(X), NS))


def chunk() -> tuple[bytes, dict]:
    W, X = parts()
    t = tables()
    s = sum(struct.unpack(f"<{len(t) // 4}I", t)) & 0xFFFFFFFF
    img = struct.pack(">4I", MAGIC, len(W), len(X), s) + struct.pack(f">{len(W)}I", *W) + X.astype(">i2").tobytes()
    return img + bytes(-len(img) % 4), {"tables": len(t), "packed": len(img), "sum": s}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        make_bank(pathlib.Path(sys.argv[1]))
    img, f = chunk()
    print(f, "recordings", len(NAMES), "marks", [len(np.load(BANK)[f"{k}_m"]) for k in NAMES])
