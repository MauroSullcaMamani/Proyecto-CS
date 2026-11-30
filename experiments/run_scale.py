"""Experimento de escala: el mismo defecto dentro de un modulo con k funciones correctas ajenas.

Mide cuanto ayuda la localizacion por ejecucion cuando crece el codigo que el
agente podria editar. Solo usa los programas que el espacio de una edicion repara.
Uso: python experiments/run_scale.py --quixbugs RUTA --out results/ [--jobs 2]
"""
import argparse
import ast
import json
import multiprocessing as mp
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tdaa import Agent, AgentConfig, Sandbox                      # noqa: E402
from tdaa import quixbugs as q                                     # noqa: E402
from tdaa.agent import Executor                                    # noqa: E402
from tdaa.mutators import generate_candidates, normalize_source    # noqa: E402
from tdaa.proposers import MutationProposer                        # noqa: E402

KS = [4, 19]
SEEDS = 3
BUDGET = 200


def top_names(src):
    return {n.name for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}


def build_module(root, name, k):
    """Funcion defectuosa + k programas correctos de QuixBugs (orden alfabetico, sin choques de nombres)."""
    src = q.buggy_source(root, name)
    used = top_names(src)
    added = 0
    for other in q.list_bugs(root):
        if added == k:
            break
        if other == name:
            continue
        ref = q.reference_source(root, other)
        if top_names(ref) & used:
            continue
        used |= top_names(ref)
        src += "\n" + ref
        added += 1
    return normalize_source(src)


def run_one(args):
    root, out, name, k = args
    t0 = time.time()
    src = build_module(root, name, k)
    task = q.make_task(root, name, os.path.join(out, "work_scale_%d" % k))
    rec = {"bug": name, "k": k, "loc": len(src.splitlines()), "n_candidates": len(generate_candidates(src)), "configs": {}}
    with Sandbox(timeout=1.0) as sb:
        ex = Executor(sb, task)
        for label, kw in (("C1", dict(localization="traceback", operator_guidance=False)),
                          ("C2", dict(localization="coverage", operator_guidance=False)),
                          ("C3", dict(localization="coverage", operator_guidance=True))):
            rep = Agent(ex, MutationProposer(**kw), AgentConfig(budget=BUDGET)).repair(src)
            rec["configs"][label] = {"fixed": rep.fixed, "validations": rep.validations, "patch_desc": rep.patch_desc}
            rec["initial_failing"] = rep.initial_failing
        rec["configs"]["C0"] = []
        for s in range(SEEDS):
            rep = Agent(ex, MutationProposer(localization="none", operator_guidance=False, seed=s),
                        AgentConfig(budget=BUDGET)).repair(src)
            rec["configs"]["C0"].append({"fixed": rep.fixed, "validations": rep.validations})
        rec["executions"] = ex.misses
    rec["seconds"] = round(time.time() - t0, 1)
    json.dump(rec, open(os.path.join(out, "scale", "%s_k%d.json" % (name, k)), "w"), indent=1)
    print("%-22s k=%-2d loc=%-4d cand=%-5d C3=%s/%d C0=%s  %.0fs" % (
        name, k, rec["loc"], rec["n_candidates"], rec["configs"]["C3"]["fixed"], rec["configs"]["C3"]["validations"],
        [(d["fixed"], d["validations"]) for d in rec["configs"]["C0"]], rec["seconds"]), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quixbugs", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(os.path.join(out, "scale"), exist_ok=True)
    summary = json.load(open(os.path.join(out, "summary.json")))
    fixable = [r["bug"] for r in summary["per_bug"] if r["C3"] is not None]
    jobs = [(a.quixbugs, out, b, k) for k in KS for b in fixable
            if not os.path.exists(os.path.join(out, "scale", "%s_k%d.json" % (b, k)))]   # reanuda
    with mp.Pool(a.jobs) as pool:
        list(pool.imap_unordered(run_one, jobs))
    print("listo")
