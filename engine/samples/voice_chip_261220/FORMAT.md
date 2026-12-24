# Voyce's sound bank: file format, version 1 (2026-12-20)

Four files, `part1.vsb` to `part4.vsb`, one for each update. All numbers are big-endian, as the ColdFire reads them. Made and read back by `vc_bank.py`; the decoders are `vc_codec.py` (the meaning) and `vc_decode.c` (the same in C).

## A file

| Bytes | What |
|---|---|
| 0..3 | `VSB1` |
| 4..5 | part number, 1 to 4 |
| 6..7 | number of pieces, N |
| 8..11 | length of the whole file |
| 12..15 | CRC-32 (the zlib one) of everything from byte 28 to the end |
| 16..19 | version of the sounds, now 1 |
| 20..27 | 0 |
| 28.. | N piece headers of 72 bytes, then the pieces' data |

A part stands alone: no piece refers to another part. Scat is whole in part 1, Scat F in part 2, Bass and Classic in part 3. **Choir is spread over all four**, so it needs all four.
A sound that one singer borrows from another is stored again under the borrower's name, so nothing is looked up in another part.

## A piece header (72 bytes)

| Bytes | What |
|---|---|
| 0..7 | name, filled with zeros: singer, kind (`v` `c` `s`), sound. `m2va48` is singer m2's vowel "a" recorded near note 48; `m2cL` his L; `m2sendP` his closing P. `cl` is Classic |
| 8 | kind: 0 vowel, 1 consonant, 2 one-shot (played once as recorded) |
| 9 | bits a sample: 4 or 8 |
| 10 | 4 bits: the step table's first place |
| 11 | number of pulse places, M |
| 12..13 | number of samples, S (24,000 a second) |
| 14..15 | where the vowel starts, in half samples |
| 16..17 | how long the consonant sounds before the vowel, in half samples |
| 18..19 | consonants: the level of its unvoiced part, 4096 = 1 |
| 20..23 | where the data starts, from the start of the file |
| 24..27 | 8 bits: the scale of the byte table |
| 28..31 | float: the middle pulse period, in samples (0: none) |
| 32..35 | float: the piece's own gain |
| 36..53 | nine levels, 4096 = 1: how loud the piece must be played when it is moved up or down by so much (ten steps to a factor of ten in pitch) |
| 54..69 | 4 bits: eight prediction numbers, signed, 4096 = 1 |
| 70..71 | 0 |

## A piece's data

1. M pulse places of 3 bytes: a 16-bit number (bit 15: voiced; bits 0 to 14: distance from the last place in 1/16 sample), then one byte (vowels: the singer's own slow drift in 1/2048, signed; consonants: half the pulse period in samples).
2. A zero byte if 3 x M is odd.
3. The sound: 4 bits a sample, two a byte, low half first; or 8 bits a sample.
4. Zeros up to the next multiple of 4.

## Decoding

**4 bits.** `y` before the first sample is 0. For each code q from -8 to 7:

```
p = (a[0]*y[n-1] + ... + a[7]*y[n-8] + 2048) >> 12
y = limit16(p + (((2q + 1) * STEP[i]) >> 4))
i = limit(i + MOVE[|2q + 1| >> 1], 0, 255)
```

`STEP[i] = max(i + 1, round(1.5 * 1.0415^i))`, 256 numbers. `MOVE = -2 -2 -2 -2 3 4 11 13`. Shifts round down. Every sum fits in 32 bits; the encoder stops if one would not.

**8 bits (Classic).** `s = MU[byte] + ((3482*s + 2048) >> 12)`, `y = limit16((s + 4) >> 3)`. `MU` is the mu-law curve times the scale in the header (`mu_table()`).

Both tables must be shipped as whole numbers (`vc_tables.h`, written by `check_codec.py`), not worked out on the chip.
The encoder can improve later without changing this format.
