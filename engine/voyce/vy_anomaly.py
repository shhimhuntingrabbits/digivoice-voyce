"""Voyce stage 3, final check (2026-12-22): does the chip code hold any instruction order on Analog Devices' list of known ADSP-21569 faults?   python -B engine/voyce/vy_anomaly.py [chip folder]

The four entries that depend on instruction order, as digikit's issue 289 (Angel Linares, github.com/ElekLabs/digikit/issues/289, read 2026-12-22) words them from ADI's list of January 2026:
20000002 a compute that writes the very register it moves into an address register in the same instruction; 20000069 a load of PCSTK or MODE1STK; 20000096 a bit operation on USTAT;
20000072 a float result in F0, then a compute with one operand or none: a stall only, counted here. Our own code (Digivoice, AGPL-3.0-or-later)."""
import pathlib, re, sys
HERE = pathlib.Path(__file__).resolve().parent
DAG = re.compile(r"^([IMLB]\d+)\s*=\s*([RF])(\d+)$")
ONE = re.compile(r"^[RF]\d+ = (PASS |FLOAT |TRUNC |FIX |ABS |-?0$|LSHIFT)|^[RF]\d+ = -?[RF]\d+$")


def scan(text):
    ins = [re.sub(r"\s+", " ", x.split("//")[0]).strip().rstrip(";") for x in text.splitlines()]
    ins = [x for x in ins if x and not x.endswith(":") and not x.startswith(".")]
    a = b = c = d = moves = 0
    for k, x in enumerate(ins):
        p = [y.strip() for y in re.split(r",(?![^()]*\))", x)]
        w = {re.match(r"^[RF](\d+) =", y).group(1) for y in p if re.match(r"^[RF](\d+) =", y) and "DM(" not in y and "PM(" not in y}
        for y in p:
            m = DAG.match(y)
            if m and len(p) > 1:
                moves += 1
                a += m.group(3) in w
        b += bool(re.search(r"\b(PCSTK|MODE1STK)\s*=", x))
        c += "USTAT" in x
        if re.match(r"^F0 = ", p[0]) and k + 1 < len(ins):
            d += bool(ONE.match(re.split(r",(?![^()]*\))", ins[k + 1])[0].strip()))
    return dict(instructions=len(ins), moves=moves, a=a, b=b, c=c, d=d)


if __name__ == "__main__":
    assert scan("R2 = R2 + R3, I0 = R2;")["a"] == 1 and scan("F13 = FLOAT R2, M4 = R2;")["a"] == 0 and scan("PCSTK = R1;")["b"] == 1       # it can find one
    f = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((HERE / "chip").glob("*/vy_engine.json"))[-1].parent
    bad = 0
    for n in ("vy_l1.asm", "vy_l2.asm"):
        s = scan((f / n).read_text(encoding="utf-8"))
        bad += s["a"] + s["b"] + s["c"]
        print(f"{f.name}/{n}: {s['instructions']:,} instructions; 20000002: {s['a']} (of {s['moves']} computes with a move into an address register); 20000069: {s['b']}; 20000096: {s['c']}; 20000072, a stall only: {s['d']}")
    s = scan((HERE / "vy_load.asm").read_text(encoding="utf-8"))
    bad += s["a"] + s["b"] + s["c"]
    print(f"vy_load.asm: {s}")
    print("PASS" if not bad else "FAIL")
    raise SystemExit(bool(bad))
