"""Voyce stage 3 (2026-12-22): a small compiler, so that the engine is written once and runs both on the PC and on the sound chip.

The engine (vy_eng.py) is written in a small part of Python's syntax: 32-bit floats, 32-bit whole numbers and pointers, nothing else. This file turns it into simple steps (the "IR"), and those into
  C      (to_c)      for the PC, where it is compared with the reference vc_ref.py, and
  SHARC+ (to_sharc)  one instruction a step, only instruction forms that the load test singers or VOX already ran on the owner's unit; registers by linear scan (Poletto & Sarkar 1999).
Both come from the same IR, so they do the same arithmetic in the same order; vy_check.py compares them bit for bit in digikit's emulator.

The language: classes are records of 32-bit words (`x: f`, `n: i`, `p: Record` = a pointer, `a: f[5]` = five in a row); `ARRAYS` and `G` are fixed places in memory; functions take and give f, i or
pointers; @inline ones are copied into their callers; `asm` ones are declared here and written by hand (vy_asm.py). Everything that can be worked out beforehand is (constants: numpy float32).
No recursion. All pointers are byte addresses, as on the chip.   Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import ast, math, pathlib, struct
import vy_sched
import numpy as np

f32 = np.float32
fbits = lambda x: struct.unpack("<I", struct.pack("<f", float(x)))[0]          # noqa: E731
NEG = dict(LT="GE", GE="LT", GT="LE", LE="GT", EQ="NE", NE="EQ")
CMP = {ast.Lt: "LT", ast.LtE: "LE", ast.Gt: "GT", ast.GtE: "GE", ast.Eq: "EQ", ast.NotEq: "NE", ast.Is: "EQ", ast.IsNot: "NE"}
BIN = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.BitAnd: "and", ast.BitOr: "or", ast.BitXor: "xor", ast.LShift: "shl", ast.RShift: "shr"}


class CE(Exception):
    pass


class Op:
    __slots__ = ("op", "d", "s", "a", "live")

    def __init__(s, op, d=None, u=(), **a):
        s.op, s.d, s.s, s.a = op, d, list(u), a

    def __repr__(s):
        return f"{s.op} {s.d} <- {s.s} {s.a}"


class Val:                                                # a value: a register of the IR, or a constant
    __slots__ = ("t", "r", "c")

    def __init__(s, t, r=None, c=None):
        s.t, s.r, s.c = t, r, c


class Rec:
    def __init__(s, name):
        s.name, s.at, s.words = name, {}, 0


class Unit:
    def __init__(s, path, env, places):
        """env: names the engine may use as constants; places: name -> byte address of G and every array"""
        s.src = pathlib.Path(path).read_text(encoding="utf-8")
        s.tree = ast.parse(s.src)
        s.env, s.places, s.recs, s.arrays, s.fn, s.ir, s.asm = dict(env), places, {}, {}, {}, {}, {}
        for n in s.tree.body:
            if isinstance(n, ast.ClassDef):
                s.recs[n.name] = Rec(n.name)
        for n in s.tree.body:
            if isinstance(n, ast.ClassDef):
                r = s.recs[n.name]
                for x in n.body:
                    if isinstance(x, ast.AnnAssign):
                        k = 1
                        t = x.annotation
                        arr = isinstance(t, ast.Subscript)
                        if arr:
                            k, t = s.const(t.slice), t.value
                        r.at[x.target.id] = (r.words, t.id, k if arr else 0)
                        r.words += k
            elif isinstance(n, ast.FunctionDef):
                s.fn[n.name] = n
            elif isinstance(n, ast.Assign):
                nm = n.targets[0].id
                if nm == "ARRAYS":
                    s.arrays = {k.value: (v.elts[0].id, s.const(v.elts[1])) for k, v in zip(n.value.keys, n.value.values)}
                else:
                    s.env[nm] = s.const(n.value)

    def const(s, e):
        return eval(compile(ast.Expression(ast.fix_missing_locations(e)), "const", "eval"), {"__builtins__": {}}, s.env)

    def is_const(s, e, local):
        for x in ast.walk(e):
            if isinstance(x, ast.Name) and (x.id in local or x.id not in s.env):
                return False
            if isinstance(x, (ast.Compare, ast.BoolOp, ast.IfExp)):
                return False
        return True

    def mark(s, name):
        for d in s.fn[name].decorator_list:
            return d.id
        return ""

    def compile(s, asm):
        """asm: name -> (argument types, result type, {registers clobbered}, C text)"""
        s.asm = asm
        for n in s.fn:
            if not s.mark(n):
                s.ir[n] = Func(s, n)
        return s


class Func:
    def __init__(s, u, name):
        s.u, s.name, s.n, s.ops, s.cls, s.nl, s.consts = u, name, 0, [], {}, 0, {}
        d = u.fn[name]
        s.ret_t = d.returns.id if d.returns else None
        s.scope = {}
        s.params = []
        for a in d.args.args:
            t = a.annotation.id
            r = s.new(t)
            s.params.append((r, t))
            s.scope[a.arg] = Val(t, r)
        s.loops, s.inl = [], []
        s.body(d.body)
        if not s.ops or s.ops[-1].op != "ret":
            s.ops.append(Op("ret"))
        s.tidy()

    # -- small things
    def new(s, t):
        s.n += 1
        s.cls[s.n] = "i" if t in s.u.recs else "r"
        return s.n

    def label(s):
        s.nl += 1
        return f"{s.name}_{s.nl}"

    def emit(s, op, d=None, u=(), **a):
        if op in ("lab", "jmp", "br", "call", "ret"):
            s.consts = {}
        s.ops.append(Op(op, d, u, **a))
        return d

    def reg(s, v):
        """-> an IR register that holds v"""
        if v.r is not None:
            return v.r
        r = s.new("r")
        s.emit("li", r, c=v.c)
        return r

    def rr(s, v):
        """an R register (data), never an address register"""
        r = s.reg(v)
        if s.cls[r] == "i":
            d = s.new("r")
            s.emit("mov", d, [r])
            return d
        return r

    def err(s, e, m):
        raise CE(f"{s.name}, line {getattr(e, 'lineno', '?')}: {m}: {ast.unparse(e)[:120]}")

    def cval(s, x):
        if isinstance(x, (bool, int, np.integer)):
            return Val("i", c=int(x) & 0xFFFFFFFF)
        return Val("f", c=fbits(f32(x)))

    def as_f(s, v, e=None):
        if v.t == "f":
            return v
        if v.c is not None:                               # a whole number written beside a float
            c = v.c - (1 << 32) if v.c >> 31 else v.c
            return Val("f", c=fbits(f32(c)))
        s.err(e, "whole number where a float is wanted")

    # -- expressions
    def ex(s, e):
        u = s.u
        if u.is_const(e, s.scope):
            return s.cval(u.const(e))
        if isinstance(e, ast.Name):
            if e.id not in s.scope:
                s.err(e, "unknown name")
            return s.scope[e.id]
        if isinstance(e, ast.BinOp):
            op = BIN.get(type(e.op)) or s.err(e, "operator")
            a, b = s.ex(e.left), s.ex(e.right)
            if a.t == "f" or b.t == "f":
                a, b = s.as_f(a, e), s.as_f(b, e)
                if op not in ("add", "sub", "mul"):
                    s.err(e, "float operator")
                d = s.new("f")
                x, y = s.rr(a), s.rr(b)
                s.emit("f" + op, d, [x, y])
                return Val("f", d)
            if a.c is not None and b.c is not None:
                p, q = a.c, b.c
                return Val("i", c={"add": p + q, "sub": p - q, "mul": p * q, "and": p & q, "or": p | q, "xor": p ^ q, "shl": p << (q & 31), "shr": p >> (q & 31)}[op] & 0xFFFFFFFF)
            if b.c == 0 and op in ("add", "sub", "or", "shl", "shr"):
                return a if a.t == "i" else Val("i", s.rr(a))
            if op in ("shl", "shr"):
                if b.c is None:
                    s.err(e, "shift by a variable")
                d = s.new("i")
                s.emit(op, d, [s.rr(a)], c=b.c)
                return Val("i", d)
            if op == "mul":
                for p, q in ((a, b), (b, a)):
                    if q.c is not None and q.c and q.c & (q.c - 1) == 0:
                        if q.c == 1:
                            return p
                        d = s.new("i")
                        s.emit("shl", d, [s.rr(p)], c=q.c.bit_length() - 1)
                        return Val("i", d)
            d = s.new("i")
            x, y = s.rr(a), s.rr(b)
            s.emit("i" + op, d, [x, y])
            return Val("i", d)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
            a = s.ex(e.operand)
            if a.t != "f":
                s.err(e, "minus")
            d = s.new("f")
            s.emit("fmul", d, [s.rr(a), s.rr(Val("f", c=fbits(-1.)))])
            return Val("f", d)
        if isinstance(e, ast.IfExp):
            t, o, end = s.label(), s.label(), s.label()
            s.cond(e.test, t, o, t)
            s.emit("lab", l=t)
            a = s.ex(e.body)
            d = None
            mark = len(s.ops)
            sav = s.scope.copy()
            # the other branch decides the type when this one is a bare constant
            if a.c is not None and a.t == "i" and s.typ(e.orelse) == "f":
                a = s.as_f(a)
            d = s.new(a.t)
            s.emit("mov", d, [s.reg(a)])
            s.emit("jmp", l=end)
            s.emit("lab", l=o)
            b = s.ex(e.orelse)
            if a.t == "f":
                b = s.as_f(b, e)
            s.emit("mov", d, [s.reg(b)])
            s.emit("lab", l=end)
            s.scope = sav
            del mark
            return Val(a.t, d)
        if isinstance(e, ast.Attribute) or isinstance(e, ast.Subscript):
            return s.load(e)
        if isinstance(e, ast.Call):
            return s.call(e)
        if isinstance(e, (ast.Compare, ast.BoolOp)) or isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return s.ex(ast.copy_location(ast.IfExp(e, ast.Constant(1), ast.Constant(0)), e))
        s.err(e, "expression")

    def typ(s, e):
        """the type of an expression, without making code"""
        keep = (s.ops, s.n, dict(s.cls), s.nl, dict(s.scope), s.consts)
        s.ops = []
        try:
            return s.ex(e).t
        finally:
            s.ops, s.n, s.cls, s.nl, s.scope, s.consts = keep

    # -- memory: an address is (base register or None, constant bytes)
    def place(s, e):
        """-> (base IR register or None, byte offset, type)"""
        u = s.u
        if isinstance(e, ast.Attribute):
            b = e.value
            if isinstance(b, ast.Name) and b.id == "G" and "G" not in s.scope:
                off, t, k = u.recs["Glob"].at[e.attr]
                return None, u.places["G"] + 4 * off, t, k
            v = s.ex(b)
            if v.t not in u.recs or e.attr not in u.recs[v.t].at:
                s.err(e, f"no such field in {v.t}")
            off, t, k = u.recs[v.t].at[e.attr]
            if v.c is not None:
                return None, v.c + 4 * off, t, k
            return v.r, 4 * off, t, k
        if isinstance(e, ast.Subscript):
            base, off, t, k = s.place(e.value)
            if not k:
                s.err(e, "not an array")
            i = s.ex(e.slice)
            if i.c is not None:
                return base, off + 4 * i.c, t, 0
            x = s.new("i")
            s.emit("shl", x, [s.rr(i)], c=2)
            if base is None:
                return x, off, t, 0
            y = s.new("i")
            s.emit("iadd", y, [x, s.rr(Val("i", base))])
            return y, off, t, 0
        s.err(e, "place")

    def far(s, base, off):
        """a base with a big constant beside it: add it first (offsets in an instruction stay small)"""
        if base is None or 0 <= off < 4 * 1024:
            return base, off
        d = s.new("i")
        s.emit("iadd", d, [s.rr(Val("i", base)), s.rr(Val("i", c=off & 0xFFFFFFFF))])
        return d, 0

    def load(s, e):
        if isinstance(e, ast.Subscript) and isinstance(e.value, ast.Name) and e.value.id in s.u.arrays:
            rec, n = s.u.arrays[e.value.id]                # NOTES[v] -> a pointer
            i = s.ex(e.slice)
            at, size = s.u.places[e.value.id], 4 * s.u.recs[rec].words
            if i.c is not None:
                d = s.new(rec)
                s.emit("li", d, c=at + size * i.c)
                return Val(rec, d)
            x = s.ex(ast.copy_location(ast.BinOp(e.slice, ast.Mult(), ast.Constant(size)), e))
            y = s.new("i")
            s.emit("iadd", y, [s.rr(x), s.rr(Val("i", c=at))])
            d = s.new(rec)
            s.emit("mov", d, [y])
            return Val(rec, d)
        base, off, t, k = s.place(e)
        if k:
            s.err(e, "an array is not a value (adr() gives its address)")
        base, off = s.far(base, off)
        d = s.new(t)
        s.emit("ld", d, [] if base is None else [base], off=off)
        return Val(t, d)

    def store(s, e, v):
        base, off, t, k = s.place(e)
        if t == "f":
            v = s.as_f(v, e)
        base, off = s.far(base, off)
        s.emit("st", None, [s.reg(v)] + ([] if base is None else [base]), off=off)

    # -- calls
    def call(s, e):
        u, nm, A = s.u, e.func.id, e.args
        one = lambda op, t: (lambda a: (s.emit(op, a[1], [a[0]]), Val(t, a[1]))[1])((s.rr(s.ex(A[0])), s.new(t)))      # noqa: E731
        if nm == "trunc":
            return one("trunc", "i")
        if nm == "flt":
            return one("flt", "f")
        if nm in ("bits", "asf"):
            v = s.ex(A[0])
            return Val("i" if nm == "bits" else "f", v.r, v.c)
        if nm == "ptr":                                   # ptr(Record, byte address)
            v = s.ex(A[1])
            t = A[0].id
            if v.r is not None and s.cls[v.r] == "i":
                return Val(t, v.r)
            d = s.new(t)
            s.emit("mov", d, [s.reg(v)])
            return Val(t, d)
        if nm == "num":                                   # a pointer as a whole number
            v = s.ex(A[0])
            return Val("i", s.rr(v))
        if nm == "adr":                                   # the address of a field
            base, off, _, _ = s.place(A[0])
            if base is None:
                return Val("i", c=off)
            if not off:
                return Val("i", s.rr(Val("i", base)))
            d = s.new("i")
            s.emit("iadd", d, [s.rr(Val("i", base)), s.rr(Val("i", c=off))])
            return Val("i", d)
        if nm in ("wf", "wi"):                            # wf(address, k): the float k words further on
            a = s.ex(A[0])
            k = s.ex(A[1]) if len(A) > 1 else Val("i", c=0)
            t = "f" if nm == "wf" else "i"
            d = s.new(t)
            if a.c is not None and k.c is not None:
                s.emit("ld", d, [], off=a.c + 4 * k.c)
            elif k.c is not None:
                b, o = s.far(a.r, 4 * k.c)
                s.emit("ld", d, [b], off=o)
            else:
                x = s.new("i")
                s.emit("shl", x, [s.rr(k)], c=2)
                y = s.new("i")
                s.emit("iadd", y, [x, s.rr(a)])
                s.emit("ld", d, [y], off=0)
            return Val(t, d)
        if nm in ("putf", "puti"):                        # putf(address, value)
            a, v = s.ex(A[0]), s.ex(A[1])
            if nm == "putf":
                v = s.as_f(v, e)
            s.emit("st", None, [s.reg(v)] + ([] if a.c is not None else [a.r]), off=a.c or 0)
            return Val("i", c=0)
        if nm in ("min", "max"):                          # as Python's: the first, unless the second is smaller (greater)
            a, b = s.ex(A[0]), s.ex(A[1])
            fl = "f" in (a.t, b.t)
            if fl:
                a, b = s.as_f(a, e), s.as_f(b, e)
            d = s.new(a.t)
            s.emit("mov", d, [s.rr(a)])
            y = s.rr(b)
            s.emit("sel", d, [d, y, d, y], c="LT" if nm == "min" else "GT", f=fl, swap=1)
            return Val(a.t, d)
        if nm in u.asm:
            types, ret, _, _ = u.asm[nm]
        elif nm in u.fn:
            types, ret = [a.annotation.id for a in u.fn[nm].args.args], u.fn[nm].returns.id if u.fn[nm].returns else None
        else:
            s.err(e, "unknown function")
        V = []
        for a, t in zip(A, types):
            v = s.ex(a)
            if t == "f":
                v = s.as_f(v, e)
            elif v.t == "f":
                s.err(e, "float where a whole number is wanted")
            V.append(v)
        if len(A) != len(types):
            s.err(e, "arguments")
        if nm not in u.asm and u.mark(nm) == "inline":
            return s.inline(nm, V, types, ret)
        regs = [s.reg(v) for v in V]
        d = s.new(ret) if ret else None
        s.emit("call", d, regs, fn=nm)
        return Val(ret or "i", d, None if ret else 0)

    def inline(s, nm, V, types, ret):
        d = s.u.fn[nm]
        keep, s.scope = s.scope, {}
        for a, v, t in zip(d.args.args, V, types):
            s.scope[a.arg] = Val(t if t in s.u.recs or t == "f" else v.t if v.t in s.u.recs else t, v.r, v.c)
        end = s.label()
        r = s.new(ret) if ret else None
        s.inl.append((end, r, ret))
        kl, s.loops = s.loops, []
        s.body(d.body)
        s.loops = kl
        s.inl.pop()
        if s.ops and s.ops[-1].op == "jmp" and s.ops[-1].a["l"] == end:
            s.ops.pop()
        s.emit("lab", l=end)
        s.scope = keep
        return Val(ret or "i", r, None if ret else 0)

    # -- conditions
    def cond(s, e, t, o, nxt):
        """jump to t when true, to o when false; nxt is the label that follows"""
        if isinstance(e, ast.BoolOp):
            isand = isinstance(e.op, ast.And)
            for x in e.values[:-1]:
                m = s.label()
                if isand:
                    s.cond(x, m, o, m)
                else:
                    s.cond(x, t, m, m)
                s.emit("lab", l=m)
            return s.cond(e.values[-1], t, o, nxt)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return s.cond(e.operand, o, t, nxt)
        if isinstance(e, ast.Compare):
            a, b, c = s.ex(e.left), s.ex(e.comparators[0]), CMP[type(e.ops[0])]
            fl = "f" in (a.t, b.t)
            if fl:
                a, b = s.as_f(a, e), s.as_f(b, e)
        else:
            a, b, c, fl = s.ex(e), Val("i", c=0), "NE", False
            if a.t == "f":
                s.err(e, "a float as a condition")
        if a.c is not None and b.c is not None and not fl:
            p, q = (z - (1 << 32) if z >> 31 else z for z in (a.c, b.c))
            yes = dict(LT=p < q, LE=p <= q, GT=p > q, GE=p >= q, EQ=p == q, NE=p != q)[c]
            s.emit("jmp", l=t if yes else o)
            return
        x = s.rr(a)
        zero = not fl and b.c == 0
        y = [] if zero else [s.rr(b)]
        if nxt == t:
            s.emit("br", None, [x] + y, c=NEG[c], f=fl, l=o)
        else:
            s.emit("br", None, [x] + y, c=c, f=fl, l=t)
            if nxt != o:
                s.emit("jmp", l=o)

    # -- statements
    def body(s, B):
        for x in B:
            s.st(x)

    def assign(s, t, v, e):
        if isinstance(t, ast.Name):
            old = s.scope.get(t.id)
            if old is not None and old.r is not None and old.t != "const":
                if old.t == "f":
                    v = s.as_f(v, e)
                elif v.t == "f":
                    s.err(e, "changes its type")
                s.emit("mov", old.r, [s.reg(v)])
            else:
                d = s.new(v.t)
                s.emit("mov", d, [s.reg(v)])
                s.scope[t.id] = Val(v.t, d)
        else:
            s.store(t, v)

    def st(s, x):
        if isinstance(x, ast.Expr):
            if not isinstance(x.value, ast.Constant):
                s.ex(x.value)
        elif isinstance(x, ast.Assign):
            t = x.targets[0]
            if isinstance(t, ast.Tuple):
                V = [s.ex(v) for v in x.value.elts]
                C = []
                for v in V:
                    d = s.new(v.t)
                    s.emit("mov", d, [s.reg(v)])
                    C.append(Val(v.t, d))
                for a, v in zip(t.elts, C):
                    s.assign(a, v, x)
            else:
                v = s.ex(x.value)
                for t in x.targets:
                    s.assign(t, v, x)
        elif isinstance(x, ast.AugAssign):
            s.assign(x.target, s.ex(ast.copy_location(ast.BinOp(x.target, x.op, x.value), x)), x)
        elif isinstance(x, ast.If):
            t, o, end = s.label(), s.label(), s.label()
            s.cond(x.test, t, o if x.orelse else end, t)
            s.emit("lab", l=t)
            s.body(x.body)
            if x.orelse:
                s.emit("jmp", l=end)
                s.emit("lab", l=o)
                s.body(x.orelse)
            s.emit("lab", l=end)
        elif isinstance(x, ast.While):
            top, test, end = s.label(), s.label(), s.label()
            forever = isinstance(x.test, ast.Constant)
            if not forever:
                s.emit("jmp", l=test)
            s.emit("lab", l=top, loop=1)
            s.loops.append((test if not forever else top, end))
            s.body(x.body)
            s.loops.pop()
            if forever:
                s.emit("jmp", l=top)
            else:
                s.emit("lab", l=test)
                s.cond(x.test, top, end, end)
            s.emit("lab", l=end, loop=-1)
        elif isinstance(x, ast.For):
            R = x.iter.args
            a, b = (ast.Constant(0), R[0]) if len(R) == 1 else R[:2]
            s.assign(x.target, s.ex(a), x)
            top, inc, test, end = s.label(), s.label(), s.label(), s.label()
            hi = s.ex(b)
            if hi.c is None:
                h = s.new("i")
                s.emit("mov", h, [s.rr(hi)])
                hi = Val("i", h)
                s.emit("jmp", l=test)
            s.emit("lab", l=top, loop=1)
            s.loops.append((inc, end))
            s.body(x.body)
            s.loops.pop()
            s.emit("lab", l=inc)
            s.st(ast.copy_location(ast.AugAssign(x.target, ast.Add(), ast.Constant(1)), x))
            s.emit("lab", l=test)
            s.emit("br", None, [s.scope[x.target.id].r, s.rr(hi)], c="LT", f=False, l=top)
            s.emit("lab", l=end, loop=-1)
        elif isinstance(x, ast.Break):
            s.emit("jmp", l=s.loops[-1][1])
        elif isinstance(x, ast.Continue):
            s.emit("jmp", l=s.loops[-1][0])
        elif isinstance(x, ast.Return):
            if s.inl:
                end, r, t = s.inl[-1]
                if x.value is not None and r is not None:
                    v = s.ex(x.value)
                    s.emit("mov", r, [s.reg(s.as_f(v, x) if t == "f" else v)])
                s.emit("jmp", l=end)
            else:
                v = s.ex(x.value) if x.value is not None else None
                if v is not None and s.ret_t == "f":
                    v = s.as_f(v, x)
                s.emit("ret", None, [s.reg(v)] if v is not None else [])
        elif isinstance(x, ast.Pass):
            pass
        else:
            s.err(x, "statement")

    # -- tidying: constants kept in a register inside a straight run, copies of copies, dead steps, jumps to the next line
    def tidy(s):
        for _ in range(4):
            O, defs, uses = s.ops, {}, {}
            for o in O:
                if o.d is not None:
                    defs[o.d] = defs.get(o.d, 0) + 1
                for x in o.s:
                    uses[x] = uses.get(x, 0) + 1
            par = {r for r, _ in s.params}
            # d = mov x, d set once, x set once: use x for d
            sub = {}
            for o in O:
                if o.op == "mov" and defs[o.d] == 1 and o.d not in par and (defs.get(o.s[0], 0) == 1 and o.s[0] not in par or defs.get(o.s[0], 0) == 0) and s.cls[o.d] == s.cls[o.s[0]]:
                    sub[o.d] = o.s[0]

            def root(r):
                while r in sub:
                    r = sub[r]
                return r
            # x = op ...; d = mov x, x used once and just before: write into d
            for a, b in zip(O, O[1:]):
                if a.op == "nop":
                    continue                          # already moved into the one before
                if b.op == "mov" and a.d is not None and a.d == b.s[0] and uses.get(a.d) == 1 and defs[a.d] == 1 and s.cls[a.d] == s.cls[b.d] and b.d not in sub and a.op != "sel":
                    a.d, b.op = b.d, "nop"
                elif b.op == "mov" and a.op in ("ld", "li") and a.d == b.s[0] and uses.get(a.d) == 1 and defs[a.d] == 1 and b.d not in sub:
                    a.d, b.op = b.d, "nop"            # straight into an address register
            for o in O:
                o.s = [root(r) for r in o.s]
            N = []
            for k, o in enumerate(O):
                if o.op == "nop" or o.op == "mov" and o.d in sub or o.op == "mov" and o.d == o.s[0]:
                    continue
                if o.op == "jmp" and N and N[-1].op in ("jmp", "ret"):
                    continue
                N.append(o)
            # a jump to the next line; code after a jump that no label reaches
            M, dead = [], False
            for k, o in enumerate(N):
                if o.op == "lab":
                    dead = False
                if dead:
                    continue
                if o.op == "jmp":
                    j = k + 1
                    while j < len(N) and N[j].op == "lab" and N[j].a["l"] != o.a["l"]:
                        j += 1
                    if j < len(N) and N[j].op == "lab":
                        continue
                M.append(o)
                dead = o.op in ("jmp", "ret")
            used = {o.a["l"] for o in M if o.op in ("jmp", "br")}
            M = [o for o in M if o.op != "lab" or o.a["l"] in used or o.a.get("loop")]
            live = {x for o in M for x in o.s}
            M = [o for o in M if not (o.d is not None and o.d not in live and o.op not in ("call",))]
            s.ops = M


# ---- C ----------------------------------------------------------------------------------------------------------------
CPRE = r"""
#include <stdint.h>
#include <string.h>
typedef uint32_t u32; typedef int32_t s32;
static u32 L1[0x40000], *DD;                               /* 0x240000.. (1 MB), and the sound memory from 0x80600000 */
#ifdef CHECKED                                             /* every address tested: outside the memory there is, or not on a word */
#include <stdio.h>
#include <stdlib.h>
static u32 *AT(u32 a, const char *f, int l) { if ((a & 3) || !(a - 0x240000u < 0x100000u || a - 0x80600000u < 0x1000000u)) { printf("bad address %08x in %s, line %d\n", a, f, l); fflush(stdout); exit(3); } return a >> 31 ? &DD[(a - 0x80600000u) >> 2] : &L1[(a - 0x240000u) >> 2]; }
#define M(a) (*AT(a, __func__, __LINE__))
#else
#define M(a) (*((u32)(a) >> 31 ? &DD[((u32)(a) - 0x80600000u) >> 2] : &L1[((u32)(a) - 0x240000u) >> 2]))
#endif
static float F(u32 x) { float y; memcpy(&y, &x, 4); return y; }
static u32 U(float x) { u32 y; memcpy(&y, &x, 4); return y; }
"""
COP = dict(fadd="U(F({0}) + F({1}))", fsub="U(F({0}) - F({1}))", fmul="U(F({0}) * F({1}))", iadd="{0} + {1}", isub="{0} - {1}", imul="{0} * {1}", iand="{0} & {1}", ior="{0} | {1}", ixor="{0} ^ {1}")
COP.update({"iand": "{0} & {1}"})
CC = dict(LT="<", LE="<=", GT=">", GE=">=", EQ="==", NE="!=")


def to_c(u):
    out = [CPRE]
    sig = lambda n, d: f"static u32 {n}({', '.join(f'u32 v{r}' for r, _ in d.params) or 'void'})"      # noqa: E731
    for n, (types, ret, _, c) in u.asm.items():
        out.append(c)
    for n, d in u.ir.items():
        out.append(sig(n, d) + ";")
    for n, d in u.ir.items():
        out.append(sig(n, d) + " {")
        regs = sorted({r for o in d.ops for r in ([o.d] if o.d else []) + o.s} - {r for r, _ in d.params})
        if regs:
            out.append("  u32 " + ", ".join(f"v{r} = 0" for r in regs) + ";")
        for o in d.ops:
            v = [f"v{x}" for x in o.s]
            k, a = o.op, o.a
            if k == "li":
                t = f"v{o.d} = {a['c']:#x}u;"
            elif k == "mov":
                t = f"v{o.d} = {v[0]};"
            elif k in COP:
                t = f"v{o.d} = {COP[k].format(*v)};"
            elif k == "shl":
                t = f"v{o.d} = {v[0]} << {a['c']};"
            elif k == "shr":
                t = f"v{o.d} = {v[0]} >> {a['c']};"
            elif k == "flt":
                t = f"v{o.d} = U((float)(s32){v[0]});"
            elif k == "trunc":
                t = f"v{o.d} = (u32)(s32)F({v[0]});"
            elif k == "ld":
                t = f"v{o.d} = M({v[0] + ' + ' if v else ''}{a['off']:#x}u);"
            elif k == "st":
                t = f"M({v[1] + ' + ' if len(v) > 1 else ''}{a['off']:#x}u) = {v[0]};"
            elif k == "sel":                              # d = s1 if (s1 c s0) else d
                x, y = (f"F({v[1]})", f"F({v[0]})") if a["f"] else (f"(s32){v[1]}", f"(s32){v[0]}")
                t = f"if ({x} {CC[a['c']]} {y}) v{o.d} = {v[3]};"
            elif k == "br":
                b = v[1] if len(v) > 1 else "0"
                x, y = (f"F({v[0]})", f"F({b})") if a["f"] else (f"(s32){v[0]}", f"(s32){b}")
                t = f"if ({x} {CC[a['c']]} {y}) goto {a['l']};"
            elif k == "jmp":
                t = f"goto {a['l']};"
            elif k == "lab":
                t = f"{a['l']}: ;"
            elif k == "call":
                t = (f"v{o.d} = " if o.d else "") + f"{a['fn']}({', '.join(v)});"
            elif k == "ret":
                t = f"return {v[0] if v else 0};"
            else:
                raise CE(k)
            out.append("  " + t)
        out.append("}")
    return "\n".join(out) + "\n"


# ---- SHARC+ -----------------------------------------------------------------------------------------------------------
RPOOL = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]    # R14, R15: for what does not fit in registers
IPOOL = [0, 1, 2, 3]                                      # I4, I5: the same, for addresses
SOP = dict(fadd="F{d} = F{0} + F{1}", fsub="F{d} = F{0} - F{1}", fmul="F{d} = F{0} * F{1}", iadd="R{d} = R{0} + R{1}", isub="R{d} = R{0} - R{1}", imul="R{d} = R{0} * R{1} (SSI)",
           iand="R{d} = R{0} AND R{1}", ior="R{d} = R{0} OR R{1}", ixor="R{d} = R{0} XOR R{1}")


class Alloc:
    """registers for one function; done: name -> what a finished function clobbers and where it wants its arguments"""
    def __init__(s, f, done):
        s.f, O = f, f.ops
        n = len(O)
        at = {o.a["l"]: k for k, o in enumerate(O) if o.op == "lab"}
        succ = [([] if o.op in ("jmp", "ret") else [k + 1] if k + 1 < n else []) + ([at[o.a["l"]]] if o.op in ("jmp", "br") else []) for k, o in enumerate(O)]
        live = [set() for _ in range(n + 1)]
        ch = True
        while ch:
            ch = False
            for k in range(n - 1, -1, -1):
                o, x = O[k], set()
                for j in succ[k]:
                    x |= live[j]
                if o.d is not None and o.op != "sel":
                    x.discard(o.d)
                x |= set(o.s)
                if x != live[k]:
                    live[k], ch = x, True
        lo, hi, w = {}, {}, {}
        depth, dep = 0, []
        for k, o in enumerate(O):
            if o.op == "lab":
                depth += o.a.get("loop", 0)
            dep.append(depth)
            for r in live[k]:
                lo.setdefault(r, k)
                hi[r] = k
            if o.d is not None:
                lo.setdefault(o.d, k)
                hi[o.d] = max(hi.get(o.d, k), k)
                # an interval that begins at a definition begins just after the reads of that step
            for r in o.s + ([o.d] if o.d is not None else []):
                w[r] = w.get(r, 0) + 8 ** min(depth, 4)
        for r, _ in f.params:
            lo[r] = -1
            hi.setdefault(r, -1)
        # live just before step k = read there; the value lives over [lo, hi]; two may share when one ends where the other begins by definition
        first_def = {r: lo[r] for r in lo}
        for r in lo:
            if lo[r] >= 0 and r in live[lo[r]] and not (O[lo[r]].d == r):
                first_def[r] = lo[r] - 1                  # live on entry of a stretch (loop): taken from the step before
        s.live = live
        calls = [(k, done[o.a["fn"]]["clob"]) for k, o in enumerate(O) if o.op == "call"]
        s.loc, active = {}, []
        s.slots = 0
        hint = {}
        for o in O:
            if o.op == "mov" and f.cls[o.d] == f.cls[o.s[0]]:
                hint.setdefault(o.d, []).append(o.s[0])
                hint.setdefault(o.s[0], []).append(o.d)
        order = sorted(lo, key=lambda r: (first_def[r], r))
        for r in order:
            a, b = first_def[r], hi[r]
            active = [q for q in active if hi[q] > a or (hi[q] == a and lo[q] == a and first_def[q] == a)]
            bad = {s.loc[q] for q in active if f.cls[q] == f.cls[r]}
            c = f.cls[r]
            for k, clob in calls:
                if a < k < b or a < k <= b and (r in s.after(k, succ, live)):
                    bad |= {x for x in clob if x[0] == c}
            free = [(c, x) for x in (RPOOL if c == "r" else IPOOL) if (c, x) not in bad]
            pick = next((s.loc[h] for h in hint.get(r, []) if s.loc.get(h) in free), None) or (free[0] if free else None)
            if pick is None:
                # the least used of those here goes to memory
                can = [q for q in active if f.cls[q] == c and s.loc[q][0] != "m" and not any((c, s.loc[q][1]) in clob and a < k < b for k, clob in calls)]
                can = [q for q in can if not any(first_def[q2] < hi[r] and hi[q2] > a and q2 != q and s.loc.get(q2) == s.loc[q] for q2 in active)]
                worst = min(can + [r], key=lambda q: w[q] / (hi[q] - first_def[q] + 1))
                if worst != r:
                    pick = s.loc[worst]
                    s.loc[worst] = s.mem()
                    active.remove(worst)
                else:
                    s.loc[r] = s.mem()
                    continue
            s.loc[r] = pick
            active.append(r)
        s.check(O, live, succ, calls)

    def mem(s):
        s.slots += 1
        return ("m", s.slots - 1)

    @staticmethod
    def after(k, succ, live):
        x = set()
        for j in succ[k]:
            x |= live[j]
        return x

    def check(s, O, live, succ, calls):
        """no two values alive at the same time in one register, none alive over a call that spoils it: tested after the fact, not trusted"""
        for k, o in enumerate(O):
            x = s.after(k, succ, live)
            seen = {}
            for r in x:
                p = s.loc[r]
                if p in seen:
                    raise CE(f"{s.f.name}: step {k} {o}: v{r} and v{seen[p]} share {p}")
                seen[p] = r
            if o.d is not None and o.d not in x and s.loc[o.d] in seen:
                raise CE(f"{s.f.name}: step {k}: a dead result lands on a live value")
        for k, clob in calls:
            for r in s.after(k, succ, live) - {O[k].d}:
                if s.loc[r] in clob:
                    raise CE(f"{s.f.name}: step {k}: v{r} is lost in a call")


def order_of(u):
    out = []

    def go(n, path=()):
        if n in path:
            raise CE("recursion: " + " ".join(path + (n,)))
        if n in out or n in u.asm:
            return
        for o in u.ir[n].ops:
            if o.op == "call":
                go(o.a["fn"], path + (n,))
        out.append(n)
    for n in u.ir:
        go(n)
    return out


def to_sharc(u, spill_at):
    """-> ({function: [lines]}, spill words, facts). Every function is `name.`; results in R0"""
    done = {n: dict(clob=set(c), args=a, slots=0) for n, (_, _, (a, c), _) in u.asm.items()}
    text, used, facts = {}, 0, {}
    for n in order_of(u):
        d = u.ir[n]
        A = Alloc(d, done)
        base = spill_at + 4 * used
        used += A.slots
        L, clob = [], set()
        loc = lambda r: A.loc[r]                          # noqa: E731,B023
        addr = lambda p: f"{base + 4 * p[1]:#x}"          # noqa: E731,B023
        cache = {}                                        # I4, I5 -> the value they hold

        def rin(r, k):
            """the register to read r from; k: which scratch"""
            p = loc(r)                                    # noqa: B023
            if p[0] == "r":
                return p[1]
            if p[0] == "i":
                L.append(f"R{14 + k} = I{p[1]};")         # noqa: B023
            else:
                L.append(f"R{14 + k} = DM({addr(p)});")   # noqa: B023
            clob.add(("r", 14 + k))                       # noqa: B023
            return 14 + k

        def iin(r):
            p = loc(r)                                    # noqa: B023
            if p[0] == "i":
                return p[1]
            for x, h in cache.items():                    # noqa: B023
                if h == r:
                    return x
            x = 5 if 4 in cache and (5 not in cache or list(cache)[0] == 5) else 4      # noqa: B023
            cache.pop(x, None)                            # noqa: B023
            cache[x] = r                                  # noqa: B023
            clob.add(("i", x))                            # noqa: B023
            L.append(f"I{x} = R{p[1]};" if p[0] == "r" else f"I{x} = DM({addr(p)});")       # noqa: B023
            return x

        def forget(r):
            for x in [x for x, h in cache.items() if h == r]:      # noqa: B023
                del cache[x]                              # noqa: B023

        def out(r, make):
            """make(register number) -> the line that writes an R register"""
            p = loc(r)                                    # noqa: B023
            forget(r)
            if p[0] == "r":
                clob.add(p)                               # noqa: B023
                L.append(make(p[1]))                      # noqa: B023
            else:
                clob.add(("r", 14))                       # noqa: B023
                L.append(make(14))                        # noqa: B023
                L.append(f"I{p[1]} = R14;" if p[0] == "i" else f"DM({addr(p)}) = R14;")     # noqa: B023
                if p[0] == "i":
                    clob.add(p)                           # noqa: B023

        def move(dst, src):
            """location to location"""
            if dst == src:
                return
            a = lambda p: f"DM({addr(p)})" if p[0] == "m" else f"DM({p[1]:#x})" if p[0] == "M" else f"{p[0].upper()}{p[1]}"      # noqa: E731,B023
            if dst[0] in "mM" and src[0] in "mM":
                clob.add(("r", 14))                       # noqa: B023
                L.append(f"R14 = {a(src)};")              # noqa: B023
                L.append(f"{a(dst)} = R14;")              # noqa: B023
            else:
                L.append(f"{a(dst)} = {a(src)};")         # noqa: B023
            if dst[0] in "ri":
                clob.add(dst)                             # noqa: B023

        for k, o in enumerate(d.ops):
            q, a, v = o.op, o.a, o.s
            if q in ("lab", "call"):
                cache.clear()
            if q == "li":
                p = loc(o.d)
                forget(o.d)
                if p[0] == "i":
                    clob.add(p)
                    L.append(f"I{p[1]} = {a['c']:#x};")
                else:
                    out(o.d, lambda r: f"R{r} = {a['c']:#x};")     # noqa: B023
            elif q == "mov":
                forget(o.d)
                move(loc(o.d), loc(v[0]))
            elif q in SOP:
                x = rin(v[0], 0)
                y = x if v[1] == v[0] else rin(v[1], 1)
                out(o.d, lambda r: SOP[q].format(x, y, d=r) + ";")         # noqa: B023
            elif q in ("shl", "shr"):
                x = rin(v[0], 0)
                out(o.d, lambda r: f"R{r} = LSHIFT R{x} BY {a['c'] if q == 'shl' else -a['c']};")       # noqa: B023
            elif q == "flt":
                x = rin(v[0], 0)
                out(o.d, lambda r: f"F{r} = FLOAT R{x};")          # noqa: B023
            elif q == "trunc":
                x = rin(v[0], 0)
                out(o.d, lambda r: f"R{r} = TRUNC F{x};")          # noqa: B023
            elif q == "ld":
                src = f"DM({a['off']:#x})" if not v else f"DM({a['off'] // 4}, I{iin(v[0])})"
                if a["off"] % 4:
                    raise CE("offset")
                p = loc(o.d)
                if p[0] == "i":
                    forget(o.d)
                    clob.add(p)
                    L.append(f"I{p[1]} = {src};")
                else:
                    out(o.d, lambda r: f"R{r} = {src};")           # noqa: B023
            elif q == "st":
                dst = f"DM({a['off']:#x})" if len(v) == 1 else f"DM({a['off'] // 4}, I{iin(v[1])})"
                L.append(f"{dst} = R{rin(v[0], 0)};")
            elif q == "sel":
                x, y = rin(v[1], 1), rin(v[0], 0)
                c = "F" if a["f"] else "R"
                L.append(f"COMP({c}{x}, {c}{y});")
                p = loc(o.d)
                if p[0] == "r":
                    clob.add(p)
                    L.append(f"IF {a['c']} R{p[1]} = PASS R{x};")
                else:
                    L.append(f"IF {a['c']} R{y} = PASS R{x};")
                    move(p, ("r", y))
                forget(o.d)
            elif q == "br":
                x = rin(v[0], 0)
                if len(v) == 1:
                    L.append(f"R{x} = PASS R{x};")
                else:
                    y = rin(v[1], 1)
                    c = "F" if a["f"] else "R"
                    L.append(f"COMP({c}{x}, {c}{y});")
                L.append(f"IF {a['c']} JUMP {a['l']};")
            elif q == "jmp":
                L.append(f"JUMP {a['l']};")
            elif q == "lab":
                L.append(f"{a['l']}:")
            elif q == "call":
                want = done[a["fn"]]["args"]
                todo = [(w, loc(r)) for w, r in zip(want, v) if w is not None and w != loc(r)]
                while todo:                               # all at once: first those whose place nobody still needs
                    j = next((j for j, (w, _) in enumerate(todo) if not any(x == w for i, (_, x) in enumerate(todo) if i != j)), None)
                    if j is None:                         # a ring: one goes aside
                        w, x = todo[0]
                        move(("r", 15), x)
                        todo = [(p, ("r", 15) if y == x else y) for p, y in todo]
                        continue
                    move(*todo.pop(j))
                L.append(f"CALL {a['fn']}.;")
                clob |= done[a["fn"]]["clob"]
                if o.d is not None:
                    move(loc(o.d), ("r", 0))
            elif q == "ret":
                if v:
                    move(("r", 0), loc(v[0]))
                L.append("RTS;")
            else:
                raise CE(q)
        args = []
        for r, _ in d.params:
            p = A.loc.get(r)
            args.append(None if p is None else ("M", base + 4 * p[1]) if p[0] == "m" else p)
        if d.ret_t:
            clob.add(("r", 0))
        clob |= {p for p in args if p and p[0] in "ri"}
        done[n] = dict(clob=clob, args=args, slots=A.slots)
        L = vy_sched.schedule(L, lambda at: spill_at <= at < spill_at + 4 * used)     # noqa: B023
        text[n] = [f".GLOBAL {n}.;", f"{n}.:"] + L
        facts[n] = (sum(not x.endswith(":") and not x.startswith(".") for x in L), A.slots)
    return text, used, facts, done
