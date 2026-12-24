"""Does plain C with 32-bit whole numbers give the same sound as the Python decoder, bit for bit?   python -B check_codec.py BANK_FOLDER
Builds vc_decode.c with Visual Studio's compiler in a new folder under the bank's own name, decodes all four parts, compares every sample. Also compiles the two decoders for the ColdFire
(m68k GCC in Ubuntu, -mcpu=54418) to see that they need no 64-bit or library help. Our own code (Digivoice, AGPL-3.0-or-later)."""
import sys, pathlib, subprocess, datetime, struct
sys.dont_write_bytecode = True; H = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(H))
import numpy as np, vc_codec as C, vc_bank as B
F = pathlib.Path(sys.argv[1]).resolve(); O = H / f"codec_check_{datetime.datetime.now():%y%m%d-%H%M%S}"; O.mkdir(); parts = sorted(F.glob("part*.vsb")); want = []; mu = []
for p in parts:
    d = p.read_bytes(); n = B.HEAD.unpack_from(d)[2]
    for j in range(n):
        h = B.PIECE.unpack_from(d, B.HEAD.size + B.PIECE.size * j); ns, at, nm = h[5], h[9], h[4]; q = at + 3 * nm + (nm & 1)
        if h[2] == 4: want.append(C.decode4(C.unpack4(d[q:q + (ns + 1) // 2], ns), h[22:30], h[3]))      # the plain form, not the fast one
        else: want.append(C.decode8(np.frombuffer(d[q:q + ns], np.int8), h[10])); mu.append(C.mu_table(h[10]))
(O / "vc_tables.h").write_text("const u16 vc_step[256] = {" + ", ".join(map(str, C.STEP)) + "};\nstatic const s32 vc_mu[][256] = {" + ",\n".join("{" + ", ".join(map(str, t)) + "}" for t in mu) + "};\n")
vw = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"; vs = subprocess.run([vw, "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"], capture_output=True, text=True).stdout.strip()
(O / "build.cmd").write_text(f'@call "{vs}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul 2>nul\n@cl /nologo /O2 /W3 /D_CRT_SECURE_NO_WARNINGS /DVC_TEST /I"{O}" "{H / "vc_decode.c"}" /Fo"{O}\\\\" /Fe"{O / "t.exe"}"\n')
r = subprocess.run(["cmd", "/c", str(O / "build.cmd")], capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr
subprocess.run([str(O / "t.exe"), str(O / "out.bin"), *map(str, parts)], check=True); got = np.frombuffer((O / "out.bin").read_bytes(), ">i2"); w = np.concatenate(want)
fast = B.load(F); byid = {id(k): k for k in fast.values()}; tot = sum(len(k.y) for k in byid.values())
wsl = lambda p: "/mnt/c/" + str(p)[3:].replace("\\", "/")
m = subprocess.run(["wsl", "-e", "bash", "-c", f"m68k-linux-gnu-gcc -mcpu=54418 -O2 -ffreestanding -std=gnu99 -c '{wsl(H / 'vc_decode.c')}' -o '{wsl(O / 'cf.o')}' && m68k-linux-gnu-nm '{wsl(O / 'cf.o')}' && m68k-linux-gnu-size '{wsl(O / 'cf.o')}'"], capture_output=True, text=True)
und = [l for l in m.stdout.splitlines() if " U " in l and "vc_step" not in l]
t = [f"bank {F.name}: {len(want)} pieces, {len(w):,} samples", f"C against Python: {int((got != w).sum()) if len(got) == len(w) else 'length'} differ", f"fast Python against plain Python: {int(sum((a != b).sum() for a, b in zip(want, [k.y for k in byid.values()]))) if tot == len(w) else 'length'} differ",
     f"ColdFire compile: {'ok' if m.returncode == 0 else m.stderr}; outside help needed: {und or 'none'}; {m.stdout.splitlines()[-1].split()[0] if m.returncode == 0 else '?'} bytes of code"]
(O / "report.txt").write_text("\n".join(t) + "\n"); print("\n".join(t)); print(O)
