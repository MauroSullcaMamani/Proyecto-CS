"""Recall del oraculo diferencial con entradas independientes de las que definen la verdad.

La verdad (parche equivalente o no) viene de results/enum (semilla 1, 400 entradas).
Aqui el oraculo usa otra semilla (2) y se registra en que entrada encuentra la primera
diferencia, para medir el recall con 10, 50, 100 y 400 entradas y el costo en segundos.
Uso: python experiments/oracle_recall.py --quixbugs RUTA
"""
import argparse, glob, json, os, statistics as st, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from tdaa import quixbugs as q
from tdaa.mutators import generate_candidates
from tdaa.oracle import differential_check
from generators import make_inputs

KS = [1, 10, 50, 100, 400]
ap = argparse.ArgumentParser(); ap.add_argument("--quixbugs", required=True); ap.add_argument("--out", default="results")
a = ap.parse_args()
extra = os.path.join(a.quixbugs, "python_programs")
rows = []
for f in sorted(glob.glob(os.path.join(a.out, "enum", "*.json"))):
    e = json.load(open(f)); name = e["bug"]
    base = e["base"]["tests"]
    failing = [i for i, t in enumerate(base) if t["outcome"] not in ("passed", "skipped")]
    cands = generate_candidates(q.buggy_source(a.quixbugs, name))
    ref = q.reference_source(a.quixbugs, name)
    inputs = make_inputs(name, 400, seed=2)
    for c, rec in zip(cands, e["candidates"]):
        assert c.index == rec["index"]
        full = rec["plausible"]
        one = any(rec["vec"][i] == "1" for i in failing)      # plausible si el agente ve una sola prueba fallida
        if not (full or one):
            continue
        t0 = time.time()
        o = differential_check(c.source, ref, name, inputs, extra_path=extra)
        rows.append({"bug": name, "index": c.index, "truth_equivalent": rec["equivalent"], "plausible_full": full,
                     "plausible_one": one, "flagged": not o.equivalent, "first_index": o.first_index,
                     "error": o.error, "seconds": round(time.time() - t0, 3)})
    print(name, sum(1 for r in rows if r["bug"] == name), flush=True)

wrong = [r for r in rows if not r["truth_equivalent"]]
right = [r for r in rows if r["truth_equivalent"]]
def recall(rs, k):
    return sum(1 for r in rs if r["first_index"] is not None and r["first_index"] < k) / len(rs) if rs else None
summary = {"n_candidates_checked": len(rows), "n_incorrect": len(wrong), "n_correct": len(right),
           "n_incorrect_plausible_full": sum(r["plausible_full"] for r in wrong),
           "recall_by_inputs": {k: round(recall(wrong, k), 3) for k in KS},
           "false_positives_on_equivalent": sum(r["flagged"] for r in right),
           "seconds_per_invocation_median": round(st.median(r["seconds"] for r in rows), 3),
           "seconds_per_invocation_p90": round(sorted(r["seconds"] for r in rows)[int(0.9 * len(rows))], 3),
           "seconds_equivalent_median": round(st.median(r["seconds"] for r in right), 3) if right else None,
           "missed": [r for r in wrong if not r["flagged"]], "rows": rows}
json.dump(summary, open(os.path.join(a.out, "oracle_recall.json"), "w"), indent=1)
print(json.dumps({k: v for k, v in summary.items() if k not in ("rows",)}, indent=1))
