"""Gate: in a Voyce stage-2 build, only the guarded writer can reach the stock +Drive write routine, and the audio interrupt cannot reach the store
(Digivoice, session 37, 2026-12-20).

    python -B tools\\vox_cf\\vy_store_gate.py tools\\vox_cf\\voyce_store\\code_<stamp>_pN\\vox_code.json N

Reads the linked loader chunk (csrc/vy_load.c + csrc/vy_store.c, at 0x467F0000) from the code json written by vy_build.py gen, with its full symbol table,
and checks:
1. the stock write routine's address 0x4012C780 appears exactly once in the image for a part build (N = 1..4), inside vy_drive_write, and never in
   the read-only look (N = 0), whose image has no vy_drive_write at all. Any call, direct or through a register, has to carry the address as a 32-bit
   constant on this CPU, so a byte search finds every one;
2. the stock TRIM 0x4012C4B2 and MmcFs's write 0x4012E586 appear nowhere;
3. the stock read routine 0x4012C59A appears only in vy_read;
4. the audio interrupt's code (vx_frame_hook, vx_frame_src: from each symbol to the next) calls or jumps only to vx_frame_src, the stock send
   0x400CF7BE and its way back 0x40025EB2, and to nothing of the store (disassembled with dnfw's m68k toolchain).
-> (rows, ok). Our own code, AGPL-3.0-or-later; uses dnfw's cbuild toolchain finder (angellinares/dn2_firmware_explore, AGPL-3.0-or-later)."""
from __future__ import annotations
import json, pathlib, re, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.path.insert(0, str(PROJECT / "external" / "dn2_firmware_explore" / "src"))
from dnfw.patch import cbuild             # noqa: E402

LOAD = 0x467F0000
WRITE, READ, TRIM, MMCFS_WRITE = 0x4012C780, 0x4012C59A, 0x4012C4B2, 0x4012E586
ISR = ("vx_frame_hook", "vx_frame_src")
ISR_TARGETS_STOCK = {0x400CF7BE, 0x40025EB2}


def owner(addr: int, funcs: list[tuple[int, str]]) -> str:
    best = "?"
    for a, name in funcs:
        if a <= addr:
            best = name
    return best


def gate(code: pathlib.Path, n: int) -> tuple[list[str], bool]:
    meta = json.loads(pathlib.Path(code).read_text())
    ch = meta["load"]["chunks"][0]
    if ch["load"] != LOAD:
        return [f"store gate: the first load chunk is at {ch['load']:#x}, not {LOAD:#x}"], False
    img = bytes.fromhex(ch["code"])
    syms = meta["load"]["tables"]["all_symbols"]
    funcs = sorted((v[0], k) for k, v in syms.items() if v[1] in "tT" and LOAD <= v[0] < LOAD + len(img))
    rows, ok = [], True

    def find(word: int) -> list[tuple[int, str]]:
        b, out, i = word.to_bytes(4, "big"), [], 0
        while (i := img.find(b, i)) >= 0:
            out.append((LOAD + i, owner(LOAD + i, funcs)))
            i += 1
        return out

    w = find(WRITE)
    want = [] if n == 0 else ["vy_drive_write"]
    good = [x[1] for x in w] == want and (("vy_drive_write" in syms) == (n != 0))
    rows.append(f"{'PASS' if good else 'FAIL'}  0x4012c780 (stock +Drive write) found {len(w)}x {[f'{a:#x} in {f}' for a, f in w]}; "
                f"want {'none, and no vy_drive_write' if n == 0 else 'once, in vy_drive_write'}")
    ok &= good
    for word, what in ((TRIM, "stock TRIM"), (MMCFS_WRITE, "MmcFs write")):
        f = find(word)
        rows.append(f"{'PASS' if not f else 'FAIL'}  {word:#x} ({what}) found {len(f)}x")
        ok &= not f
    r = find(READ)
    good = bool(r) and all(x[1] == "vy_read" for x in r)
    rows.append(f"{'PASS' if good else 'FAIL'}  0x4012c59a (stock +Drive read) found {len(r)}x, all in vy_read: {[x[1] for x in r]}")
    ok &= good

    tool = cbuild.require_toolchain()
    with tempfile.TemporaryDirectory(prefix="vy_gate_") as tmp:
        f = pathlib.Path(tmp) / "loader.bin"
        f.write_bytes(img)
        res = tool.run(tool.objdump, ["-D", "-b", "binary", "-m", "m68k:cfv4e", f"--adjust-vma={LOAD:#x}", tool.path_for(f)])
    if res.returncode:
        return rows + [f"FAIL  objdump: {res.stderr[-500:]}"], False
    lines = res.stdout.splitlines()
    allowed = ISR_TARGETS_STOCK | {syms[s][0] for s in ISR}
    for name in ISR:
        lo = syms[name][0]
        hi = min([a for a, _ in funcs if a > lo] + [LOAD + len(img)])
        bad, calls = [], 0
        for ln in lines:
            m = re.match(r"\s*([0-9a-f]+):\s+(?:[0-9a-f]{4} )+\s*(\S+)\s*(.*)", ln)
            if not m:
                continue
            at = int(m.group(1), 16)
            if not lo <= at < hi:
                continue
            op, arg = m.group(2), m.group(3)
            if op.startswith(("jsr", "bsr", "jmp", "bra")) or (op.startswith("b") and op[1:3] in ("ne", "eq", "cc", "cs", "hi", "ls", "lt", "le", "gt", "ge", "pl", "mi", "vc", "vs")):
                t = re.search(r"0x([0-9a-f]+)", arg)
                if not t:
                    bad.append(f"{at:#x} {op} {arg} (no fixed target)")
                    continue
                tgt = int(t.group(1), 16)
                if op.startswith(("jsr", "bsr")):
                    calls += 1
                if not (lo <= tgt < hi or tgt in allowed):
                    bad.append(f"{at:#x} {op} {tgt:#x} ({owner(tgt, funcs)})")
        good = not bad
        rows.append(f"{'PASS' if good else 'FAIL'}  {name} ({lo:#x}..{hi:#x}, the audio interrupt's code): {calls} calls, "
                    f"targets only itself, vx_frame_src and the stock send{'' if good else ': ' + '; '.join(bad)}")
        ok &= good
    return rows, ok


if __name__ == "__main__":
    r, k = gate(pathlib.Path(sys.argv[1]), int(sys.argv[2]))
    print("\n".join(r))
    print("PASS" if k else "FAIL")
    raise SystemExit(0 if k else 1)
