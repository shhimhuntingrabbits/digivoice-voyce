"""Every instruction of the load test singers' DSP code against code that has run on a Digitone II (2026-12-20).

    python -B tools\\vox_cf\\vs_form_audit.py       # a NEW tools/vox_cf/singtest/formaudit_<stamp>/report.txt

Tiers, best first, for each instruction's form (its opcode and fields, register numbers and constants masked; vox_stock_form_audit.py's method and stock database):
stock's own DSP code; dnfw's Waverider objects (run on its owner's unit); the VOX build that sang on our owner's unit on 2026-12-16 (engine eng_261216-174352, emu
variant; not every instruction of it is proven to have run). What is left is listed by name. Exit 0 = nothing left."""
from __future__ import annotations
import collections, datetime, json, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent / "vox_asm")]
import vox_stock_form_audit as A                  # noqa: E402
import vs_build as VB                             # noqa: E402


def main() -> int:
    out = VB.OUT / f"formaudit_{datetime.datetime.now():%y%m%d-%H%M%S}"
    out.mkdir()
    spec = VB.S.load_spec()
    mem = A.sharcldr.LoadedMemory.from_stream(VB.S.section7(VB.S.stock7(), spec))
    stock = A.Corpus(A.stock_rows(A.stock_db(None, out)))
    wave = A.Corpus(A.dnfw_rows(mem))
    e = json.loads((HERE / "eng_261216-174352" / "vox_engine.json").read_text(encoding="utf-8"))

    def code(blob, base):
        for sw, ins in A.walk(blob, base):
            if ins.kind == "unknown":
                break
            yield sw, ins.type_name, ins.raw, A.render(sw, ins, mem), ins
    vox = A.Corpus(r[:4] for b, k in (("L1", "l1_emu"), ("REC", "l2_emu")) for r in code(bytes.fromhex(e[k]), e["bases"][b]))
    tiers, left = collections.Counter(), collections.defaultdict(list)
    blob = bytes.fromhex(spec["l1"])
    end = 0
    for sw, form, raw, mn, ins in code(blob, VB.S.E.L1_CODE_SW):
        end = 2 * (sw - VB.S.E.L1_CODE_SW) + ins.length_bytes
        for nm, c in (("stock", stock), ("dnfw's Waverider", wave), ("VOX, 2026-12-16", vox)):
            if c.judge(ins, mn)[0] not in ("FORM", "BITS"):
                tiers[nm] += 1
                break
        else:
            left[form, A.mask(mn)].append((sw, f"{raw:012x}", mn, [c.judge(ins, mn)[0] for c in (stock, wave, vox)]))
    rows = [f"Forms of {sum(tiers.values()) + sum(map(len, left.values()))} instructions, engine {pathlib.Path(spec['folder']).name}; code walked to byte {end:,} of {len(blob):,}",
            "corpora (instructions): stock %d, Waverider %d, VOX that sang %d" % (stock.n, wave.n, vox.n)] + [f"  seen in {k}: {v}" for k, v in tiers.items()] + [f"  seen nowhere: {sum(map(len, left.values()))} in {len(left)} forms"]
    for (form, m), v in sorted(left.items(), key=lambda kv: -len(kv[1])):
        rows.append(f"    {form:10} {m}   x{len(v)}; e.g. sw {v[0][0]:#x} {v[0][1]} {v[0][2]} {v[0][3]}")
    (out / "report.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows) + f"\n{out}")
    return 0 if not left and end == len(blob) else 1


if __name__ == "__main__":
    raise SystemExit(main())
