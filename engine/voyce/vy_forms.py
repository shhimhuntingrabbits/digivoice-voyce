"""Voyce stage 3 (2026-12-22): every instruction of the chip code against code that has run on a Digitone II (tools/vox_cf/vs_form_audit.py's method and tiers, on both of Voyce's parts).

    python -B engine/voyce/vy_forms.py            -> engine/voyce/checks/<time>_forms.txt; exit 0 = nothing left that has run nowhere
Our own code (Digivoice, AGPL-3.0-or-later)."""
from __future__ import annotations
import collections, datetime, json, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(ROOT / "tools/vox_cf"), str(ROOT / "tools/vox_asm")]
import vy_link as L                                   # noqa: E402
import vox_stock_form_audit as A                      # noqa: E402
import vs_build as VB                                 # noqa: E402


def main() -> int:
    stamp = f"{datetime.datetime.now():%y%m%d-%H%M%S}"
    spec, vs = L.load_spec(), VB.S.load_spec()
    mem = A.sharcldr.LoadedMemory.from_stream(VB.S.section7(VB.S.stock7(), vs))
    work = HERE / "checks" / f"{stamp}_forms_work"
    work.mkdir()

    def code(blob, base):
        for sw, ins in A.walk(blob, base):
            if ins.kind == "unknown":
                break
            yield sw, ins.type_name, ins.raw, A.render(sw, ins, mem), ins
    e = json.loads((ROOT / "tools/vox_cf/eng_261216-174352/vox_engine.json").read_text(encoding="utf-8"))
    C = [("the load test, on the unit 2026-12-20", A.Corpus(r[:4] for r in code(bytes.fromhex(vs["l1"]), VB.S.E.L1_CODE_SW))), ("stock", A.Corpus(A.stock_rows(A.stock_db(None, work)))),
         ("dnfw's Waverider", A.Corpus(A.dnfw_rows(mem))), ("VOX, 2026-12-16", A.Corpus(r[:4] for b, k in (("L1", "l1_emu"), ("REC", "l2_emu")) for r in code(bytes.fromhex(e[k]), e["bases"][b])))]
    tiers, left, rows, whole = collections.Counter(), collections.defaultdict(list), [], True
    for n in ("L1", "L2"):
        blob, end = bytes.fromhex(spec[n.lower()]), 0
        for sw, form, raw, mn, ins in code(blob, L.BASES[n]):
            end = 2 * (sw - L.BASES[n]) + ins.length_bytes
            for nm, c in C:
                if c.judge(ins, mn)[0] not in ("FORM", "BITS"):
                    tiers[nm] += 1
                    break
            else:
                left[form, A.mask(mn)].append((sw, f"{raw:012x}", mn, [c.judge(ins, mn)[0] for _, c in C]))
        whole &= end == len(blob)
        rows.append(f"{n}: walked to byte {end:,} of {len(blob):,}")
    rows = [f"Forms of Voyce's chip code {pathlib.Path(spec['folder']).name}"] + rows + [f"  first seen in {k}: {v}" for k, v in tiers.items()] + [f"  seen nowhere: {sum(map(len, left.values()))} in {len(left)} forms"]
    for (form, m), v in sorted(left.items(), key=lambda kv: -len(kv[1])):
        rows.append(f"    {form:10} {m}   x{len(v)}; e.g. sw {v[0][0]:#x} {v[0][1]} {v[0][2]} {v[0][3]}")
    (HERE / "checks" / f"{stamp}_forms.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))
    return 0 if not left and whole else 1


if __name__ == "__main__":
    raise SystemExit(main())
