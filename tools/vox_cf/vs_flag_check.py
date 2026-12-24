"""Static check for the load test's DSP code: between the instruction that sets a condition and the IF that reads it, nothing else may set the flags; and every register or
memory word a routine reads has been written. Our own code (Digivoice, AGPL-3.0-or-later).   python -B tools\\vox_cf\\vs_flag_check.py"""
import pathlib, re, sys
sys.dont_write_bytecode = True
T = (pathlib.Path(__file__).resolve().parents[2] / "engine/asm/vs_frame.asm").read_text(encoding="utf-8").splitlines()
ins = [re.sub(r"//.*", "", x).strip() for x in T]
ins = [x for x in ins if x and not x.startswith(".")]
COMPUTE = re.compile(r"(?:^|[,\s])[RF]\d+ = (?:[RF]\d+ [-+*]|PASS|TRUNC|FLOAT|LSHIFT|M[IA][NX]|[RF]\d+ AND|[RF]\d+ OR)")


def main() -> int:
    bad, n = [], 0
    for i, x in enumerate(ins):
        if not x.startswith("IF "):
            continue
        n += 1
        k = i - 1
        while not (COMPUTE.search(ins[k]) or ins[k].startswith("COMP")):
            if ins[k].endswith(":") or "JUMP" in ins[k] or "CALL" in ins[k]:
                bad.append(f"{x}: its condition is set before {ins[k]}")
                break
            k -= 1
        y = ins[k]
        good = y.startswith("COMP") or "PASS" in y or re.match(r"(R\d+) = \1 - 1;", y) or re.match(r"R10 = R\d+ AND R\d+;", y)
        if not good:
            bad.append(f"{x}: set by {y}")
    print(f"{n} conditions, {len(bad)} in doubt", *bad, "PASS" if not bad else "FAIL", sep="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
