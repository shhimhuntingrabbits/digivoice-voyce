"""Voyce stage 3 (2026-12-22): puts the instructions of the compiled chip code in an order that waits less. Only the order changes, and only inside a stretch without labels, jumps or calls.

The chip waits when an address register is used less than five instructions after it was loaded, and when a compute uses the float result of the one right before it (ADI's SHARC+ Core Programming
Reference, tables 4-36 and 4-38, as tools/vox_cf/vs_cycles.py prices them). A plain list scheduler: longest way to the end of the stretch first.
What must keep its order: a register's writer and its readers and next writers; a test and the jump that asks it, with no other compute between them; a store and any other access that may meet it (two
different places from one unchanged base register, or two fixed addresses that differ, cannot; the words the compiler itself keeps registers in are reached by fixed address only).
Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import re

BRANCH = re.compile(r"^(IF \w+ )?(JUMP|CALL|RTS)\b")
REG = re.compile(r"\b([RFIM])(\d+)\b")


class Ins:
    def __init__(s, t):
        s.t = t
        b = t.split("//")[0].strip().rstrip(";").strip()
        s.branch = bool(BRANCH.match(b))
        s.cond = b.startswith("IF ")
        b = re.sub(r"^IF \w+ ", "", b)
        s.rd, s.wr, s.mem, s.addr, s.flags, s.fl = set(), set(), None, set(), False, False
        nm = lambda m: ("r" if m[0] in "RF" else m[0].lower()) + m[1]                    # noqa: E731
        if s.branch:
            return
        if (m := re.match(r"^COMPU?\((.*)\)$", b)):
            s.rd = {nm(x) for x in REG.findall(m.group(1))}
            s.flags = True
            return
        m = re.match(r"^(.*?) = (.*)$", b)
        if not m or "," in re.sub(r"\([^)]*\)", "", b):
            raise ValueError(f"not an instruction the scheduler knows: {t}")
        lhs, rhs = m.groups()
        for side, store in ((lhs, True), (rhs, False)):
            if (d := re.match(r"^DM\((?:(-?\w+), )?(\w+)\)$", side)):
                off, base = d.groups()
                if base.startswith("I"):
                    s.addr = {nm((base[0], base[1:]))}
                    s.mem = (store, base, int(off, 0))
                else:
                    s.mem = (store, None, int(base, 0))
                s.rd |= s.addr
        if not lhs.startswith("DM"):
            if not re.fullmatch(r"[RFIM]\d+", lhs):
                raise ValueError(t)
            s.wr = {nm((lhs[0], lhs[1:]))}
            if s.cond:
                s.rd |= s.wr                          # the old value may stay
        if not rhs.startswith("DM"):
            s.rd |= {nm(x) for x in REG.findall(rhs)}
            s.flags = not re.fullmatch(r"[RFIM]\d+|-?\w+", rhs)       # a plain move or constant leaves the flags alone
            s.fl = s.flags and (lhs[0] == "F" or "TRUNC" in rhs)


def order(B: list, own, live: bool) -> list:
    """B: the stretch's instructions, the jump at its end (if any) left out; live: something after them asks the flags"""
    n = len(B)
    succ = [dict() for _ in range(n)]
    need = [0] * n

    def dep(a, b, lat):
        if a != b and lat > succ[a].get(b, 0):
            if b not in succ[a]:
                need[b] += 1
            succ[a][b] = lat
    last, readers, val = {}, {}, {}
    version = []
    for i, x in enumerate(B):
        for r in x.rd:
            if r in last:
                w = B[last[r]]
                dep(last[r], i, 5 if r in x.addr and r[0] in "im" else 2 if w.fl and x.flags else 1)
            readers.setdefault(r, []).append(i)
        version.append(val.get(x.mem[1], 0) if x.mem and x.mem[1] else 0)
        for r in x.wr:
            for k in readers.get(r, []):
                dep(k, i, 1)
            if r in last:
                dep(last[r], i, 1)
            last[r], readers[r] = i, []
            if r[0] == "i":
                val["I" + r[1:]] = i + 1
    for i, x in enumerate(B):                             # the memory
        for k in range(i):
            y = B[k]
            if not (x.mem and y.mem) or not (x.mem[0] or y.mem[0]):
                continue
            a, b = x.mem, y.mem
            if a[1] is None and b[1] is None:
                free = a[2] != b[2]
            elif a[1] is None or b[1] is None:
                free = own((a if a[1] is None else b)[2])
            else:
                free = a[1] == b[1] and version[i] == version[k] and a[2] != b[2]
            if not free:
                dep(k, i, 1)
    F = [i for i, x in enumerate(B) if x.flags]          # the flags: nothing that sets them between a test and who asks it
    for i in [i for i, x in enumerate(B) if x.cond] + [n] * live:
        d = max((k for k in F if k < i), default=None)
        for k in F:
            if d is not None and k < d:
                dep(k, d, 1)
            if k > i:
                dep(i, k, 1)
        if d is not None and i < n:
            dep(d, i, 1)
    far = [0] * n
    for i in range(n - 1, -1, -1):
        far[i] = max((lat + far[j] for j, lat in succ[i].items()), default=0)
    ready, at, now, out = [i for i in range(n) if not need[i]], [0] * n, 0, []
    while ready:
        go = [i for i in ready if at[i] <= now]
        i = min(go, key=lambda i: (-far[i], i)) if go else min(ready, key=lambda i: (at[i], -far[i], i))
        now = max(now, at[i])
        ready.remove(i)
        out.append(B[i].t)
        for j, lat in succ[i].items():
            at[j] = max(at[j], now + lat)
            need[j] -= 1
            if not need[j]:
                ready.append(j)
        now += 1
    if len(out) != n:
        raise RuntimeError("a ring of dependencies")
    return out


def schedule(L: list, own) -> list:
    """the lines of one function"""
    blocks, cur = [], []
    for t in L:
        s = t.strip()
        if re.match(r"^[A-Za-z_][\w.]*:$", s):
            blocks += [cur, t]
            cur = []
        elif not s or s.startswith((".", "//", "LCNTR")):
            blocks += [cur, t]
            cur = []
        else:
            x = Ins(s)
            if x.branch:
                blocks += [cur, t]
                cur = []
            else:
                cur.append(x)
    blocks.append(cur)
    asks = lambda b: next((x.cond for x in b if x.cond or x.flags), None)                # noqa: E731
    out = []
    for k, b in enumerate(blocks):
        if isinstance(b, str):
            out.append(b)
            continue
        live = True                                       # what follows: asks the flags, or sets them first?
        nxt = blocks[k + 1] if k + 1 < len(blocks) else "RTS"
        if isinstance(nxt, str) and not nxt.strip().startswith("IF "):
            live = not re.match(r"^\s*(CALL|RTS)", nxt) and any(asks(z) for z in blocks if isinstance(z, list) and z)
        out += order(b, own, live)
    return out
