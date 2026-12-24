"""VOX's own SYN pages on the ColdFire: five pages of eight knobs, their labels, long names,
value texts, ranges and defaults, the LFO destination list's order, and the MIDI knob map.

Stage 5.4 of docs/vox_dsp_build_plan.md (2026-12-15).

**Source.** Copied from dnfw's `src/dnfw/waverider/pages.py` (angellinares/dn2_firmware_explore,
commit 3e0a73f931, AGPL-3.0-or-later; `external/dn2_firmware_explore`, never edited) and cut down.
Every firmware address, every hook site and the hook routines' logic are dnfw's (their evidence is
in dnfw's docs/waverider-m7-pages.md, waverider-m10-move.md, waverider-midi.md,
waverider-pages34.md, waverider-shape.md, waverider-knob-travel.md). See CREDITS.md.

**Where it diverges from Waverider's:**
- No C page renderer (dnfw's csrc/waverider/page.c, its wave picture, its +Drive pool names, its
  redraw poll): VOX pages are drawn by the stock SYN grid, as Waverider's were in its Milestone 7.
  So no GCC is needed, only the m68k assembler. The page-3 arm (`vx_grid9`) sends a VOX track to the
  stock grid instead of WaveTone's page-3 grid.
- No TBL hooks (`wr_turn`, `wr_head`, the pool's range): VOX has no wavetable pool.
- VOX's 40 knobs, labels, long names, ranges and defaults (from the owner's decided presets:
  `engine/reference/presets.py` "VOX" = the model's defaults), value names for LANG, BANK, TYPE, and
  SYL named by the active track's BANK (an assembly formatter reading the sound's BANK word);
  plain knobs print their coarse value 0..127, PTCH prints semitones from centre.
- The LFO destination list puts the owner's priority knobs first (SYL VOWL SCAN SIZE AIR PTCH,
  CLAUDE.md "LFO-destination priority"), then the rest in page and knob order. The "1A " page/knob
  prefix is kept, as Waverider shows it.
- Identifiers renamed wr_ -> vx_.

The knob-to-slot map is the spec's (docs/vox_engine_spec.md "Audit fixes and slot map"); each
slot's record id was read from stock 1.11's record table (0x401F7F94 + 60 id, the slot field at +4):
see SLOT_RECORD below. Pure: builds assembly source; vox_coldfire.compose assembles and places it.
"""

from __future__ import annotations

import csv
import pathlib
import sys

PROJECT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "engine" / "reference"))
import presets as P             # noqa: E402  (the owner's accepted presets; VOX = the model's defaults)

LOAD = 0x4670A000                 # RAM above BSS, Waverider's chunk address (dnfw pages.LOAD)
CHUNK_END = 0x46710000            # the platform runtime starts here (dnfw pages.C_END)
ACTIVE_TRACK = 0x42431A6C         # byte: the UI's active track, 0..15
KIT_POINTER = 0x800052A0          # the live kit; sound t at + 52 + 1163 t
SOUND_BASE, SOUND_STRIDE, SOUND_TYPE = 52, 1163, 0xDE
SOUND_VALUES = 20                 # a sound's value array: + 20 + 2 slot, big-endian u16 (dnfw page.c sound_value)
NEW_TYPE, CLONE = 5, 1
GET_SHORT_NAME = 0x400372DA
EMPTY_PAGE = 0x42432BD4
TAG = 10
GRID = 0x40017428                 # the stock grid: (view, canvas)
GRID9 = 0x400175E4                # WaveTone's page-3 grid (page id 9)
ICON_PAGE = 7
ICON_SKIP = 0x400182C6
FORMAT_S = 0x40219C2D             # "%s"
RECORD_TABLE = 0x401F7F94
SPRINTF = 0x40000E82
SET_CTX = 0x46A60000              # the setter's mark (dnfw pages.SET_CTX; RAM, declared by the mod)
SET_WR, SET_OTHER = 0x57520005, 0x5752FFFF
SETTER, SETTER_SLOT = 0x40038E88, 0x401DB830
KNOB_DESC_SITE, KNOB_DESC = 0x40067574, 0x400C2418
SHORT_LIST_LIKE = 200             # FM Tone's ALGO: the stock short list whose knob travel they copy
PLAIN_LIKE = 212                  # FM Tone's A Env Attack: a stock 0..127 control; every other VOX knob turns like it
                                  # (dnfw docs/waverider-knob-travel.md: the borrowed records' own travel varies)

TITLES = ("VOICE", "ARTIC", "TIMBR", "ENSMB", "MOTN")   # not drawn (dnfw pages.TITLES note)
SUBTITLE = "VOX"

# sound slot -> stock record id (read from stock 1.11's record table; WaveTone's 238..262 hold slots
# 25..49 out of order; FM Tone's 227..234, 208..211, 235..237 hold 50..64, as Waverider borrows them)
SLOT_RECORD = {25: 238, 26: 239, 27: 247, 28: 246, 29: 240, 30: 241, 31: 242, 32: 243, 33: 251, 34: 250,
               35: 244, 36: 245, 37: 248, 38: 252, 39: 249, 40: 253, 41: 254, 42: 255, 43: 256, 44: 257,
               45: 258, 46: 259, 47: 260, 48: 261, 49: 262, 50: 227, 51: 228, 52: 229, 53: 230, 54: 231,
               55: 232, 56: 233, 57: 234, 58: 208, 59: 209, 60: 210, 61: 211, 62: 235, 63: 236, 64: 237}

# sound slot -> VOX knob (docs/vox_engine_spec.md "Audit fixes and slot map"; engine/c/vox_voice.c VXF_SLOT_KNOB;
# tools/vox_asm/gen_frames.py SLOTS)
SLOT_KNOB = dict(zip(range(25, 65), (
    "LANG BANK SYL TYPE AIR ATK GLID TAIL VIB VRAT SCOP RAND "      # 25-36
    "SRC ROBO NASL QUAL PSPR FSPR TSPR VSPR DRFT SCAN LOOP "        # 37-47
    "PTCH SIZE VOWL CONS VELO RATE TENS TILT RES VDLY "             # 48-57
    "FRY GRWL OPEN WNDR STRK SLOP AGE").split()))                   # 58-64
KNOB_SLOT = {k: s for s, k in SLOT_KNOB.items()}
KNOB_RECORD = {k: SLOT_RECORD[s] for s, k in SLOT_KNOB.items()}

# the pages (CLAUDE.md "Machine"; owner-decided labels, 2026-12-10, ref v0.15)
PAGE_KNOBS = (
    ("LANG", "BANK", "SYL", "TYPE", "SIZE", "AIR", "CONS", "VELO"),     # P1 VOICE
    ("ATK", "GLID", "TAIL", "RATE", "VIB", "VRAT", "VDLY", "SCOP"),     # P2 ARTICULATION
    ("SRC", "ROBO", "TENS", "TILT", "RES", "NASL", "PTCH", "QUAL"),     # P3 TIMBRE
    ("PSPR", "FSPR", "TSPR", "VSPR", "AGE", "DRFT", "STRK", "SLOP"),    # P4 ENSEMBLE
    ("SCAN", "VOWL", "LOOP", "RAND", "FRY", "GRWL", "OPEN", "WNDR"),    # P5 MOTION
)
PAGES = tuple(tuple(KNOB_RECORD[k] for k in page) for page in PAGE_KNOBS)
LABELS = {KNOB_RECORD[k]: k for page in PAGE_KNOBS for k in page}
MINI_LABELS: dict[int, str] = {}  # the DEST cell falls back to LABELS (every VOX label is unique)

LONG_NAME_OF = {
    "LANG": "Language", "BANK": "Bank", "SYL": "Syllable", "TYPE": "Voice Type", "SIZE": "Tract Size",
    "AIR": "Air", "CONS": "Consonants", "VELO": "Velocity Depth",
    "ATK": "Attack", "GLID": "Vowel Glide", "TAIL": "Tail", "RATE": "Rate", "VIB": "Vibrato Depth",
    "VRAT": "Vibrato Rate", "VDLY": "Vibrato Delay", "SCOP": "Scoop",
    "SRC": "Source Shape", "ROBO": "Robot", "TENS": "Tension", "TILT": "Tilt", "RES": "Resonance",
    "NASL": "Nasal", "PTCH": "Pitch", "QUAL": "Quality",
    "PSPR": "Pitch Spread", "FSPR": "Formant Spread", "TSPR": "Timing Spread", "VSPR": "Vibrato Spread",
    "AGE": "Age", "DRFT": "Drift", "STRK": "Size Tracking", "SLOP": "Sloppiness",
    "SCAN": "Vowel Scan", "VOWL": "Vowel Lean", "LOOP": "Syllable Loop", "RAND": "Random Syllable",
    "FRY": "Fry", "GRWL": "Growl", "OPEN": "Vowel Bloom", "WNDR": "Formant Wander",
}
LONG_NAMES = {KNOB_RECORD[k]: n for k, n in LONG_NAME_OF.items()}

# value names (docs/vox_engine_spec.md; CLAUDE.md "Language and banks"); index = the coarse value
LANG_NAMES = ("RAW", "EN", "FR", "IT", "JA", "DE", "RU")
TYPE_NAMES = ("DEEP", "MALE", "FEM", "HIGH", "CHLD", "CHOR")


def _banks_and_syllables():
    """BANK names and SYL display names (data/banks/syllables.csv, 16 banks x 32, each name <= 4 ASCII chars)."""
    rows = list(csv.DictReader(open(PROJECT / "data" / "banks" / "syllables.csv", encoding="utf-8")))
    banks: list[str] = []
    syl: dict[str, list[str]] = {}
    for r in rows:
        num, name = r["Bank"].split(" ", 1)
        if name not in syl:
            if int(num) != len(banks) + 1:
                raise ValueError(f"syllables.csv: bank {r['Bank']!r} out of order")
            banks.append(name)
            syl[name] = []
        if int(r["SYL"]) != len(syl[name]) + 1:
            raise ValueError(f"syllables.csv: {r['Bank']} SYL {r['SYL']} out of order")
        syl[name].append(r["Display"])
    if len(banks) != 16 or any(len(v) != 32 for v in syl.values()):
        raise ValueError("syllables.csv is not 16 banks x 32 syllables")
    for b in banks:
        for n in syl[b]:
            if not (1 <= len(n) <= 5 and n.isascii() and '"' not in n and "\\" not in n):
                raise ValueError(f"syllable name {n!r} does not fit")
    return tuple(banks), tuple(tuple(syl[b]) for b in banks)


BANK_NAMES, SYL_NAMES = _banks_and_syllables()
VALUE_NAMES = {KNOB_RECORD["LANG"]: LANG_NAMES, KNOB_RECORD["BANK"]: BANK_NAMES,
               KNOB_RECORD["TYPE"]: TYPE_NAMES}
SYL_ID, BANK_SLOT = KNOB_RECORD["SYL"], KNOB_SLOT["BANK"]
PTCH_ID, QUAL_ID = KNOB_RECORD["PTCH"], KNOB_RECORD["QUAL"]
COARSE_RANGE = {"LANG": (0, len(LANG_NAMES) - 1), "BANK": (0, 15), "SYL": (1, 32),
                "TYPE": (0, len(TYPE_NAMES) - 1), "QUAL": (3, 5)}

# knob name -> preset key in engine/reference (vox_ref.knob_defaults / presets.PRESETS)
_PRESET_KEY = {k: k.lower() for k in SLOT_KNOB.values()}


def knob_word(knob: str, k) -> int:
    """A knob value (the model's units) -> its 16-bit sound word, the encoding of tools/vox_asm/gen_frames.py
    `word` and the decode of engine/c/vox_voice.c `vx_frame_note`: plain round(k x 32768), PTCH 0x4000 +
    round((k - 0.5) x 32512), LANG TYPE QUAL BANK SYL value << 8."""
    if knob in COARSE_RANGE:
        return int(k) << 8
    if knob == "PTCH":
        return max(0, min(0x7F00, 0x4000 + round((k - 0.5) * 32512)))
    return max(0, min(0x7F00, round(k * 32768)))


def preset_words(name: str = "VOX", bank: int = 0, syl: int = 1) -> dict[int, int]:
    """sound slot -> word for a preset of engine/reference/presets.py (BANK and SYL are not preset knobs)."""
    k = P.preset(name)
    out = {}
    for slot, knob in SLOT_KNOB.items():
        if knob == "BANK":
            out[slot] = bank << 8
        elif knob == "SYL":
            out[slot] = syl << 8
        else:
            out[slot] = knob_word(knob, k[_PRESET_KEY[knob]])
    return out


DEFAULTS = preset_words("VOX")          # what the build writes: the VOX preset (= the model's defaults)


def ranges() -> dict[int, tuple[int, int, int]]:
    """record id -> (min, max, default) as the limits getter returns them, for all 40 VOX records."""
    out = {}
    for slot, knob in SLOT_KNOB.items():
        rid = SLOT_RECORD[slot]
        if knob in COARSE_RANGE:
            lo, hi = COARSE_RANGE[knob]
            out[rid] = (lo << 8, hi << 8, DEFAULTS[slot])
        else:
            out[rid] = (0, 0x7F00, DEFAULTS[slot])
    for rid, (lo, hi, d) in out.items():
        if not lo <= d <= hi:
            raise ValueError(f"record {rid}: default {d:#x} outside {lo:#x}..{hi:#x}")
    return out


RANGES = ranges()
PLAIN_IDS = tuple(rid for rid in RANGES if rid not in VALUE_NAMES and rid not in (SYL_ID, PTCH_ID))
SHORT_LISTS = tuple(sorted(set(VALUE_NAMES) | {QUAL_ID, SYL_ID}))   # LANG BANK TYPE QUAL SYL turn as stock's ALGO does

# LFO destination order: the owner's priority first, then page and knob order
PRIORITY = ("SYL", "VOWL", "SCAN", "SIZE", "AIR", "PTCH")


def sort_keys() -> dict[int, int]:
    keys = {KNOB_RECORD[k]: i for i, k in enumerate(PRIORITY)}
    for p, ids in enumerate(PAGES):
        for k, rid in enumerate(ids):
            keys.setdefault(rid, 100 + 8 * p + k)
    return keys


# MIDI: dnfw's knob-place map, unchanged (pages 1..4 stock CCs 40..77 and NRPN 1:73..104; page 5 its own)
MIDI_CC = (tuple(range(40, 48)), tuple(range(48, 56)), tuple(range(56, 64)), tuple(range(70, 78)),
           (12, 15, 35, 36, 37, 83, 93, 119))
MIDI_NRPN_BASES = (128 + 73, 128 + 81, 128 + 89, 128 + 97, 128 + 112)

# the sound slots answered by vx_slot_id (FM Tone's records on a VOX sound), as Waverider's SLOT_RUNS
SLOT_RUNS = ((50, 227, 8), (58, 208, 4), (62, 235, 3))

C_SOURCE = pathlib.Path(__file__).resolve().parent / "csrc" / "vx_page.c"
C_ENTRY = "vx_page_draw"
C_LOAD = LOAD + 0x2800            # the C renderer, after this module's assembly (checked by vox_coldfire)
GRID_SITE = 0x40018214            # the SYN page draw's call of the stock grid (dnfw coldfire.GRID_SITE)
KIND = {"PLAIN": 0, "NAMES": 1, "SYL": 2, "QUAL": 3, "PTCH": 4}


def c_header() -> str:
    """vx_gen.h for csrc/vx_page.c: per cell (page x 8 + knob) the record id, label, kind, list, range."""
    lists = list(VALUE_NAMES)                       # LANG BANK TYPE record ids, in this order
    cells = [(rid, k) for page in PAGE_KNOBS for k in page for rid in (KNOB_RECORD[k],)]
    def kind(rid):
        if rid in VALUE_NAMES:
            return KIND["NAMES"]
        return {SYL_ID: KIND["SYL"], QUAL_ID: KIND["QUAL"], PTCH_ID: KIND["PTCH"]}.get(rid, KIND["PLAIN"])
    q = lambda t: '"' + t + '"'
    out = [f"#define VX_PAGES {len(PAGES)}"]
    out += [f"#define VX_{n} {v}" for n, v in KIND.items()]
    out += [f"#define VX_BANK_ID {KNOB_RECORD['BANK']}",
            f"#define VX_PTCH_CELL {[r for r, _ in cells].index(PTCH_ID)}",
            "typedef unsigned int u32;", "typedef unsigned short u16;", "typedef unsigned char u8;",
            "static const unsigned short vx_ids[40] = {" + ", ".join(str(r) for r, _ in cells) + "};",
            "static const char vx_labels[40][6] = {" + ", ".join(q(k) for _, k in cells) + "};",
            "static const unsigned char vx_kind[40] = {" + ", ".join(str(kind(r)) for r, _ in cells) + "};",
            "static const unsigned char vx_list[40] = {" + ", ".join(str(lists.index(r) if r in lists else 0) for r, _ in cells) + "};",
            "static const int vx_range[40][3] = {" + ", ".join("{%d, %d, %d}" % RANGES[r] for r, _ in cells) + "};"]
    for i, rid in enumerate(lists):
        out.append(f"static const char *const vx_names_{i}[] = {{" + ", ".join(q(n) for n in VALUE_NAMES[rid]) + "};")
    out.append("static const char *const *const vx_names[] = {" + ", ".join(f"vx_names_{i}" for i in range(len(lists))) + "};")
    out.append("static const int vx_count[] = {" + ", ".join(str(len(VALUE_NAMES[r])) for r in lists) + "};")
    out.append("static const char vx_syl[16][32][6] = {" + ",\n ".join(
        "{" + ", ".join(q(n) for n in SYL_NAMES[b]) + "}" for b in range(16)) + "};")
    return "\n".join(out) + "\n"


LABELS_OUT = ("is_vx", "vx_count", "vx_page", "vx_label", "vx_long", "vx_icons", "vx_grid", "vx_grid9",
              "vx_fmt", "vx_vfmt", "vx_range", "vx_slot_id", "descriptors",
              "vx_group", "vx_group_displaced", "vx_tie", "vx_list_name", "vx_minilabel",
              "vx_cc_id", "vx_nrpn_id", "vx_set", "vx_out_nrpn", "vx_out_cc", "vx_out_lsb",
              "vx_knob_desc", "vx_num_fmt", "vx_ptch_fmt", "vx_syl_fmt")


def midi_rows() -> list[tuple[int, int, int]]:
    return [(rid, MIDI_NRPN_BASES[page] + knob, MIDI_CC[page][knob])
            for page, ids in enumerate(PAGES) for knob, rid in enumerate(ids) if rid]


def _rep(label: str, text: str) -> str:
    """A std::string with libstdc++'s old-ABI header in front (dnfw pages._rep)."""
    return (f"    .align 2\n    .long {len(text)}, {len(text)}, -1\n"
            f'{label}: .asciz "{text}"')


def slot_id_runs(slot_at: int) -> str:
    lines = []
    for k, (first, record, count) in enumerate(SLOT_RUNS):
        last = k == len(SLOT_RUNS) - 1
        head = f"{k + 3}:  " if k else "    "
        lines += [f"{head}move.l  %sp@({slot_at}),%d0",
                  f"    subi.l  #{first},%d0",
                  f"    moveq   #{count - 1},%d1",
                  "    cmp.l   %d0,%d1",
                  f"    bcs.s   {'9f' if last else str(k + 4) + 'f'}",
                  f"    addi.l  #{record},%d0"]
        if not last:
            lines.append("    bra.s   6f")
    return "\n".join(lines)


def check() -> list[str]:
    """Static checks of the tables; returns the problems (empty = fine)."""
    out = []
    if sorted(r for p in PAGES for r in p) != sorted(SLOT_RECORD.values()):
        out.append("the pages do not hold each of the 40 records exactly once")
    for rid, lab in LABELS.items():
        if not (1 <= len(lab) <= 4 and lab.isascii()):
            out.append(f"label {lab!r} is not 1-4 ASCII characters")
    for rid, n in LONG_NAMES.items():
        if len(n) > 15:
            out.append(f"long name {n!r} is longer than 15 characters (stock's longest is 15)")
    for names in (*VALUE_NAMES.values(), *SYL_NAMES):
        for n in names:
            if len(n) > 5:
                out.append(f"value name {n!r} is longer than 5 characters")
    if len(DEFAULTS) != 40:
        out.append("not 40 defaults")
    return out


def source(page_draw: int) -> str:
    """The chunk's assembly (GNU as, ColdFire), linked at LOAD. PAGE_DRAW: csrc/vx_page.c's vx_page_draw."""
    table = "\n".join(f"    .long {rid}, lab_{rid}" for rid in LABELS)
    strings = "\n".join(f'lab_{rid}: .asciz "{name}"' for rid, name in LABELS.items())
    short_table = "\n".join(f"    .long {rid}" for rid in SHORT_LISTS)
    plain_table = "\n".join(f"    .long {rid}" for rid in LABELS if rid not in SHORT_LISTS)
    midi_table = "\n".join(f"    .long {rid}, {nrpn}, {cc}" for rid, nrpn, cc in midi_rows())
    long_table = "\n".join(f"    .long {60 * rid}, long_{rid}" for rid in LONG_NAMES)
    long_strings = "\n".join(f'long_{rid}: .asciz "{name}"' for rid, name in LONG_NAMES.items())
    key_table = "\n".join(f"    .long {rid}, {8 * p + k}" for p, entries in enumerate(PAGES)
                          for k, rid in enumerate(entries) if rid)
    sort_table = "\n".join(f"    .long {rid}, {key}" for rid, key in sort_keys().items())
    page_data = "\n".join(f"    .long title_{k}, subtitle\n    .long {', '.join(str(e) for e in entries)}\n"
                          f"    .long {TAG}" for k, entries in enumerate(PAGES))
    # fmt rows: id x 60 -> a {names, count} pair; a negative count makes the first word a formatter f(buffer, value)
    fmt_table = "\n".join([f"    .long {60 * rid}, pair_{rid}" for rid in VALUE_NAMES]
                          + [f"    .long {60 * rid}, pair_num" for rid in PLAIN_IDS + (QUAL_ID,)
                             if rid not in VALUE_NAMES]
                          + [f"    .long {60 * PTCH_ID}, pair_ptch", f"    .long {60 * SYL_ID}, pair_syl"])
    fmt_pairs = "\n".join([f"pair_{rid}: .long names_{rid}, {len(names)}" for rid, names in VALUE_NAMES.items()]
                          + ["pair_num: .long vx_num_fmt, -1", "pair_ptch: .long vx_ptch_fmt, -1",
                             "pair_syl: .long vx_syl_fmt, -1"])
    name_lists = "\n".join(f"names_{rid}:\n" + "\n".join(f"    .long name_{rid}_{k}" for k in range(len(names)))
                           for rid, names in VALUE_NAMES.items())
    name_strings = "\n".join(f'name_{rid}_{k}: .asciz "{n}"' for rid, names in VALUE_NAMES.items()
                             for k, n in enumerate(names))
    syl_list = "\n".join(f"    .long syl_{b}_{s}" for b in range(16) for s in range(32))
    syl_strings = "\n".join(f'syl_{b}_{s}: .asciz "{SYL_NAMES[b][s]}"' for b in range(16) for s in range(32))
    range_table = "\n".join(f"    .long {rid}, range_{rid}" for rid in RANGES)
    range_values = "\n".join(f"range_{rid}: .long {lo}, {hi}, {d}" for rid, (lo, hi, d) in RANGES.items())
    bank_at = SOUND_BASE + SOUND_VALUES + 2 * BANK_SLOT
    return f"""
| -- is the active track a VOX? d0 = 1 if so, else 0; every other register kept (dnfw is_wr)
is_vx:
    move.l  %a0,%sp@-
    move.l  %d1,%sp@-
    moveq   #0,%d1
    move.b  {ACTIVE_TRACK:#010x},%d1
    mulu.w  #{SOUND_STRIDE},%d1
    movea.l {KIT_POINTER:#010x},%a0
    adda.l  %d1,%a0
    mvs.b   %a0@({SOUND_BASE + SOUND_TYPE}),%d1
    moveq   #0,%d0
    subq.l  #{NEW_TYPE},%d1
    bne.s   1f
    moveq   #1,%d0
1:  move.l  %sp@+,%d1
    movea.l %sp@+,%a0
    rts

| -- 0x400c24d2 pages(type), by jsr: a VOX track has {len(PAGES)} pages; otherwise type 5 reads as WaveTone
vx_count:
    bsr.w   is_vx
    tst.l   %d0
    beq.s   1f
    addq.l  #4,%sp
    moveq   #{len(PAGES)},%d0
    rts
1:  move.l  %sp@(8),%d0
    moveq   #{NEW_TYPE},%d1
    cmp.l   %d0,%d1
    bne.s   2f
    moveq   #{CLONE},%d0
2:  moveq   #4,%d1
    rts

| -- 0x400c24ee page(type, n), from 0x400c24f2 by jsr: VOX's descriptor n, or the stock empty page
vx_page:
    bsr.w   is_vx
    tst.l   %d0
    beq.s   3f
    move.l  %sp@(16),%d0
    moveq   #{len(PAGES)},%d1
    cmp.l   %d1,%d0
    bcs.s   1f
    move.l  #{EMPTY_PAGE:#010x},%d0
    bra.s   2f
1:  moveq   #44,%d1
    mulu.w  %d1,%d0
    addi.l  #descriptors,%d0
2:  addq.l  #4,%sp
    move.l  %sp@+,%d2
    rts
3:  move.l  %sp@(12),%d1
    move.l  %sp@(16),%d0
    subq.l  #{NEW_TYPE},%d1
    bne.s   4f
    moveq   #{CLONE},%d1
    rts
4:  addq.l  #{NEW_TYPE},%d1
    rts

| -- the SYN page's label fetch at 0x40064622: VOX's label, else the stock getShortName (tail jump)
vx_label:
    bsr.w   is_vx
    tst.l   %d0
    beq.s   9f
    move.l  %sp@(8),%d0
    lea     labels,%a0
1:  move.l  %a0@+,%d1
    beq.s   9f
    cmp.l   %d0,%d1
    beq.s   2f
    addq.l  #4,%a0
    bra.s   1b
2:  move.l  %a0@,%d0
    rts
9:  jmp     {GET_SHORT_NAME:#010x}

| -- the LFO page's DEST cell at 0x400c267c (dnfw wr_minilabel; VOX has no separate mini labels)
vx_minilabel:
    movea.l %sp@+,%a1
    movea.l %a0@(0x30,%d2:l),%a0
    move.l  %d0,%sp@-
    move.l  %d1,%sp@-
    move.l  %a0,%sp@-
    bsr.w   is_vx
    tst.l   %d0
    beq.s   8f
    move.l  %sp@(8),%d0
    lsr.l   #2,%d0
    lea     labels,%a0
1:  move.l  %a0@+,%d1
    beq.s   8f
    cmp.l   %d0,%d1
    beq.s   2f
    addq.l  #4,%a0
    bra.s   1b
2:  move.l  %a0@,%sp@
8:  movea.l %sp@+,%a0
    move.l  %sp@+,%d1
    move.l  %sp@+,%d0
    move.l  %a0,%sp@-
    move.l  #{FORMAT_S:#010x},%sp@-
    jmp     %a1@

| -- the long-name getter at 0x400365f2: VOX's long name on a VOX track (dnfw wr_long)
vx_long:
    movea.l %a0@(40,%d1:l),%a1
    bsr.w   is_vx
    tst.l   %d0
    beq.s   9f
    lea     long_names,%a0
1:  move.l  %a0@+,%d0
    beq.s   9f
    cmp.l   %d0,%d1
    beq.s   2f
    addq.l  #4,%a0
    bra.s   1b
2:  movea.l %a0@,%a1
9:  movea.l %sp@+,%a0
    move.l  %a1,%sp@-
    move.l  %d2,%sp@-
    jmp     %a0@

| -- vx_key: d0 = a record id -> its place on the pages (page x 8 + knob), -1 if not on them
vx_key:
    move.l  %d1,%sp@-
    move.l  %a0,%sp@-
    lea     key_table,%a0
1:  move.l  %a0@+,%d1
    beq.s   2f
    cmp.l   %d1,%d0
    beq.s   3f
    addq.l  #4,%a0
    bra.s   1b
2:  moveq   #-1,%d0
    bra.s   4f
3:  move.l  %a0@,%d0
4:  movea.l %sp@+,%a0
    move.l  %sp@+,%d1
    tst.l   %d0
    rts

| -- vx_sortkey: d0 = a record id -> 1000 + its sort key (priority knobs first, then page order),
| or the entry itself for any other record. d1 kept. (dnfw wr_sortkey, with VOX's own order)
vx_sortkey:
    move.l  %d1,%sp@-
    move.l  %a0,%sp@-
    lea     sort_table,%a0
1:  move.l  %a0@+,%d1
    beq.s   3f
    cmp.l   %d1,%d0
    beq.s   2f
    addq.l  #4,%a0
    bra.s   1b
2:  move.l  %a0@,%d0
    add.l   #1000,%d0
3:  movea.l %sp@+,%a0
    move.l  %sp@+,%d1
    rts

| -- the destination list's group getter 0x400dbce8 (dnfw wr_group)
vx_group:
    bsr.w   is_vx
    tst.l   %d0
    beq.s   9f
    move.l  %sp@(4),%d0
    bsr.s   vx_key
    bmi.s   9f
    moveq   #1,%d0
    rts
vx_group_displaced:
9:  move.l  %sp@(4),%d0
    cmpi.l  #321,%d0
    jmp     0x400dbcf2

| -- the sort comparator's tie-break at 0x400390d0 (dnfw wr_tie)
vx_tie:
    bsr.w   is_vx
    tst.l   %d0
    beq.s   1f
    move.l  %d3,%d0
    bsr.s   vx_sortkey
    move.l  %d0,%sp@-
    move.l  %d2,%d0
    bsr.s   vx_sortkey
    cmp.l   %sp@+,%d0
    sgt     %d0
    bra.s   2f
1:  cmp.l   %d3,%d2
    sgt     %d0
2:  addq.l  #4,%sp@
    rts

| -- the list's name text at 0x40105af2: "1A " + the name on a VOX track (dnfw wr_list_name)
vx_list_name:
    movea.l %sp@+,%a1
    move.l  %a1,%sp@-
    move.l  %d0,%sp@-
    move.l  %d1,%sp@-
    move.l  %a0,%sp@-
    move.l  %sp@(80),%sp@
    bsr.w   is_vx
    tst.l   %d0
    beq.s   8f
    move.l  %d2,%d0
    bsr.w   vx_key
    bmi.s   8f
    move.l  %d0,%d1
    lsr.l   #3,%d1
    add.l   #49,%d1
    lea     list_buf,%a0
    move.b  %d1,%a0@+
    and.l   #7,%d0
    add.l   #65,%d0
    move.b  %d0,%a0@+
    move.b  #32,%a0@+
    movea.l %sp@(80),%a1
    moveq   #59,%d1
2:  move.b  %a1@+,%d0
    move.b  %d0,%a0@+
    beq.s   3f
    subq.l  #1,%d1
    bne.s   2b
    clr.b   %a0@
3:  lea     list_buf,%a0
    move.l  %a0,%sp@
8:  movea.l %sp@+,%a0
    move.l  %sp@+,%d1
    move.l  %sp@+,%d0
    movea.l %sp@+,%a1
    move.l  %a0,%sp@-
    move.l  #0x4021f244,%sp@-
    jmp     %a1@

| -- the SYN page draw at 0x4001821e: no WaveTone oscillator icons on a VOX track (dnfw wr_icons)
vx_icons:
    bsr.w   is_vx
    tst.l   %d0
    bne.s   3f
    moveq   #{ICON_PAGE},%d0
    cmp.l   %d3,%d0
    beq.s   2f
1:  move.l  #{ICON_SKIP:#010x},%sp@
2:  rts
3:  bra.s   1b

| -- the SYN page draw at 0x40018214 (push the canvas and the view, call the stock grid, pop): a VOX
| track's page is drawn by vx_page_draw (csrc/vx_page.c), any other track's by the stock grid (dnfw wr_grid)
vx_grid:
    move.l  %d2,%sp@-
    move.l  %a2,%sp@-
    bsr.w   is_vx
    tst.l   %d0
    beq.s   1f
    jsr     {page_draw:#010x}
    addq.l  #8,%sp
    rts
1:  jsr     {GRID:#010x}
    addq.l  #8,%sp
    rts

| -- the same for the page-id-9 arm (WaveTone's page 3), by jsr at 0x40018208 (dnfw wr_grid9)
vx_grid9:
    move.l  %d2,%sp@-
    move.l  %a2,%sp@-
    bsr.w   is_vx
    tst.l   %d0
    beq.s   1f
    jsr     {page_draw:#010x}
    addq.l  #8,%sp
    rts
1:  jsr     {GRID9:#010x}
    addq.l  #8,%sp
    rts

| -- the value text 0x400c243c(id, value), at 0x400c2464 (dnfw wr_fmt, unchanged)
vx_fmt:
    movea.l %a0@(0x34,%d0:l),%a1
    move.l  %d0,%d1
vx_fmt_named:
    bsr.w   is_vx
    tst.l   %d0
    beq.s   9f
    lea     fmt_table,%a0
1:  move.l  %a0@+,%d0
    beq.s   9f
    cmp.l   %d0,%d1
    beq.s   2f
    addq.l  #4,%a0
    bra.s   1b
2:  movea.l %a0@,%a0
    move.l  %a0@(4),%d1
    beq.s   9f
    bmi.s   5f
    movea.l %a0@,%a0
    move.l  %sp@(4),%d0
    andi.l  #0xFFFF,%d0
    asr.l   #8,%d0
    bpl.s   3f
    moveq   #0,%d0
3:  cmp.l   %d1,%d0
    blt.s   4f
    move.l  %d1,%d0
    subq.l  #1,%d0
4:  lsl.l   #2,%d0
    move.l  %a0@(0,%d0:l),%sp@-
    pea     {FORMAT_S:#010x}
    move.l  %sp@(16),%sp@-
    jsr     {SPRINTF:#010x}
    lea     %sp@(12),%sp
    rts
5:  movea.l %a0@,%a0
    move.l  %sp@(4),%sp@-
    move.l  %sp@(12),%sp@-
    jsr     %a0@
    addq.l  #8,%sp
    rts
9:  movea.l %a1,%a0
    jmp     %a1@

| -- the parameter set's value text tail at 0x40036708 (dnfw wr_vfmt, unchanged)
vx_vfmt:
    movea.l %a2@(0x34),%a1
    move.l  %a2,%d1
    subi.l  #{RECORD_TABLE:#010x},%d1
    movem.l %sp@,%d2-%d4/%a2
    lea     %sp@(16),%sp
    bra.w   vx_fmt_named

| -- VOX's formatters, f(buffer, value): d0, d1, a0, a1 only.
| vx_num_fmt: a plain knob, its coarse value 0..127 (QUAL 3..5)
vx_num_fmt:
    move.l  %sp@(8),%d0
    andi.l  #0xFFFF,%d0
    lsr.l   #8,%d0
    bra.s   1f
| vx_ptch_fmt: PTCH, semitones from the centre (coarse - 64)
vx_ptch_fmt:
    move.l  %sp@(8),%d0
    andi.l  #0xFFFF,%d0
    lsr.l   #8,%d0
    moveq   #64,%d1
    sub.l   %d1,%d0
1:  move.l  %d0,%sp@-
    pea     fmt_d
    move.l  %sp@(12),%sp@-
    jsr     {SPRINTF:#010x}
    lea     %sp@(12),%sp
    rts
| vx_syl_fmt: SYL's name in the active track's BANK (the sound's BANK word, read a byte at a time:
| a sound can sit at an odd address, dnfw page.c sound_value)
vx_syl_fmt:
    move.l  %sp@(8),%d0
    andi.l  #0xFFFF,%d0
    lsr.l   #8,%d0                       | SYL's coarse value, 1..32
    bne.s   1f
    moveq   #1,%d0
1:  moveq   #32,%d1
    cmp.l   %d1,%d0
    bls.s   2f
    move.l  %d1,%d0
2:  subq.l  #1,%d0
    moveq   #0,%d1
    move.b  {ACTIVE_TRACK:#010x},%d1
    mulu.w  #{SOUND_STRIDE},%d1
    movea.l {KIT_POINTER:#010x},%a0
    adda.l  %d1,%a0
    moveq   #0,%d1
    move.b  %a0@({bank_at}),%d1          | BANK's coarse value: the word's high byte
    cmpi.l  #15,%d1
    bls.s   3f
    moveq   #15,%d1
3:  lsl.l   #5,%d1                       | bank x 32
    add.l   %d1,%d0
    lsl.l   #2,%d0
    lea     syl_names,%a0
    move.l  %a0@(0,%d0:l),%sp@-
    pea     {FORMAT_S:#010x}
    move.l  %sp@(12),%sp@-
    jsr     {SPRINTF:#010x}
    lea     %sp@(12),%sp
    rts
fmt_d:  .asciz "%d"
    .align 2

| -- the limits getter 0x400dbff0(id), a0 = where {{min, max, default}} go (dnfw wr_range, unchanged)
vx_range:
    move.l  %sp@(8),%d1
    move.l  {SET_CTX:#010x},%d0
    cmpi.l  #{SET_WR:#010x},%d0
    beq.s   3f
    cmpi.l  #{SET_OTHER:#010x},%d0
    beq.s   9f
    bsr.w   is_vx
    tst.l   %d0
    beq.s   9f
3:
    lea     range_table,%a1
1:  move.l  %a1@+,%d0
    beq.s   9f
    cmp.l   %d0,%d1
    beq.s   2f
    addq.l  #4,%a1
    bra.s   1b
2:  movea.l %a1@,%a1
    move.l  %a1@+,%a0@
    move.l  %a1@+,%a0@(4)
    move.l  %a1@,%a0@(8)
    move.l  %a0,%d0
    addq.l  #4,%sp
    rts
9:  movea.l %sp@+,%a1
    move.l  %d2,%sp@-
    move.l  %sp@(8),%d1
    jmp     %a1@

| -- param_set_slot_to_id(slot, type, filter): the bus's ev_param_slot handler (dnfw wr_slot_id)
vx_slot_id:
{slot_id_runs(4)}
6:  move.l  %d0,%a0
    moveq   #{NEW_TYPE},%d1
    cmp.l   %sp@(8),%d1
    beq.s   2f
    moveq   #1,%d1
    cmp.l   %sp@(8),%d1
    bne.s   9f
    bsr.w   is_vx
    tst.l   %d0
    beq.s   9f
2:  move.l  %a0,%d0
    rts
9:  moveq   #0,%d0
    rts

| -- the SYN page encoder's knob descriptor (dnfw wr_knob_desc)
vx_knob_desc:
    bsr.w   is_vx
    tst.l   %d0
    beq.s   9f
    move.l  %sp@(4),%d1
    lea     short_lists,%a0
1:  move.l  %a0@+,%d0
    beq.s   3f
    cmp.l   %d0,%d1
    bne.s   1b
    pea     {SHORT_LIST_LIKE}
    jsr     {KNOB_DESC:#010x}
    addq.l  #4,%sp
    rts
| any other VOX knob: a stock 0..127 control's travel, whatever the borrowed record's own was
3:  lea     plain_knobs,%a0
4:  move.l  %a0@+,%d0
    beq.s   9f
    cmp.l   %d0,%d1
    bne.s   4b
    pea     {PLAIN_LIKE}
    jsr     {KNOB_DESC:#010x}
    addq.l  #4,%sp
    rts
9:  jmp     {KNOB_DESC:#010x}

    .align 2
short_lists:
{short_table}
    .long   0
plain_knobs:
{plain_table}
    .long   0

vx_obj_type:
    movea.l %a2@,%a0
    move.l  %a2,%sp@-
    movea.l %a0@(116),%a0
    jsr     %a0@
    addq.l  #4,%sp
    rts

| -- MIDI in: the bus's ev_param_cc and ev_param_nrpn handlers (dnfw wr_cc_id / wr_nrpn_id)
vx_cc_id:
    moveq   #8,%d1
    bra.s   1f
vx_nrpn_id:
    moveq   #4,%d1
1:  moveq   #15,%d0
    cmp.l   %sp@(4),%d0
    bcs.s   9f
    moveq   #{NEW_TYPE},%d0
    cmp.l   %sp@(8),%d0
    bne.s   9f
    move.l  %sp@(16),%d0
    lea     midi_rows,%a0
2:  tst.l   %a0@
    beq.s   9f
    cmp.l   %a0@(0,%d1:l),%d0
    beq.s   3f
    lea     %a0@(12),%a0
    bra.s   2b
3:  move.l  %a0@,%d0
    rts
9:  moveq   #0,%d0
    rts

| -- a synth track's parameter setter, vtable +52 (dnfw wr_set)
vx_set:
    move.l  {SET_CTX:#010x},%sp@-
    move.l  %a2,%sp@-
    movea.l %sp@(12),%a2
    bsr.w   vx_obj_type
    movea.l %sp@+,%a2
    move.l  #{SET_OTHER:#010x},%d1
    subq.l  #{NEW_TYPE},%d0
    bne.s   1f
    move.l  #{SET_WR:#010x},%d1
1:  move.l  %d1,{SET_CTX:#010x}
    move.l  %sp@(24),%sp@-
    move.l  %sp@(24),%sp@-
    move.l  %sp@(24),%sp@-
    move.l  %sp@(24),%sp@-
    move.l  %sp@(24),%sp@-
    jsr     {SETTER:#010x}
    lea     %sp@(20),%sp
    move.l  %sp@+,{SET_CTX:#010x}
    rts

| -- MIDI out (dnfw wr_out_*)
vx_out_nrpn:
    moveq   #4,%d1
    bra.s   1f
vx_out_cc:
    moveq   #8,%d1
    bra.s   1f
vx_out_lsb:
    moveq   #0,%d1
1:  move.l  %d1,%sp@-
    bsr.w   vx_obj_type
    move.l  %sp@+,%d1
    subq.l  #{NEW_TYPE},%d0
    bne.s   8f
    move.l  %sp@(4),%d0
    lea     midi_rows,%a0
2:  tst.l   %a0@
    beq.s   8f
    cmp.l   %a0@,%d0
    beq.s   3f
    lea     %a0@(12),%a0
    bra.s   2b
3:  moveq   #-1,%d0
    tst.l   %d1
    beq.s   4f
    move.l  %a0@(0,%d1:l),%d0
4:  rts
8:  lea     out_stock,%a0
    movea.l %a0@(0,%d1:l),%a0
    jmp     %a0@

    .align 2
out_stock:
    .long   0x400dc2c6, 0x400dc2ea, 0x400dc2a2
midi_rows:
{midi_table}
    .long   0

    .align 2
fmt_table:
{fmt_table}
    .long 0
{fmt_pairs}
range_table:
{range_table}
    .long 0
{range_values}
{name_lists}
syl_names:
{syl_list}
labels:
{table}
    .long 0
long_names:
{long_table}
    .long 0
key_table:
{key_table}
    .long 0
sort_table:
{sort_table}
    .long 0
    .align 2
list_buf:
    .space 64
descriptors:
{page_data}
{_rep("subtitle", SUBTITLE)}
{chr(10).join(_rep(f"title_{k}", t) for k, t in enumerate(TITLES))}
{strings}
{long_strings}
{name_strings}
{syl_strings}
    .align 2
"""
