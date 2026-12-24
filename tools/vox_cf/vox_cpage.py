"""Compile VOX's C page renderer (csrc/vx_page.c) for vox_coldfire.compose.

Adapted from dnfw's src/dnfw/waverider/cpage.py (angellinares/dn2_firmware_explore, commit
3e0a73f931, AGPL-3.0-or-later): the generated header (vx_gen.h, from vox_pages.c_header) is written
to a system temporary folder (outside the project), and vx_page.c is compiled by dnfw's cbuild (m68k GCC via
WSL). dnfw's csrc/ is on the include path read-only (ui/canvas.h); nothing in external/ is written.
"""

from __future__ import annotations

import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
DNFW = PROJECT / "external" / "dn2_firmware_explore"
sys.path.insert(0, str(DNFW / "src"))

from dnfw.patch import cbuild  # noqa: E402

SOURCE = HERE / "csrc" / "vx_page.c"
ENTRY = "vx_page_draw"


def available() -> bool:
    return cbuild.available()


def compile_page(header: str, *, base: int) -> tuple[bytes, dict[str, int], int]:
    """-> (image, symbols, bss) of vx_page.c linked at BASE, with HEADER as vx_gen.h."""
    with tempfile.TemporaryDirectory(prefix="vx_gen_") as tmp:
        (pathlib.Path(tmp) / "vx_gen.h").write_bytes(header.encode())
        linked = cbuild.build([SOURCE], base=base, entries=[ENTRY],
                              include=[pathlib.Path(tmp), DNFW / "csrc"])
    return linked.image, linked.symbols, linked.bss
