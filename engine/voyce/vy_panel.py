"""Voyce on the ColdFire (stage 3, 2026-12-22): machine type 5 in Waverider's place, offered by MACHINE SEL, named Voyce, a WaveTone clone everywhere else, with
Voyce's own three SYN pages (vy_pages).

A copy of tools/vox_cf/vox_coldfire.py (VOX's), itself from dnfw's dnfw.waverider.coldfire.compose (angellinares/dn2_firmware_explore, commit 3e0a73f931,
AGPL-3.0-or-later); its header explains every site. Changed: the names, the page module and C renderer, and the slot lookup's detour, which goes to vy_pages'
vx_slot_shim (it also answers "no parameter" for the places Voyce does not use). The cave's own slot_shim stays, unused. See CREDITS.md.

Pure: `compose(stock, assemble, compile_c)` -> {"content", "edits", "layout", "chunk"}."""

from __future__ import annotations

import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.path.insert(0, str(PROJECT / "external" / "dn2_firmware_explore" / "src"))
sys.path.insert(0, str(HERE))

from dnfw.waverider import coldfire as CF      # noqa: E402  (read-only: sites, guards, shims)
from dnfw.waverider import drive as WD         # noqa: E402  (CLEAR_SITE only)
import vy_pages as pages                       # noqa: E402

BASE = CF.BASE
NEW_TYPE = CF.NEW_TYPE                          # 5, Waverider's type (dnfw's author agreed VOX takes it)
CLONE = CF.CLONE                                # 1, WaveTone
LONG_NAME, SHORT_NAME = "Voyce", "VYC"
Edit = CF.Edit
ComposeError = CF.ComposeError
_read, _need, _long = CF._read, CF._need, CF._long


def compose(stock: bytes, assemble, compile_c) -> dict:
    """COMPILE_C(header, base=...) -> (image, symbols, bss): cf/vy_page.c linked at BASE with HEADER as vy_page_gen.h."""
    content = bytearray(stock)
    for va, want, why in CF.GUARDS:
        _need(content, va, bytes.fromhex(want), why)
    edits: list[Edit] = []

    # Voyce's pages: one platform CODE chunk in RAM at pages.LOAD: the assembly, then the C renderer at C_LOAD
    cimage, csyms, cbss = compile_c(pages.c_header(), base=pages.C_LOAD)
    if cbss:
        raise ComposeError(f"the page renderer has {cbss} bytes of BSS; nothing zeroes it")
    if pages.C_LOAD + len(cimage) > pages.CHUNK_END:
        raise ComposeError(f"the page renderer ({len(cimage)} B) ends past {pages.CHUNK_END:#010x}")
    ptable = "\n    .align 2\n" + "\n".join(f"    .long {n}" for n in pages.LABELS_OUT) + "\n"
    pblob = assemble(pages.source(csyms) + ptable, base=pages.LOAD)
    asm = pblob[:-4 * len(pages.LABELS_OUT)]
    if len(asm) > pages.C_LOAD - pages.LOAD:
        raise ComposeError(f"the pages assembly ({len(asm)} B) runs into the renderer")
    chunk = asm + bytes(pages.C_LOAD - pages.LOAD - len(asm)) + cimage
    playout = dict(zip(pages.LABELS_OUT, struct.unpack(f">{len(pages.LABELS_OUT)}I",
                                                       pblob[-4 * len(pages.LABELS_OUT):])))

    def edit(va: int, new: bytes, what: str, stock_bytes: bytes | None = None) -> None:
        old = _read(content, va, len(new)) if stock_bytes is None else stock_bytes
        _need(content, va, old, what)
        content[va - BASE:va - BASE + len(new)] = new
        edits.append(Edit(va, old, new, what))

    # the code cave: dnfw's shims (type 5 -> WaveTone where the UI asks; the real type for identity)
    CF._cave_free(content, CF.CODE_CAVE)
    CF._cave_free(content, CF.DATA_CAVE)
    table = "\n    .align 2\n" + "\n".join(f"    .long {n}" for n in CF.SHIM_LABELS) + "\n"
    blob = assemble(CF.SHIMS + table, base=CF.CODE_CAVE[0])
    shim = blob[:-4 * len(CF.SHIM_LABELS)]
    layout = dict(zip(CF.SHIM_LABELS, struct.unpack(f">{len(CF.SHIM_LABELS)}I",
                                                    blob[-4 * len(CF.SHIM_LABELS):])))
    if len(shim) > CF.CODE_CAVE[1]:
        raise ComposeError(f"the code cave overflows: {len(shim)} > {CF.CODE_CAVE[1]}")
    edit(CF.CODE_CAVE[0], shim, "the shims: type 5 resolves as WaveTone in slot_to_id, the SYN page "
                                "tables and getMachineType; the real type for identity (dnfw's)")

    # the name cave: Voyce's two names, then dnfw's parameter-ownership shim
    CF._cave_free(content, CF.NAME_CAVE)
    names = LONG_NAME.encode("ascii") + b"\0" + SHORT_NAME.encode("ascii") + b"\0"
    names += bytes(-len(names) % 4)
    layout["long_name"] = CF.NAME_CAVE[0]
    layout["short_name"] = CF.NAME_CAVE[0] + len(LONG_NAME) + 1
    at2 = CF.NAME_CAVE[0] + len(names)
    table2 = "\n    .align 2\n" + "\n".join(f"    .long {n}" for n in CF.SHIM2_LABELS) + "\n"
    blob2 = assemble(CF.SHIMS2 + table2, base=at2)
    shim2 = blob2[:-4 * len(CF.SHIM2_LABELS)]
    layout.update(zip(CF.SHIM2_LABELS, struct.unpack(f">{len(CF.SHIM2_LABELS)}I",
                                                     blob2[-4 * len(CF.SHIM2_LABELS):])))
    names += shim2
    if len(names) > CF.NAME_CAVE[1]:
        raise ComposeError(f"the name cave overflows: {len(names)} > {CF.NAME_CAVE[1]}")
    edit(CF.NAME_CAVE[0], names, f"Voyce's names ({LONG_NAME!r}, {SHORT_NAME!r}) and the parameter-ownership shim")

    # the data cave: the six-row name table, the six attribute rows (the sixth WaveTone's), the list
    _need(content, CF.LIST_STOCK_VA, b"".join(_long(t) for t in CF.LIST_STOCK), "the MACHINE SEL list")
    names_rows = _read(content, CF.NAMES_STOCK_VA, CF.NAME_ROW * 5)
    attr_rows = _read(content, CF.ATTR_STOCK_VA, CF.ATTR_ROW * 5)
    layout["names"] = CF.DATA_CAVE[0]
    layout["attributes"] = layout["names"] + CF.NAME_ROW * 6
    layout["list"] = layout["attributes"] + CF.ATTR_ROW * 6
    row5 = _long(layout["long_name"]) + _long(layout["short_name"]) + _long(0)
    blob = (names_rows + row5 + attr_rows + attr_rows[CF.ATTR_ROW * CLONE:CF.ATTR_ROW * (CLONE + 1)]
            + b"".join(_long(t) for t in CF.LIST_NEW))
    if len(blob) > CF.DATA_CAVE[1]:
        raise ComposeError(f"the data cave overflows: {len(blob)} > {CF.DATA_CAVE[1]}")
    edit(CF.DATA_CAVE[0], blob, "Voyce's data: the six-row name table, the six attribute rows (the sixth "
                                "is WaveTone's), the six-entry MACHINE SEL list")

    # 1. the MACHINE SEL list (Voyce after SWARMER, its own section like Waverider's)
    n = len(CF.LIST_NEW)
    edit(CF.LIST_ALLOC, bytes.fromhex("4878") + struct.pack(">H", 4 * n),
         f"MACHINE SEL list: storage for {n} longs", bytes.fromhex("48780014"))
    edit(CF.LIST_END, bytes.fromhex("4879") + _long(layout["list"] + 4 * n),
         "MACHINE SEL list: the copy's end", bytes.fromhex("4879") + _long(CF.LIST_STOCK_VA + 20))
    edit(CF.LIST_CAP, bytes.fromhex("41e8") + struct.pack(">H", 4 * n),
         f"MACHINE SEL list: the vector's capacity, {n} longs", bytes.fromhex("41e80014"))
    edit(CF.LIST_BEGIN, bytes.fromhex("4879") + _long(layout["list"]),
         "MACHINE SEL list: the copy's start", bytes.fromhex("4879") + _long(CF.LIST_STOCK_VA))
    edit(CF.GROUP_FN, CF.group_function(assemble), "the MACHINE SEL group: type 5 a section of its own "
         "(dnfw's), divided off like MIDI", CF.GROUP_STOCK)

    # 2. the names (bounds 4 -> 5 are the bus's machine count, written by the platform)
    for bound, base, op, col in CF.NAME_SITES:
        _need(content, bound, bytes.fromhex("7204"), f"name column {col // 4}: the bound")
        edit(base + 2, _long(layout["names"] + col), f"name column {col // 4}: the six-row table",
             _long(CF.NAMES_STOCK_VA + col))
        _need(content, base, bytes.fromhex(op), "the name accessor's base instruction")

    # 3. the attribute rows
    for bound in CF.ATTR_BOUNDS:
        _need(content, bound, bytes.fromhex("7404" if bound == 0x400DC19C else "7204"), "attribute rows: the bound")
    for site, col in CF.ATTR_BASES:
        _need(content, site, bytes.fromhex("41f9"), "the attribute accessor's lea")
        edit(site + 2, _long(layout["attributes"] + col), "attribute rows: the six-row copy",
             _long(CF.ATTR_STOCK_VA + col))

    # 5. the stored-sound LOAD keeps type 5 (the bus's machine count; the platform writes it)
    _need(content, CF.LOAD_BOUND, bytes.fromhex("7406"), "stored-sound LOAD: the bound")

    # 4. slot_to_id
    edit(CF.SLOT_HOOK, bytes.fromhex("4ef9") + _long(playout["vx_slot_shim"]) + bytes.fromhex("4e71"),
         "param_set_slot_to_id: detour to the shim", CF.SLOT_HOOK_STOCK)

    # 6. the SYN page tables and Voyce's pages
    for site, what in CF.CANON_ARG_SITES:
        edit(site, bytes.fromhex("4eb9") + _long(layout["canon_arg"]),
             f"{what}: type 5 reads WaveTone's row", CF.CANON_ARG_STOCK)
    edit(CF.COUNT_SITE, bytes.fromhex("4eb9") + _long(playout["vx_count"]),
         "SYN page count(type): 3 for a Voyce track; otherwise type 5 reads WaveTone's", CF.CANON_ARG_STOCK)
    edit(CF.PAGE_SITE, bytes.fromhex("4eb9") + _long(playout["vx_page"]) + bytes.fromhex("4e71"),
         "SYN page(type, n): Voyce's own pages for a Voyce track", CF.PAGE_STOCK)
    edit(CF.LABEL_SITE, bytes.fromhex("4eb9") + _long(playout["vx_label"]),
         "the SYN page's label fetch: Voyce's labels for a Voyce track", CF.LABEL_STOCK)
    edit(CF.MINILABEL_SITE, bytes.fromhex("4eb9") + _long(playout["vx_minilabel"]) + bytes.fromhex("4e714e71"),
         "the LFO page's destination cell: Voyce's label for a Voyce track", CF.MINILABEL_STOCK)
    edit(CF.LONG_SITE, bytes.fromhex("4eb9") + _long(playout["vx_long"]),
         "the long-name getter: Voyce's long names for a Voyce track", CF.LONG_STOCK)
    edit(CF.DESTGROUP_SITE, bytes.fromhex("4ef9") + _long(playout["vx_group"]) + bytes.fromhex("4e714e71"),
         "the destination list's group getter: one SYN group for Voyce's records", CF.DESTGROUP_STOCK)
    _need(content, CF.TIE_SITE + 6, bytes.fromhex("b0845ec0"), "the comparator's else arm, 4 bytes")
    edit(CF.TIE_SITE, bytes.fromhex("4eb9") + _long(playout["vx_tie"]),
         "the destination sort's tie-break: Voyce's priority knobs first, then page and knob order", CF.TIE_STOCK)
    edit(CF.LISTNAME_SITE, bytes.fromhex("4eb9") + _long(playout["vx_list_name"]) + bytes.fromhex("4e714e71"),
         "the destination list's name text: the page and knob in front, on a Voyce track", CF.LISTNAME_STOCK)
    edit(CF.GRID9_SITE, bytes.fromhex("4eb9") + _long(playout["vx_grid9"]) + bytes.fromhex("518f"),
         "the SYN page draw's page-3 arm: Voyce's page renderer for a Voyce track", CF.GRID9_STOCK)
    _need(content, CF.GRID9_SITE + 8, bytes.fromhex("600000b2"), "... then bra.w to the shared exit")
    _need(content, 0x400182C4, bytes.fromhex("508f"), "the shared exit pops the two arguments")
    edit(CF.ICON_SITE, bytes.fromhex("4eb9") + _long(playout["vx_icons"]) + bytes.fromhex("4e71"),
         "the SYN page draw: no WaveTone oscillator icons on a Voyce track", CF.ICON_STOCK)
    edit(pages.GRID_SITE, bytes.fromhex("4eb9") + _long(playout["vx_grid"]) + bytes.fromhex("4e714e71"),
         "the SYN page draw: Voyce's own page renderer for a Voyce track", CF.GRID_STOCK)
    _need(content, CF.PAGE_SITE - 4, bytes.fromhex("2f027404"), "0x400c24ee's push of d2 and its bound")
    _need(content, CF.FMT_SITE + 6, bytes.fromhex("508f"), "0x400c243c pops the value and the buffer")
    edit(CF.FMT_SITE, bytes.fromhex("4eb9") + _long(playout["vx_fmt"]),
         "the header's value text: Voyce's names and numbers on a Voyce track", CF.FMT_STOCK)
    edit(CF.VFMT_SITE, bytes.fromhex("4ef9") + _long(playout["vx_vfmt"]) + bytes.fromhex("4e71") * 4,
         "the parameter set's value text: Voyce's names and numbers on a Voyce track", CF.VFMT_STOCK)
    _need(content, CF.RANGE_SITE + 6, bytes.fromhex("0c8100000141"), "the limits getter's id bound")
    edit(CF.RANGE_SITE, bytes.fromhex("4eb9") + _long(playout["vx_range"]),
         "the limits getter: Voyce's 24 ranges and defaults on a Voyce track", CF.RANGE_STOCK)
    # REL, SUS and TAIL of a fresh Voyce sound (2026-12-22)
    rec = pages.RECORD_TABLE + 60 * pages.REL_ID
    _need(content, rec, struct.pack(">IIIII", 11, pages.REL_SLOT, 0, 0x7F00, pages.REL_STOCK), "the AMP page's Release Time: its place, range and default")
    _need(content, pages.RECORD_TABLE + 60 * pages.SUS_ID, struct.pack(">IIIII", 11, pages.SUS_SLOT, 0, 0x7F00, pages.SUS_STOCK), "the AMP page's Sustain Level: its place, range and default")
    edit(pages.PICK_SITE, bytes.fromhex("4eb9") + _long(playout["vx_pick"]),
         "a track gets another machine: the defaults for that machine, and REL and SUS up for Voyce, back to stock's after it", bytes.fromhex("2f0a4ebaf664"))
    _need(content, pages.FRESH_SITE - 2, bytes.fromhex("4df9"), "the maker of a fresh sound loads the limits getter")
    edit(pages.FRESH_SITE, _long(playout["vx_fresh"]), "a fresh sound's defaults: for the machine being made, not for the track in front", _long(pages.LIMITS))
    edit(pages.REST_SITE, bytes.fromhex("4eb9") + _long(playout["vx_rest"]) + bytes.fromhex("4e71"),
         "one knob back to its default: from the limits getter, so a Voyce track's own", bytes.fromhex("2e3008102f2a0074"))
    edit(pages.SETTER_SLOT, _long(playout["vx_set"]),
         "a synth track's parameter setter (vtable +52): vx_set, so MIDI CC and NRPN clamp to that track's "
         "limits", _long(pages.SETTER))
    for site, stock_hex, entry, what in CF.OUT_SITES:
        _need(content, site - 2, bytes.fromhex("2f02"), f"the parameter send pushes the id ({what})")
        edit(site, bytes.fromhex("4eb9") + _long(playout[entry.replace("wr_", "vx_")]),
             f"the parameter send's {what}: a Voyce track's knob place", bytes.fromhex(stock_hex))
    _need(content, pages.KNOB_DESC_SITE - 2, bytes.fromhex("2f02"), "the encoder handler pushes the id")
    edit(pages.KNOB_DESC_SITE, bytes.fromhex("4eb9") + _long(playout["vx_knob_desc"]),
         "the SYN page encoder's knob descriptor: VOICE and SYL turn as stock's ALGO does",
         bytes.fromhex("4eb9") + _long(pages.KNOB_DESC))
    _need(content, CF.SLOT_ID_SITE, CF.SLOT_ID_STOCK, "param_set_slot_to_id's entry, the bus's site")
    _need(content, CF.SLOT_ID_SITE + 8, bytes.fromhex("4ef9") + _long(playout["vx_slot_shim"]),
          "param_set_slot_to_id's type load, already the type-5 shim's jmp (step 4)")

    # 7. getMachineType(track): WaveTone for the UI, the real type where it is identity
    _need(content, CF.TRACK_TYPE_FN, CF.TRACK_TYPE_FN_STOCK, "getMachineType(track), as raw_track copies it")
    edit(CF.TRACK_TYPE_READ, bytes.fromhex("4ef9") + _long(layout["canon_track"]),
         "getMachineType(track): type 5 is reported as WaveTone", CF.TRACK_TYPE_READ_STOCK)
    for op_va, op, what in CF.IDENTITY_SITES:
        _need(content, op_va, bytes.fromhex(op), f"{what}: the instruction")
        edit(op_va + 2, _long(layout["raw_track"]), f"{what}: asks for the real type", _long(CF.TRACK_TYPE_FN))
    _need(content, WD.CLEAR_SITE, bytes.fromhex("4eb9"), "CLEAR TRK PRESET's getter call")
    edit(WD.CLEAR_SITE + 2, _long(layout["raw_track"]), "CLEAR TRK PRESET (TRK + PLAY): asks for the real type",
         _long(CF.TRACK_TYPE_FN))

    # 7b. getMachineType(model, track): the real type
    _need(content, CF.MODEL_TRACK_TYPE_JMP, bytes.fromhex("4ef9"), "0x4003134e's tail jump")
    edit(CF.MODEL_TRACK_TYPE_JMP + 2, _long(layout["raw_track"]),
         "getMachineType(model, track) 0x4003134e: the real type", _long(CF.TRACK_TYPE_FN))

    # 8. the sound's "is this parameter mine?"
    _need(content, CF.VALID_SITE + len(CF.VALID_STOCK), CF.VALID_NEXT, "the ownership test's record-page call")
    edit(CF.VALID_SITE, bytes.fromhex("4eb9") + _long(layout["canon_valid"]),
         "the sound's parameter-ownership test: type 5 owns WaveTone's machine parameters", CF.VALID_STOCK)

    layout.update(playout)
    layout["set_ctx"] = pages.SET_CTX
    return {"content": bytes(content), "edits": edits, "layout": layout,
            "chunk": {"load": pages.LOAD, "code": chunk}}
