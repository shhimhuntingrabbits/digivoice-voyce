"""Voyce's pages on the ColdFire (stage 3, 2026-12-22): three pages of eight knobs, in the order the owner set on 2026-12-22, for machine type 5.

A copy of tools/vox_cf/vox_pages.py (the first engine's pages, itself from dnfw's src/dnfw/waverider/pages.py, angellinares/dn2_firmware_explore,
commit 3e0a73f931, AGPL-3.0-or-later: every hook, the MIDI map by knob place, the LFO destination list, the parameter setter), with
- 24 knobs instead of 40 (docs/voyce_knobs_261220.md: places in the frame, rests), their own names and values;
- the 16 places Voyce does not use answered with "no parameter", so they are not offered as LFO destinations (vx_slot_shim, vx_slot_id);
- the value texts of SYL and PTCH in C (cf/vy_page.c).
Labels keep the vx_ names of the original, so the two can be compared. See CREDITS.md."""
from __future__ import annotations

import pathlib
import sys

PROJECT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "engine" / "samples" / "voice_chip_261220"))
import vc_ref as R              # noqa: E402  (the approved synth: the knobs' places and rests)
import vc_sylls as Y            # noqa: E402  (the voices and their syllables)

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
PLAIN_LIKE = 212                  # FM Tone's A Env Attack: a stock 0..127 control; every other Voyce knob turns like it
                                  # (dnfw docs/waverider-knob-travel.md: the borrowed records' own travel varies)

TITLES = ("VOICE", "SHAPE", "MOVE")            # not drawn (dnfw pages.TITLES note)
SUBTITLE = "VOYCE"

# sound slot -> stock record id (read from stock 1.11's record table; WaveTone's 238..262 hold slots
# 25..49 out of order; FM Tone's 227..234, 208..211, 235..237 hold 50..64, as Waverider borrows them)
SLOT_RECORD = {25: 238, 26: 239, 27: 247, 28: 246, 29: 240, 30: 241, 31: 242, 32: 243, 33: 251, 34: 250,
               35: 244, 36: 245, 37: 248, 38: 252, 39: 249, 40: 253, 41: 254, 42: 255, 43: 256, 44: 257,
               45: 258, 46: 259, 47: 260, 48: 261, 49: 262, 50: 227, 51: 228, 52: 229, 53: 230, 54: 231,
               55: 232, 56: 233, 57: 234, 58: 208, 59: 209, 60: 210, 61: 211, 62: 235, 63: 236, 64: 237}

# sound slot -> knob: the approved synth's own places, and SING in AIR's old one
KNOB_SLOT = {**R.KNOB, "SING": 29}
SLOT_KNOB = {s: k for k, s in sorted(KNOB_SLOT.items(), key=lambda q: q[1])}
KNOB_RECORD = {k: SLOT_RECORD[s] for s, k in SLOT_KNOB.items()}
UNUSED = tuple(s for s in SLOT_RECORD if s not in SLOT_KNOB)

# the pages: the owner's order of 2026-12-22
PAGE_KNOBS = (
    ("VOICE", "SYL", "SIZE", "TONE", "RAND", "CONS", "VOWL", "PTCH"),
    ("ATK", "GLID", "TAIL", "SPRD", "SING", "RATE", "SCOP", "VELO"),
    ("VIB", "VRAT", "VDLY", "DRFT", "STRK", "OPEN", "GRWL", "ROBO"),
)
PAGES = tuple(tuple(KNOB_RECORD[k] for k in page) for page in PAGE_KNOBS)
LABELS = {KNOB_RECORD[k]: k for page in PAGE_KNOBS for k in page}
MINI_LABELS: dict[int, str] = {}  # the DEST cell falls back to LABELS (every label is unique)

LONG_NAME_OF = {
    "VOICE": "Voice", "SYL": "Syllable", "SIZE": "Mouth Size", "TONE": "Tone", "RAND": "Random Syl", "CONS": "Consonants", "VOWL": "Vowel Lean", "PTCH": "Pitch",
    "ATK": "Attack", "GLID": "Vowel Glide", "TAIL": "Tail", "SPRD": "Singer Spread", "SING": "Singers", "RATE": "Cons. Rate", "SCOP": "Scoop", "VELO": "Velocity Depth",
    "VIB": "Vibrato Depth", "VRAT": "Vibrato Rate", "VDLY": "Vibrato Delay", "DRFT": "Pitch Drift", "STRK": "Size Tracking", "OPEN": "Vowel Opening", "GRWL": "Growl", "ROBO": "Robot",
}
LONG_NAMES = {KNOB_RECORD[k]: n for k, n in LONG_NAME_OF.items()}

# value names; index = the coarse value
VOICE_NAMES = ("CLASC", "SCAT", "SCATF", "BASS", "CHOIR", "BIG")            # Y.VOICES: Classic, Scat, Scat F, Bass, Choir, Big Choir
SYL_NAMES = tuple(tuple({"BA": "BAH", "DA": "DAH"}.get(n, n) if v == "BASS" else n for n in Y.LISTS[v]) for v in Y.VOICES)     # the Bass's list as the owner decided it
SYL_CELL = {"DOOWAH": "DOWAH"}                                              # a knob's cell holds five letters; the header shows the whole name
SYL_MOST = max(len(n) for n in SYL_NAMES)
VALUE_NAMES = {KNOB_RECORD["VOICE"]: VOICE_NAMES}
SYL_ID, VOICE_SLOT = KNOB_RECORD["SYL"], KNOB_SLOT["VOICE"]
PTCH_ID = KNOB_RECORD["PTCH"]
COARSE_RANGE = {"VOICE": (0, len(VOICE_NAMES) - 1), "SYL": (0, SYL_MOST - 1)}
MIDDLE = ("SIZE", "TONE", "CONS", "VOWL", "PTCH", "GLID", "TAIL", "RATE", "VRAT")       # knobs that do nothing at 64 and one thing on each side: their bar starts in the middle
REST = {**R.NEUTRAL, "SING": 127, "TAIL": 76}         # what a fresh Voyce sound starts with: the approved sound, with a fade of 140 ms instead of 70 (owner, 2026-12-22)
DEFAULTS = {s: REST[k] << 8 for s, k in SLOT_KNOB.items()}
# The AMP page's REL: at stock's 24 the fade swallows a closing T, P or M, which sounds after the key is up (vy_amp.py, vy_fade.py). A Voyce sound starts with 100 (owner, 2026-12-22).
REL_ID, REL_SLOT, REL_STOCK, REL_REST = 66, 85, 24 << 8, 100 << 8
REL_AT = 20 + 2 * REL_SLOT                             # its word in a sound
# SUS too (2026-12-22): at stock's 96 every held note sinks by 2.4 dB within half a second (vy_level.py), which the approved sound does not. REL_BOTH, REL's rest with the lowest bit set (1/256 of a step),
# remembers that Voyce raised SUS, so that leaving Voyce puts it back and never touches a 127 the player chose.
SUS_ID, SUS_SLOT, SUS_STOCK, SUS_REST = 65, 84, 96 << 8, 127 << 8
SUS_AT, REL_BOTH = 20 + 2 * SUS_SLOT, REL_REST + 1
PICK_SITE, FRESH_SITE, REST_SITE = 0x4004CCA4, 0x400E7D8E, 0x400682A4        # the three places hooked
RESET_MACHINE, LIMITS = 0x4004C30C, 0x400DBFF0         # places 25..64 to the machine's defaults; the limits getter


def ranges() -> dict[int, tuple[int, int, int]]:
    """record id -> (min, max, default) as the limits getter returns them, for the 24 knobs."""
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
SHORT_LISTS = (KNOB_RECORD["VOICE"], SYL_ID)      # they turn as stock's ALGO does

# LFO destination order: the owner's priority first, then page and knob order
PRIORITY = ("SYL", "VOWL", "SIZE", "PTCH")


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

# the FM Tone places Voyce uses, answered by vx_slot_id (FM Tone's records on a Voyce sound); 0: not used
FM_IDS = tuple(SLOT_RECORD[s] if s in SLOT_KNOB else 0 for s in range(50, 65))
HIDDEN = sum(1 << s - 25 for s in UNUSED if s < 50)      # the WaveTone places it does not use (vx_slot_shim)

C_SOURCE = pathlib.Path(__file__).resolve().parent / "cf" / "vy_page.c"
C_ENTRY = "vy_page_draw"
C_ENTRIES = (C_ENTRY, "vy_ptch_fmt", "vy_syl_fmt")
C_LOAD = LOAD + 0x1E00            # the C renderer, after this module's assembly (checked by vy_panel)
GRID_SITE = 0x40018214            # the SYN page draw's call of the stock grid (dnfw coldfire.GRID_SITE)
KIND = {"PLAIN": 0, "NAMES": 1, "SYL": 2, "PTCH": 3}


def c_header() -> str:
    """vy_page_gen.h for cf/vy_page.c: per cell (page x 8 + knob) the record id, label, kind, range; the names"""
    cells = [k for page in PAGE_KNOBS for k in page]
    q = lambda t: '"' + t + '"'                   # noqa: E731
    kind = {"VOICE": "NAMES", "SYL": "SYL", "PTCH": "PTCH"}
    row = lambda t, n, v: f"static const {t} {n}[{len(cells)}] = {{" + ", ".join(map(str, v)) + "};"       # noqa: E731
    out = [f"#define VY_PAGES {len(PAGES)}", f"#define VY_VOICES {len(VOICE_NAMES)}", f"#define VY_MOST {SYL_MOST}", *(f"#define VY_{n} {v}" for n, v in KIND.items()),
           f"#define VY_VOICE_ID {KNOB_RECORD['VOICE']}", f"#define VY_VOICE_AT {SOUND_BASE + SOUND_VALUES + 2 * VOICE_SLOT}", f"#define VY_ACTIVE_TRACK {ACTIVE_TRACK:#x}u",
           f"#define VY_KIT {KIT_POINTER:#x}u", f"#define VY_STRIDE {SOUND_STRIDE}", f"#define VY_SPRINTF {SPRINTF:#x}u",
           row("unsigned short", "vy_ids", [KNOB_RECORD[k] for k in cells]), row("unsigned char", "vy_kind", [KIND[kind.get(k, "PLAIN")] for k in cells]),
           row("unsigned char", "vy_mid", [int(k in MIDDLE) for k in cells]),
           f"static const char vy_labels[{len(cells)}][6] = {{" + ", ".join(q(k) for k in cells) + "};",
           row("int", "vy_most", [RANGES[KNOB_RECORD[k]][1] for k in cells]),         # every range starts at 0
           "static const char vy_voices[VY_VOICES][6] = {" + ", ".join(map(q, VOICE_NAMES)) + "};",
           "static const unsigned char vy_count[VY_VOICES] = {" + ", ".join(str(len(n)) for n in SYL_NAMES) + "};",
           "static const char vy_syl[VY_VOICES][VY_MOST][7] = {" + ",\n ".join("{" + ", ".join(map(q, n)) + "}" for n in SYL_NAMES) + "};",
           "static const char vy_cell[VY_VOICES][VY_MOST][6] = {" + ",\n ".join("{" + ", ".join(q(SYL_CELL.get(x, x)) for x in n) + "}" for n in SYL_NAMES) + "};"]
    return "\n".join(out) + "\n"


LABELS_OUT = ("is_vx", "vx_count", "vx_page", "vx_label", "vx_long", "vx_icons", "vx_grid", "vx_grid9",
              "vx_fmt", "vx_vfmt", "vx_range", "vx_slot_id", "descriptors",
              "vx_group", "vx_group_displaced", "vx_tie", "vx_list_name", "vx_minilabel",
              "vx_cc_id", "vx_nrpn_id", "vx_set", "vx_out_nrpn", "vx_out_cc", "vx_out_lsb",
              "vx_knob_desc", "vx_num_fmt", "vx_slot_shim", "vx_pick", "vx_fresh", "vx_rest")


def midi_rows() -> list[tuple[int, int, int]]:
    return [(rid, MIDI_NRPN_BASES[page] + knob, MIDI_CC[page][knob])
            for page, ids in enumerate(PAGES) for knob, rid in enumerate(ids) if rid]


def _rep(label: str, text: str) -> str:
    """A std::string with libstdc++'s old-ABI header in front (dnfw pages._rep)."""
    return (f"    .align 2\n    .long {len(text)}, {len(text)}, -1\n"
            f'{label}: .asciz "{text}"')


def check() -> list[str]:
    """Static checks of the tables; returns the problems (empty = fine)."""
    out = []
    flat = [k for p in PAGE_KNOBS for k in p]
    if len(flat) != 24 or set(flat) != set(KNOB_SLOT) or len(set(flat)) != 24 or len(SLOT_KNOB) != 24:
        out.append("the pages do not hold each of the 24 knobs exactly once")
    for k in flat:
        if not (1 <= len(k) <= 5 and k.isascii()):
            out.append(f"label {k!r} is not 1-5 ASCII characters")
        if not 1 <= len(LONG_NAME_OF[k]) <= 15:
            out.append(f"long name of {k} is longer than 15 characters (stock's longest is 15)")
    for n in (*VOICE_NAMES, *(SYL_CELL.get(x, x) for y in SYL_NAMES for x in y)):
        if not 1 <= len(n) <= 5:
            out.append(f"value name {n!r} is not 1-5 characters")
    if any(len(x) > 6 for y in SYL_NAMES for x in y) or len(VOICE_NAMES) != len(Y.VOICES):
        out.append("a syllable's name is longer than 6 characters, or a voice has no name")
    return out


def source(csyms: dict) -> str:
    """The chunk's assembly (GNU as, ColdFire), linked at LOAD. CSYMS: the addresses of cf/vy_page.c's functions."""
    page_draw = csyms[C_ENTRY]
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
                          + [f"    .long {60 * rid}, pair_num" for rid in PLAIN_IDS]
                          + [f"    .long {60 * PTCH_ID}, pair_ptch", f"    .long {60 * SYL_ID}, pair_syl"])
    fmt_pairs = "\n".join([f"pair_{rid}: .long names_{rid}, {len(names)}" for rid, names in VALUE_NAMES.items()]
                          + ["pair_num: .long vx_num_fmt, -1", f"pair_ptch: .long {csyms['vy_ptch_fmt']:#x}, -1",
                             f"pair_syl: .long {csyms['vy_syl_fmt']:#x}, -1"])
    name_lists = "\n".join(f"names_{rid}:\n" + "\n".join(f"    .long name_{rid}_{k}" for k in range(len(names)))
                           for rid, names in VALUE_NAMES.items())
    name_strings = "\n".join(f'name_{rid}_{k}: .asciz "{n}"' for rid, names in VALUE_NAMES.items()
                             for k, n in enumerate(names))
    all_ranges = {**RANGES, REL_ID: (0, 0x7F00, REL_BOTH), SUS_ID: (0, 0x7F00, SUS_REST)}
    range_table = "\n".join(f"    .long {rid}, range_{rid}" for rid in all_ranges)
    range_values = "\n".join(f"range_{rid}: .long {lo}, {hi}, {d}" for rid, (lo, hi, d) in all_ranges.items())
    fm_ids = ", ".join(map(str, FM_IDS))
    return f"""
| -- is the active track a Voyce? d0 = 1 if so, else 0; every other register kept (dnfw is_wr)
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

| -- 0x400c24d2 pages(type), by jsr: a Voyce track has {len(PAGES)} pages; otherwise type 5 reads as WaveTone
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

| -- 0x400c24ee page(type, n), from 0x400c24f2 by jsr: Voyce's descriptor n, or the stock empty page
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

| -- the SYN page's label fetch at 0x40064622: Voyce's label, else the stock getShortName (tail jump)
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

| -- the LFO page's DEST cell at 0x400c267c (dnfw wr_minilabel; Voyce has no separate mini labels)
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

| -- the long-name getter at 0x400365f2: Voyce's long name on a Voyce track (dnfw wr_long)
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
| or the entry itself for any other record. d1 kept. (dnfw wr_sortkey, with Voyce's own order)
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

| -- the list's name text at 0x40105af2: "1A " + the name on a Voyce track (dnfw wr_list_name)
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

| -- the SYN page draw at 0x4001821e: no WaveTone oscillator icons on a Voyce track (dnfw wr_icons)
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

| -- the SYN page draw at 0x40018214 (push the canvas and the view, call the stock grid, pop): a Voyce
| track's page is drawn by vy_page_draw (cf/vy_page.c), any other track's by the stock grid (dnfw wr_grid)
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

| -- Voyce's formatters, f(buffer, value): d0, d1, a0, a1 only.
| vx_num_fmt: a plain knob, its coarse value 0..127
vx_num_fmt:
    move.l  %sp@(8),%d0
    andi.l  #0xFFFF,%d0
    lsr.l   #8,%d0
    move.l  %d0,%sp@-
    pea     fmt_d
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
    move.l  %sp@(4),%d1
    subi.l  #50,%d1
    moveq   #14,%d0
    cmp.l   %d1,%d0
    bcs.s   9f
    lea     fm_ids,%a0
    move.l  %a0@(0,%d1:l:4),%d0
    beq.s   9f
    move.l  %d0,%a0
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

| -- param_set_slot_to_id at 0x400dc032 (dnfw's slot_shim: the two loads it displaced, then type 5 -> WaveTone), but a
| WaveTone place Voyce does not use keeps type 5, which stock answers with 0, "no parameter" (0x400dc058..0x400dc05e).
| In: a0 = the slot. d2 is saved at the entry and overwritten before it is read.
vx_slot_shim:
    move.l  %sp@(12),%d0
    movea.l %sp@(16),%a1
    moveq   #{NEW_TYPE},%d2
    cmp.l   %d0,%d2
    bne.s   1f
    move.l  %a0,%d2
    subi.l  #25,%d2
    cmpi.l  #24,%d2
    bhi.s   2f
    move.l  #{HIDDEN:#x},%d1
    btst    %d2,%d1
    bne.s   3f
2:  moveq   #{CLONE},%d0
3:  moveq   #100,%d1
1:  jmp     {0x400DC03A:#010x}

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
| any other Voyce knob: a stock 0..127 control's travel, whatever the borrowed record's own was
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

| -- a track gets another machine, at 0x4004cca4 (`move.l a2,-(sp)` and the call that puts places 25..64 to the new machine's defaults). In: a2 = the track, d2 = the new type,
| d6 = the old one; on the stack that call's three other arguments. The defaults are asked for the type being set, whichever track is in front. Then REL: up to Voyce's if it is lower, and SUS up
| if it is at stock's; leaving Voyce, both back to stock's if nobody moved them. The caller announces the whole sound right after.
vx_pick:
    move.l  {SET_CTX:#010x},%sp@-
    move.l  #{SET_OTHER:#010x},%d1
    moveq   #{NEW_TYPE},%d0
    cmp.l   %d2,%d0
    bne.s   1f
    move.l  #{SET_WR:#010x},%d1
1:  move.l  %d1,{SET_CTX:#010x}
    move.l  %sp@(16),%sp@-
    move.l  %sp@(16),%sp@-
    move.l  %sp@(16),%sp@-
    move.l  %a2,%sp@-
    jsr     {RESET_MACHINE:#010x}
    lea     %sp@(16),%sp
    move.l  %sp@+,{SET_CTX:#010x}
    movea.l %a2@,%a0
    move.l  %a2,%sp@-
    movea.l %a0@(40),%a0
    jsr     %a0@
    addq.l  #4,%sp
    tst.l   %d0
    beq.s   9f
    movea.l %d0,%a0
    moveq   #{NEW_TYPE},%d1
    cmp.l   %d2,%d1
    beq.s   2f
    cmp.l   %d6,%d1
    bne.s   9f
    moveq   #0,%d1                                     | leaving Voyce
    move.w  %a0@({REL_AT}),%d1
    bclr    #0,%d1
    beq.s   1f
    moveq   #0,%d0
    move.w  %a0@({SUS_AT}),%d0
    cmpi.l  #{SUS_REST},%d0
    bne.s   1f
    move.l  #{SUS_STOCK},%d0
    move.w  %d0,%a0@({SUS_AT})
1:  cmpi.l  #{REL_REST},%d1
    bne.s   4f
    move.l  #{REL_STOCK},%d1
4:  move.w  %d1,%a0@({REL_AT})
    bra.s   9f
2:  move.l  #{REL_REST},%d1                            | Voyce picked
    moveq   #0,%d0
    move.w  %a0@({SUS_AT}),%d0
    cmpi.l  #{SUS_STOCK},%d0
    bne.s   3f
    move.l  #{SUS_REST},%d0
    move.w  %d0,%a0@({SUS_AT})
    addq.l  #1,%d1
3:  moveq   #0,%d0
    move.w  %a0@({REL_AT}),%d0
    cmpi.l  #{REL_REST},%d0
    bcc.s   9f
    move.w  %d1,%a0@({REL_AT})
9:  movea.l %sp@+,%a0
    move.l  %a2,%sp@-
    jmp     %a0@

| -- the limits getter as the maker of a fresh sound calls it (0x400e7d8c: CLEAR, a new project): for the type being made (d2), not for the track in front
vx_fresh:
    move.l  {SET_CTX:#010x},%sp@-
    move.l  #{SET_OTHER:#010x},%d1
    moveq   #{NEW_TYPE},%d0
    cmp.l   %d2,%d0
    bne.s   1f
    move.l  #{SET_WR:#010x},%d1
1:  move.l  %d1,{SET_CTX:#010x}
    move.l  %sp@(8),%sp@-
    jsr     {LIMITS:#010x}
    addq.l  #4,%sp
    move.l  %sp@+,{SET_CTX:#010x}
    rts

| -- a knob held and NO, or the like: one knob back to its default, at 0x400682a4 (`move.l a0@(0x10,d0:l),d7` from the stock record, and `move.l a2@(116),-(sp)`). In: d2 = the id.
| The default comes from the limits getter instead: the same number for everything but a Voyce track's knobs and REL.
vx_rest:
    lea     %sp@(-12),%sp
    movea.l %sp,%a0
    move.l  %d2,%sp@-
    jsr     {LIMITS:#010x}
    addq.l  #4,%sp
    move.l  %sp@(8),%d7
    lea     %sp@(12),%sp
    movea.l %sp@+,%a0
    move.l  %a2@(116),%sp@-
    jmp     %a0@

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
fm_ids: .long {fm_ids}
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
    .align 2
"""
