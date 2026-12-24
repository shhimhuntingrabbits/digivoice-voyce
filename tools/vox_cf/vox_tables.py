"""VOX's DSP tables for the start-up load (stage 5.5, 2026-12-16): pack them for the update, describe where they go.

    python -B tools\\vox_cf\\vox_tables.py            # pack, unpack again, print the figures (writes nothing)

**Why.** `vox_data.bin` (the C build's tables: syllables, phonemes, accents, segment templates) is 1,153,568 bytes. dnfw's
ColdFire uploader refuses a DSP boot stream (section 7) over 1 MiB, and stock uses ~837 KB of it, so the tables can't ride
in section 7. **Owner, 2026-12-16: load them at start-up over the frame link**, the way dnfw's Waverider loads its tables
(dnfw `docs/drive-load-command.md`): they ride packed in the update's ColdFire part (a platform `CODE` chunk), the ColdFire
unpacks them into its own RAM once, then sends them to the DSP's DDR a frame at a time (`csrc/vx_load.c`), and the DSP's
load command (`engine/asm/vx_load.asm`) writes each chunk where it belongs. VOX stays silent until the header, sent last,
says the tables are whole.

**The packing** is our own: LZ77 in the block layout of LZ4 (Yann Collet's format: token byte = literal count << 4 |
match length - 4, 255-extended lengths, then the literals, then a 2-byte little-endian back distance), chosen because its
decoder is a dozen lines of C with every bound checked (`vx_unpack` in `csrc/vx_load.c`) and needs no tables. Only the
layout is LZ4's; the encoder here (greedy, hash chains) and both decoders are written for Digivoice. Credited in
CREDITS.md. The last sequence is literals only (no match), so a decoder stops at the input's end.

**The DSP side's memory** (DDR, in Waverider's 4 MB table region 0x80600000..0x80A00000, which VOX takes over):

| DDR | what |
|---|---|
| `AREA` 0x80600000 | the header, 32 bytes: magic 'VXT1', the table's bytes, the sum of its 32-bit words, the format; **sent last**; the boot stream writes zeros over `AREA..AREA+0x200`, so a DSP that never got the tables sees no magic and keeps VOX silent |
| `AREA + 0x1000` | `vox_data.bin` as the C has it (vx_frame's P+14) |
| `AREA .. AREA + AREA_BYTES` | what the load command may write; anything else is refused |
| `STORE` 0x80780000 | the 16 voices' record stores (outside the load area: no chunk can ever reach a voice's record) |
"""
from __future__ import annotations

import hashlib
import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DATA_BUILD = "261215-202400"                       # the C build whose vox_data.bin the kernels' checks use (same bytes since 261213)
DATA_FILE = PROJECT / "engine" / "c" / "build" / DATA_BUILD / "vox_data.bin"
DATA_SHA256 = "3a9473358d4ec4eb"                   # first 16 hex digits; the bytes have not changed since C build 261213-170821

AREA = 0x80600000                                  # DSP DDR: the load area's start (the header)
HEADER_BYTES = 32
HEADER_ZEROS = 0x200                               # the boot stream zeroes this much at AREA
TABLES_OFFSET = 0x1000                             # the tables at AREA + this (vx_frame's P+14)
AREA_BYTES = 0x180000                              # the load command writes only AREA .. AREA + this
STORE = 0x80780000                                 # the 16 voices' stores, past the area
MAGIC = 0x31545856                                 # 'VXT1' as a little-endian DSP word
FORMAT = 1                                         # the header's layout and the table's

# The ColdFire's RAM (above the stock BSS end 0x466b74d0, below the stack top 0x48000000: dnfw docs/memory-map.md)
CF_PACKED = 0x46C00000                             # the packed tables, a platform CODE chunk
CF_TABLES = 0x46C20000                             # the unpacked tables, written once at start-up (to 0x46D39A20)
# 2026-12-16: was 0x46D00000, whose 1,153,568 B ran to 0x46E19A20 over dnfw's hook bus at 0x46E00000 (V04 at 0x46E00060
# on the unit, docs/vox_hw_diagnosis_261216.md). 0x46C20000 sits in the free gap after the packed chunk (to 0x46C18D04)
# and below the bus, inside 0x47000000 (the window dnfw's ramcheck scans); tools/vox_cf/vox_ram_gate.py checks it.
CF_QUEUE = 0x46B00000                              # the loader's 16 chunks of 2,688 B (Waverider's QUEUE_AT; VOX replaces it)

MIN_MATCH = 4
WINDOW = 0xFFFF
CHAIN = 32                                         # candidates tried per position


def tables() -> bytes:
    data = DATA_FILE.read_bytes()
    if hashlib.sha256(data).hexdigest()[:16] != DATA_SHA256:
        raise SystemExit(f"{DATA_FILE} is not the vox_data.bin the kernels were checked with")
    if len(data) % 4:
        raise SystemExit("vox_data.bin is not whole 32-bit words")
    return data


def word_sum(data: bytes) -> int:
    return sum(struct.unpack(f"<{len(data) // 4}I", data)) & 0xFFFFFFFF


def header(data: bytes) -> bytes:
    """The 32 bytes at AREA, as the DSP reads them (little-endian 32-bit words)."""
    return struct.pack("<8I", MAGIC, len(data), word_sum(data), FORMAT, TABLES_OFFSET, 0, 0, 0)


def _length(out: bytearray, n: int) -> None:
    while n >= 255:
        out.append(255)
        n -= 255
    out.append(n)


def _sequence(out: bytearray, lits: bytes, mlen: int, dist: int) -> None:
    ln = len(lits)
    ml = mlen - MIN_MATCH if mlen else 0
    out.append((min(ln, 15) << 4) | min(ml, 15))
    if ln >= 15:
        _length(out, ln - 15)
    out += lits
    if not mlen:
        return
    out += struct.pack("<H", dist)
    if ml >= 15:
        _length(out, ml - 15)


def pack(data: bytes) -> bytes:
    out = bytearray()
    heads: dict[bytes, list[int]] = {}
    n, i, lit = len(data), 0, 0
    while i + MIN_MATCH <= n:
        key = data[i:i + MIN_MATCH]
        cands = heads.get(key)
        best, bdist = 0, 0
        if cands:
            for j in reversed(cands[-CHAIN:]):
                d = i - j
                if d > WINDOW:
                    break
                k = MIN_MATCH
                while i + k < n and data[j + k] == data[i + k]:
                    k += 1
                if k > best:
                    best, bdist = k, d
        if best >= MIN_MATCH:
            _sequence(out, data[lit:i], best, bdist)
            for p in range(i, min(i + best, n - MIN_MATCH + 1)):
                heads.setdefault(data[p:p + MIN_MATCH], []).append(p)
            i += best
            lit = i
        else:
            heads.setdefault(key, []).append(i)
            i += 1
    _sequence(out, data[lit:], 0, 0)             # the last sequence: literals only
    return bytes(out)


def unpack(src: bytes, limit: int) -> bytes:
    """The decoder, as vx_unpack in csrc/vx_load.c does it (every bound checked)."""
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        tok = src[i]
        i += 1
        ln = tok >> 4
        if ln == 15:
            while True:
                if i >= n:
                    raise ValueError("literal length runs past the input")
                b = src[i]
                i += 1
                ln += b
                if b != 255:
                    break
        if i + ln > n or len(out) + ln > limit:
            raise ValueError("literals run past a bound")
        out += src[i:i + ln]
        i += ln
        if i == n:
            break
        if i + 2 > n:
            raise ValueError("a match without its distance")
        dist = src[i] | src[i + 1] << 8
        i += 2
        ml = (tok & 15) + MIN_MATCH
        if tok & 15 == 15:
            while True:
                if i >= n:
                    raise ValueError("match length runs past the input")
                b = src[i]
                i += 1
                ml += b
                if b != 255:
                    break
        if not dist or dist > len(out) or len(out) + ml > limit:
            raise ValueError("a match outside the output")
        for _ in range(ml):
            out.append(out[-dist])
    return bytes(out)


def swapped(data: bytes) -> bytes:
    """Each byte pair swapped: what the ColdFire holds, so that its 16-bit words, sent low half first, land in the
    DSP's DDR as DATA (csrc/vx_load.c, "Byte order")."""
    out = bytearray(data)
    out[0::2], out[1::2] = data[1::2], data[0::2]
    return bytes(out)


def packed_tables() -> tuple[bytes, bytes]:
    """-> (the tables, the ColdFire's copy packed); checks the round trip."""
    data = tables()
    held = swapped(data)
    packed = pack(held)
    if unpack(packed, len(held)) != held or swapped(held) != data:
        raise SystemExit("the packed tables do not unpack to vox_data.bin")
    return data, packed


PACK_MAGIC = 0x5658504B                            # 'VXPK' (csrc/vx_load.c)


def cf_chunk() -> tuple[bytes, dict]:
    """-> (the platform CODE chunk's image at CF_PACKED, figures): 'VXPK', packed bytes, unpacked bytes, the tables'
    word sum (big-endian longs, as the ColdFire reads them), then the packed data."""
    data, packed = packed_tables()
    image = struct.pack(">4I", PACK_MAGIC, len(packed), len(data), word_sum(data)) + packed
    return image, {"tables": len(data), "packed": len(packed), "sum": word_sum(data),
                   "sha256": hashlib.sha256(data).hexdigest()}


FRAME_BYTES = 2688
PAYLOAD_BYTES = 2672                               # 668 DSP words: the most the load command takes
SEQ_TAG = 0x4C440000                               # 'LD' (csrc/vx_load.c)


def load_frame(dest: int, payload: bytes, seq: int) -> bytes:
    """One load frame as the DSP reads it (little-endian 32-bit words): 4 | count << 16, dest, sequence, sum, payload,
    zeros to 2,688 bytes. csrc/vx_load.c's queue_chunk builds the same frame in the ColdFire's 16-bit words."""
    words = len(payload) // 4
    head = struct.pack("<4I", 4 | words << 16, dest, SEQ_TAG | seq, word_sum(payload))
    return (head + payload).ljust(FRAME_BYTES, b"\0")


def load_frames(data: bytes | None = None) -> list[bytes]:
    """Every load frame the ColdFire sends, in order, as vx_load.c makes them: the tables in chunks of 2,672 bytes
    to TABLES_OFFSET on (sequences 1, 2, ...), then the header to 0."""
    data = tables() if data is None else data
    out, seq = [], 0
    for at in range(0, len(data), PAYLOAD_BYTES):
        seq = (seq + 1) & 0xFFFF
        out.append(load_frame(TABLES_OFFSET + at, data[at:at + PAYLOAD_BYTES], seq))
    seq = (seq + 1) & 0xFFFF
    out.append(load_frame(0, header(data), seq))
    return out


def main() -> int:
    data, packed = packed_tables()
    print(f"vox_data.bin ({DATA_BUILD}) {len(data):,} B, word sum 0x{word_sum(data):08X}; packed {len(packed):,} B "
          f"({len(data) / len(packed):.1f}x); round trip exact")
    print(f"DSP: header at 0x{AREA:08X}, tables 0x{AREA + TABLES_OFFSET:08X}..0x{AREA + TABLES_OFFSET + len(data):08X}, "
          f"area end 0x{AREA + AREA_BYTES:08X}, stores from 0x{STORE:08X}")
    return 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    raise SystemExit(main())
