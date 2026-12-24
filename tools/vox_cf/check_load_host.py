"""Check VOX's table unpacker (csrc/vx_load.c's vx_unpack) on the PC (stage 5.5, 2026-12-16).

    python -B tools\\vox_cf\\check_load_host.py

Packs the tables (vox_tables.py), compiles csrc/vx_unpack_test.c (which includes vx_load.c) with MSVC (the same
compiler scripts/build_c_ref.ps1 uses), runs it at three slice sizes (64 KiB as the ColdFire does, 1 B, and all at
once) and on damaged inputs. Writes a NEW folder tools/vox_cf/loadhost_<stamp>/ (inputs, exe, report.txt).
Exit 0 = PASS. Our own code (Digivoice, AGPL-3.0-or-later).
"""
from __future__ import annotations

import datetime
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import vox_tables as VT  # noqa: E402

VSWHERE = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"


def main() -> int:
    out = HERE / f"loadhost_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    image, info = VT.cf_chunk()
    (out / "packed.bin").write_bytes(image[16:])
    (out / "want.bin").write_bytes(VT.swapped(VT.tables()))
    vs = subprocess.run([VSWHERE, "-latest", "-property", "installationPath"], capture_output=True,
                        text=True).stdout.strip()
    vcvars = pathlib.Path(vs) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
    src = HERE / "csrc" / "vx_unpack_test.c"
    cmd = (f'"{vcvars}" >nul 2>nul && cl /nologo /O2 /W3 /I"{HERE / "csrc"}" "{src}" /Fo"{out}\\\\" '
           f'/Fe"{out / "vx_unpack_test.exe"}"')
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    lines = [f"VOX table unpacker, PC check, {datetime.datetime.now():%Y-%m-%d %H:%M}",
             f"tables {info['tables']:,} B (sha256 {info['sha256'][:16]}), packed {info['packed']:,} B",
             "$ cl ... vx_unpack_test.c", r.stdout.strip(), r.stderr.strip()]
    ok = r.returncode == 0
    if ok:
        for slice_ in (0x10000, 1, 0x200000):
            t = subprocess.run([str(out / "vx_unpack_test.exe"), str(out / "packed.bin"), str(out / "want.bin"),
                                str(slice_)], capture_output=True, text=True)
            lines += [f"$ vx_unpack_test packed.bin want.bin {slice_:#x}", t.stdout.strip(), f"exit {t.returncode}"]
            ok &= t.returncode == 0
    lines.append("PASS" if ok else "FAIL")
    (out / "report.txt").write_text("\n".join(x for x in lines if x) + "\n", encoding="utf-8")
    print("\n".join(x for x in lines if x))
    print(f"report: {out / 'report.txt'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
