"""Enumera todos los parches de una edicion de los programas reparables.

Para cada parche guarda el resultado de cada prueba de la suite (sin cortar en el
primer tiempo limite) y el veredicto del oraculo diferencial. Con eso se analiza,
sin volver a ejecutar nada, que pasa si la suite tiene menos pruebas.

Uso: python experiments/run_enumeration.py --quixbugs RUTA --out results/ [--jobs 2]
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from tdaa import Sandbox                                          # noqa: E402
from tdaa import quixbugs as q                                     # noqa: E402
from tdaa.agent import Executor                                    # noqa: E402
from tdaa.mutators import generate_candidates, statement_lines     # noqa: E402
from tdaa.oracle import differential_check                         # noqa: E402
from generators import GENERATORS, make_inputs                     # noqa: E402
from run_benchmark import faulty_lines                             # noqa: E402

N_INPUTS = 400


def run_bug(args):
    root, out, name = args
    t0 = time.time()
    buggy, ref = q.buggy_source(root, name), q.reference_source(root, name)
    task = q.make_task(root, name, os.path.join(out, "work_enum"))
    cache_path = os.path.join(out, "cache_full", name + ".json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    inputs = make_inputs(name, N_INPUTS, seed=1)
    extra = os.path.join(root, "python_programs")
    with Sandbox(timeout=2.0, wall=180.0, max_timeouts=0) as sb:
        ex = Executor(sb, task, cache)
        base = ex.run(buggy, trace=True)
        ids = [t.id for t in base.tests]
        cands = []
        for c in generate_candidates(buggy):
            res = ex.run(c.source, trace=False)
            by = {t.id: t.outcome for t in res.tests}
            # 1 = la prueba no falla (aprobada u omitida por la propia suite), 0 = falla, ? = sin resultado
            vec = "".join("1" if by.get(i) in ("passed", "skipped") else ("0" if i in by else "?") for i in ids)
            o = differential_check(c.source, ref, name, inputs, extra_path=extra)
            cands.append({"index": c.index, "line": c.line, "op": c.op, "desc": c.desc, "vec": vec,
                          "plausible": res.all_passed, "equivalent": o.equivalent, "diverged": o.diverged,
                          "compared": o.compared, "oracle_error": o.error, "kinds": o.kinds,
                          "counterexample": o.counterexample})
    fl, ins = faulty_lines(buggy, ref)
    rec = {"bug": name, "tests": ids, "base": base.to_json(), "faulty_lines": fl, "insert_points": ins,
           "n_inputs": N_INPUTS, "candidates": cands, "lines": statement_lines(buggy),
           "seconds": round(time.time() - t0, 1)}
    json.dump(cache, open(cache_path, "w"))
    json.dump(rec, open(os.path.join(out, "enum", name + ".json"), "w"))
    n_pl = sum(c["plausible"] for c in cands)
    n_ok = sum(c["plausible"] and c["equivalent"] for c in cands)
    print("%-22s cand=%-4d plausibles=%-3d correctos=%-3d equivalentes(todos)=%-3d %.0fs" % (
        name, len(cands), n_pl, n_ok, sum(c["equivalent"] for c in cands), time.time() - t0), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quixbugs", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    for d in ("enum", "cache_full", "work_enum"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    bugs = a.only or sorted(GENERATORS)
    with mp.Pool(a.jobs) as pool:
        list(pool.imap_unordered(run_bug, [(a.quixbugs, out, b) for b in bugs]))
    print("listo")
