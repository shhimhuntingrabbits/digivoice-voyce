"""Voyce stage 3 (2026-12-22): what the sound loader needs to know, and the DSP's half of it.

    python -B engine/voyce/vy_sound.py          # checks: the parts give exactly the engine's sound, the packed tables unpack, the load command

- c_header(): vy_gen.h for cf/vy_sound.c (sizes, the four files' hashes, the two decoders' tables as whole numbers);
- packed(): the constant tables as the update carries them (vox_tables' packer);
- stream(good): every word the DSP must have got, in order: the tables, then the parts' sound (zeros for a part not in `good`);
- load_command(H, work): vy_load.asm, the DSP's command 4 with Voyce's bigger load area, and the moved command table's instruction.
Our own code (Digivoice, AGPL-3.0-or-later). dnfw's xxh32 (angellinares/dn2_firmware_explore, AGPL-3.0-or-later). See CREDITS.md."""
from __future__ import annotations
import functools, pathlib, struct, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(PROJECT / "engine/samples/voice_chip_261220"), str(PROJECT / "tools/vox_cf"), str(PROJECT / "external/dn2_firmware_explore/src")]
import vy_tables as VT                                 # noqa: E402
AREA, OFFSET, AREA_BYTES = 0x80600000, 0x1000, 0xB00000
MAGIC = 0x31545956                                     # 'VYT1' (vy_link.py)
CF_PACKED, CF_TABLES, CF_QUEUE = 0x46C00000, 0x46C20000, 0x46B00000
CF_BUF, CF_HDR = 0x46D40000, 0x46D70000                # the store's (tools/vox_cf/vy_build.py); the loader shares the first once the store is done
BUF_BYTES, HDR_BYTES, GUARD, CHUNK = 0x30000, 0x600, 700, 668


@functools.lru_cache(1)
def tables():
    return VT.tables()


@functools.lru_cache(1)
def parts():
    """the four files -> [(bytes, words of sound, index of its first 8-bit table)], and those tables"""
    import vc_codec as C
    T, out, mu, pos = tables().T, [], [], 0
    for n in range(1, 5):
        d = (VT.BANK / f"part{n}.vsb").read_bytes()
        w, first = 0, len(mu)
        assert len(d) <= BUF_BYTES
        for j in range(struct.unpack_from(">H", d, 6)[0]):
            h = d[28 + 72 * j:100 + 72 * j]
            ns = h[12] << 8 | h[13]
            assert T.at[id(T.p[h[:8].rstrip(b"\0").decode()])] == pos + w, (n, j)
            assert 2 * ns <= 4 * len(tables().words)          # decoded into the tables' own room
            if h[9] == 8:
                q = struct.unpack_from(">I", h, 20)[0] + 3 * h[11] + (h[11] & 1)
                assert 128 not in d[q:q + ns]
                t = C.mu_table(struct.unpack_from(">I", h, 24)[0])
                assert (t[1:128][::-1] == -t[129:]).all() and t[128] == 0
                mu.append(t[128:].tolist())
            w += 2 * GUARD + 2 * ns
        out.append((d, w, first))
        pos += w
    assert pos == len(tables().x)
    return out, mu


def c_header() -> str:
    import vc_codec as C
    from dnfw.waverider.store import xxh32
    P, mu = parts()
    lst = lambda L: ", ".join(str(int(x)) for x in L)                                  # noqa: E731
    return "\n".join([
        f"#define VY_TABLE_WORDS {len(tables().words)}u", f"#define VY_SOUND_WORDS {len(tables().x)}u",
        f"static const u32 vy_part_bytes[4] = {{{lst(len(d) for d, _, _ in P)}}};", f"static const u32 vy_part_words[4] = {{{lst(w for _, w, _ in P)}}};",
        "static const u32 vy_part_hash[4] = {" + ", ".join(f"{xxh32(d):#010x}u" for d, _, _ in P) + "};", f"static const u8 vy_part_mu[4] = {{{lst(m for _, _, m in P)}}};",
        f"static const u16 vc_step[256] = {{{lst(C.STEP)}}};", f"static const int vy_mu[{len(mu)}][128] = {{" + ",\n".join("{" + lst(m) + "}" for m in mu) + "};"]) + "\n"


def packed() -> bytes:
    import vox_tables as X
    held = X.swapped(tables().words.tobytes())
    k = X.pack(held)
    assert X.unpack(k, len(held)) == held and len(k) <= 0x20000 - 16
    return struct.pack(">4I", X.PACK_MAGIC, len(k), len(held), X.word_sum(X.swapped(held))) + k


def stream(good=(1, 2, 3, 4)) -> np.ndarray:
    x, at = tables().x.astype("<f4").view("<u4").copy(), 0
    for n, (_, w, _) in enumerate(parts()[0], 1):
        if n not in good:
            x[at:at + w] = 0
        at += w
    return np.concatenate([tables().words, x])


def header(good=(1, 2, 3, 4)) -> np.ndarray:
    s = stream(good)
    return np.array([MAGIC, len(s), int(s.astype(np.uint64).sum()) & 0xFFFFFFFF, 1, OFFSET, sum(1 << n - 1 for n in good), 0, 0], "<u4")


def defines() -> dict:
    u = lambda v: f"{v:#x}u"                           # noqa: E731
    return dict(VY_PACKED=u(CF_PACKED), VY_TABLES=u(CF_TABLES), VY_QUEUE=u(CF_QUEUE), VY_BUF=u(CF_BUF), VY_HDR=u(CF_HDR), VY_OFFSET=u(OFFSET), VY_MAGIC=u(MAGIC),
                VY_PART_NO="0", VY_PART="0x10u", VY_PART_BYTES="28u")                # the store: no part, so no writer in it


def load_command(H, work) -> dict:
    """-> {code, i4, rows}: vy_load.asm must be VOX's vx_load, instruction for instruction, but for the one constant"""
    import vox_dsp as VD, vox_engine as E
    old = VD.assemble(work)
    code, offs = E.assemble_text(H, (HERE / "vy_load.asm").read_text(encoding="utf-8"), "vy_load", work)
    ok, rows = H.static_checks(code, offs, None)
    diff = VD.compare_with_dnfw(code, offs, old["code"], old["offs"])
    lim = lambda v: struct.pack("<HH", v >> 16, v & 0xFFFF)                            # noqa: E731
    a = [k for k in diff if code[offs[k]:offs[k] + 6][2:] == lim(AREA_BYTES) and old["code"][offs[k]:offs[k] + 6][2:] == lim(0x180000)]
    ok = ok and len(diff) == 1 and a == diff and len(code) == len(old["code"]) and len(code) <= VD.LOAD_SPAN
    rows = rows + [f"  vy_load.asm: {len(code)} B, {len(offs)} instructions, {len(diff)} differ from VOX's (the load area's size, {AREA_BYTES:#x}): {'ok' if ok else 'FAIL'}"]
    if not ok:
        raise SystemExit("\n".join(rows) + f"\n{[(code[offs[k]:offs[k] + 6].hex(), old['code'][offs[k]:offs[k] + 6].hex()) for k in diff]}")
    return {"code": code, "i4": old["i4"], "rows": rows}


def main() -> int:
    import tempfile, vox_engine as E, vox_tables as X
    end = OFFSET + 4 * len(stream())
    print(f"tables {4 * len(tables().words):,} B, packed {len(packed()):,}; sound {4 * len(tables().x):,} B in {[w for _, w, _ in parts()[0]]} words; load area used {end:#x} of {AREA_BYTES:#x}; "
          f"{-(-len(tables().words) // CHUNK) + sum(-(-w // CHUNK) for _, w, _ in parts()[0]) + 1:,} chunks; header text {len(c_header()):,} characters")
    assert end <= AREA_BYTES
    with tempfile.TemporaryDirectory(prefix="vyld_", dir=HERE / "work") as t:
        print("\n".join(load_command(E._H(), pathlib.Path(t))["rows"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
