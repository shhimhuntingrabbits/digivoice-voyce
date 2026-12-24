"""Voyce stage 3 (2026-12-22): the engine on the PC. Compiles vy_eng.py to C (vy_cc.py), builds it with Microsoft's compiler, and runs it on frames.

    e = Engine();  e.run(frames) -> (16 voices, samples)            e.d: the library, for pokes and peeks
Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import ctypes, hashlib, math, pathlib, subprocess, sys
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE)]
import vy_asm as A, vy_cc as CC, vy_tables as VT      # noqa: E402,E401
import vc_ref as R                                    # noqa: E402
FRAME, OUT = 0x25C48C, 0x2C0000
BUILD = HERE / "build"


def env(sym, state_end):
    f = np.float32
    return dict(FR=FRAME, K=R.K, SYM=sym, LN=R.LN, LOUD=R.LOUD, SLEW=R.SLEW, RATS=R.RATS, ms=R.ms, STATE_END=state_end, f=f)


def places(at, shots, u=None):
    """G first, then the arrays -> (name -> address, where it ends)"""
    tmp = u or CC.Unit(HERE / "vy_eng.py", env({}, 0), {})
    out = {"G": at}
    at += 4 * tmp.recs["Glob"].words
    out["SHOTS"] = shots                              # apart: the second memory
    for n, (r, k) in tmp.arrays.items():
        if n == "SHOTS":
            continue
        out[n] = at
        at += 4 * k * tmp.recs[r].words
    return out, at


def unit(sym, state_at, shots):
    P, end = places(state_at, shots)
    u = CC.Unit(HERE / "vy_eng.py", env(sym, end), P)
    for n, w in dict(Piece=VT.PIECE_W, Shape=VT.SHAPE_W, Row=VT.ROW_W, Crew=VT.CREW_W, Vox=10, Nat=31, Lay=6, Shot=5, Grain=8, Place=36).items():
        assert u.recs[n].words == w, (n, u.recs[n].words, w)
    return u.compile(A.ASM), end


C_END = r"""
#define X __declspec(dllexport)
#include <stdlib.h>
#include <xmmintrin.h>
#include <pmmintrin.h>
X void as_chip(int on) { _MM_SET_FLUSH_ZERO_MODE(on ? _MM_FLUSH_ZERO_ON : _MM_FLUSH_ZERO_OFF); _MM_SET_DENORMALS_ZERO_MODE(on ? _MM_DENORMALS_ZERO_ON : _MM_DENORMALS_ZERO_OFF); }   /* the chip has no denormal numbers: below 1.2e-38 is zero */
X void setup(u32 at, const u32 *w, u32 n) { if (!DD) DD = calloc(0x400000, 4); memcpy(&M(at), w, 4 * (size_t)n); }
X u32 peek(u32 a) { return M(a); }
X void poke(u32 a, u32 x) { M(a) = x; }
X void start_all(void) { boot(); }
X void one(const u32 *fr, float *out, u32 *c) { memcpy(&M(FRAME), fr, 2688); grains = samples = 0; ctl(); for (u32 v = 0; v < 16; v++) { voice(v, OUT + 128 * v); } memcpy(out, &M(OUT), 2048); c[0] = grains; c[1] = samples; c[2] = M(PULSES); c[3] = M(NFREE); }
X float lowest(void) { return lo; }
"""


def build(checked=False):
    T = VT.tables()
    u, end = unit(T.sym, 0x280000, 0x2B0000)
    c = ("#define CHECKED\n" if checked else "") + CC.to_c(u)
    g = u.recs["Glob"].at
    c += f"#define FRAME {FRAME:#x}u\n#define OUT {OUT:#x}u\n#define PULSES {u.places['G'] + 4 * g['pulses'][0]:#x}u\n#define NFREE {u.places['G'] + 4 * g['nfree'][0]:#x}u\n" + C_END
    h = hashlib.sha256(c.encode()).hexdigest()[:12]
    BUILD.mkdir(exist_ok=True)
    dll = BUILD / f"vy_{h}.dll"
    if not dll.exists():
        (BUILD / f"vy_{h}.c").write_text(c, encoding="utf-8")
        w = pathlib.Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
        vs = subprocess.run([str(w), "-latest", "-products", "*", "-property", "installationPath"], capture_output=True, text=True).stdout.strip().splitlines()[-1]
        r = subprocess.run(f'"{vs}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul && cl /nologo /O2 /fp:precise /LD /Fe:vy_{h}.dll vy_{h}.c', shell=True, cwd=BUILD, capture_output=True, text=True)
        if r.returncode or not dll.exists():
            raise SystemExit(r.stdout[-3000:] + r.stderr[-1000:])
    return T, u, dll


class Engine:
    def __init__(s, checked=False):
        s.T, s.u, dll = build(checked)
        import shutil, tempfile                       # a copy each: the engine keeps its memory in the library
        s.tmp = tempfile.mkdtemp()
        s.d = ctypes.CDLL(str(shutil.copy(dll, s.tmp)))
        s.d.lowest.restype = ctypes.c_float
        s.d.peek.restype = ctypes.c_uint32
        P = ctypes.POINTER(ctypes.c_uint32)
        put = lambda at, w: s.d.setup(ctypes.c_uint32(at), w.ctypes.data_as(P), ctypes.c_uint32(len(w)))      # noqa: E731
        put(VT.BASE, s.T.words)
        x = np.ascontiguousarray(s.T.x, "<f4").view("<u4")
        put(s.T.xbase, x)
        s.reset()

    def reset(s):
        s.d.start_all()

    def run(s, frames, as_chip=False):
        s.d.as_chip(int(as_chip))
        o, c = np.empty((len(frames), 16, 32), "<f4"), np.zeros((len(frames), 4), "<u4")
        for k, fr in enumerate(frames):
            s.d.one(fr, o[k].ctypes.data_as(ctypes.c_void_p), c[k].ctypes.data_as(ctypes.c_void_p))
        s.d.as_chip(0)
        s.count = c
        return o.transpose(1, 0, 2).reshape(16, -1)
