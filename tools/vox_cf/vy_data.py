"""The load test's sound, cut down to make room for one Voyce part in each stage-2 update (Digivoice, session 37, 2026-12-20).

The stage-2 builds (tools/vox_cf/vy_build.py) are the singer load test ("singtest", build 261220-093611, on the unit now) plus Voyce's +Drive store and
one part of the sound bank. The part (159 to 162 KB) takes nearly all of an update's spare room, so the load test keeps only a few of its recordings:

- the table words the DSP reads are laid out exactly as vs_data.py lays them (W_SINGER, W_CLASS, W_NORM, W_HEAD, W_MARKS at the same word offsets),
  so the DSP half (vs_engine.py, vs_frame.asm) is the same, byte for byte;
- only the recordings in KEEP are stored. Every other recording's header points at a kept one (a man's at the first kept man, a woman's at the first
  kept woman; OOH at the same singer's AH; the Bass's OH and OOH at the first kept man). So every SRC setting still plays 1 to 16 singers and loads
  the chip as before, but fewer different voices are heard, and OOH, OH and the Bass sing AH.

Same arithmetic, same packing ('VSPK', csrc/vs_load.c unpacks it unchanged) as vs_data.py, which is imported, not edited.
Voice data: VocalSet (Wilkins, Seetharaman, Wahl, Pardo, ISMIR 2018, https://zenodo.org/records/1442513, CC BY 4.0). Our own code, AGPL-3.0-or-later."""
from __future__ import annotations
import math, pathlib, struct, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vs_data as D                                       # noqa: E402

KEEP = [0, 1]                                             # AH recordings kept: REC[0] m2 (the lead, a man), REC[1] f1 (a woman)
MEN_REC = {0, 2, 3, 4, 5}                                 # REC indices sung by men (m2 m1 m6 m4 m8)


def source(k: str) -> str:
    """recording name -> the stored recording it plays"""
    men = [i for i in KEEP if i in MEN_REC]
    wom = [i for i in KEEP if i not in MEN_REC]
    if k.startswith("b"):
        i = None
    else:
        i = int(k[1:])
    if i is not None and i in KEEP:
        return f"a{i}"
    if i is None or i in MEN_REC:
        return f"a{(men or KEEP)[0]}"
    return f"a{(wom or KEEP)[0]}"


def parts(keep=None) -> tuple[list[int], np.ndarray]:
    """-> (the constant words, the kept samples as one int16 array): vs_data.parts() with aliased recordings"""
    global KEEP
    if keep is not None:
        KEEP = list(keep)
    z = np.load(D.BANK)
    W, _ = D.parts()
    W = W[:D.W_HEAD]                                      # singer, class and level tables: unchanged
    stored = [f"a{i}" for i in KEEP]
    marks = {k: z[f"{k}_m"] for k in stored}
    at_s = D.W_MARKS + sum(map(len, marks.values()))
    at_s += -at_s % 16
    at_m, m_at, s_at = D.W_MARKS, {}, {}
    for j, k in enumerate(stored):
        m_at[k], s_at[k] = at_m, at_s + 2 * D.NS * j
        at_m += len(marks[k])
    X = []
    for k in D.NAMES:
        s = source(k)
        x, m, P = z[f"{s}_x"], z[f"{s}_m"], float(z[f"{s}_P"]) / 2
        rms = float(np.sqrt(np.mean((x / 32768.) ** 2)))
        W += [D.BASE + 4 * s_at[s], D.BASE + 4 * m_at[s], D.f32(P), D.f32(1 / P), D.f32(.2 / rms * .5 / math.sqrt(P)), D.f32(len(m) - 1), 0, 0]
    assert len(W) == D.W_MARKS, len(W)
    for k in stored:
        W += [D.f32(x) for x in marks[k]]
        X.append(z[f"{k}_x"])
    W += [0] * (at_s - len(W))
    return W, np.concatenate(X)


def tables() -> bytes:
    W, X = parts()
    return struct.pack(f"<{len(W)}I", *W) + b"".join(D.expand(X[a:a + D.NS]).astype("<f4").tobytes() for a in range(0, len(X), D.NS))


def chunk() -> tuple[bytes, dict]:
    W, X = parts()
    t = tables()
    s = sum(struct.unpack(f"<{len(t) // 4}I", t)) & 0xFFFFFFFF
    img = struct.pack(">4I", D.MAGIC, len(W), len(X), s) + struct.pack(f">{len(W)}I", *W) + X.astype(">i2").tobytes()
    return img + bytes(-len(img) % 4), {"tables": len(t), "packed": len(img), "sum": s, "kept": [D.REC[i] for i in KEEP]}


if __name__ == "__main__":
    img, f = chunk()
    print(f, {k: source(k) for k in D.NAMES})
