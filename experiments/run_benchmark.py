"""Corre todas las configuraciones del agente sobre los 40 programas de QuixBugs.

Uso: python experiments/run_benchmark.py --quixbugs RUTA --out results/ [--jobs 2]
Escribe un JSON por programa en results/bugs/ y la memoria de ejecuciones en results/cache/.
"""
import argparse
import difflib
import json
import multiprocessing as mp
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tdaa import Agent, AgentConfig, Sandbox                      # noqa: E402
from tdaa import quixbugs as q                                     # noqa: E402
from tdaa.agent import Executor, save_events                       # noqa: E402
from tdaa.localize import rank_lines                               # noqa: E402
from tdaa.mutators import generate_candidates, same_program, statement_lines  # noqa: E402
from tdaa.proposers import MutationProposer                        # noqa: E402

N_SEEDS = 20
CONFIGS = {
    "C1_traza_error": dict(localization="traceback", operator_guidance=False),
    "C2_cobertura": dict(localization="coverage", operator_guidance=False),
    "C3_completo": dict(localization="coverage", operator_guidance=True),
}


def faulty_lines(buggy, ref):
    """Lineas del programa defectuoso que la correccion de referencia modifica o borra."""
    a, b = buggy.splitlines(), ref.splitlines()
    out, inserts = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if tag in ("replace", "delete"):
            out += list(range(i1 + 1, i2 + 1))
        elif tag == "insert":
            inserts.append(i1 + 1)
    return out, inserts


def run_bug(args):
    root, out, name = args
    cache_path = os.path.join(out, "cache", name + ".json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    buggy, ref = q.buggy_source(root, name), q.reference_source(root, name)
    task = q.make_task(root, name, os.path.join(out, "work"))
    rec = {"bug": name, "loc": len(buggy.splitlines()), "n_lines": len(statement_lines(buggy)),
           "n_candidates": len(generate_candidates(buggy)), "configs": {}}
    t0 = time.time()
    with Sandbox() as sb:
        ex = Executor(sb, task, cache)

        def one(label, proposer, cfg):
            rep = Agent(ex, proposer, cfg).repair(buggy)
            d = {"fixed": rep.fixed, "validations": rep.validations, "patch_desc": rep.patch_desc,
                 "depth": rep.depth, "identical_to_reference": bool(rep.fixed and same_program(rep.patch, ref)),
                 "patch": rep.patch if rep.fixed else None}
            rec.setdefault("n_tests", rep.n_tests)
            rec.setdefault("initial_failing", rep.initial_failing)
            rec.setdefault("failure_types", rep.failure_types)
            if label == "C3_completo":
                save_events(rep, os.path.join(out, "trajectories", name + ".jsonl"))
            return d

        for label, kw in CONFIGS.items():
            rec["configs"][label] = one(label, MutationProposer(**kw), AgentConfig())
        misses_single = ex.misses
        rec["seconds_single_edit_space"] = round(time.time() - t0, 2)
        rec["configs"]["C0_ciego"] = [one("C0", MutationProposer(localization="none", operator_guidance=False, seed=s),
                                          AgentConfig()) for s in range(N_SEEDS)]
        for d in rec["configs"]["C0_ciego"]:
            d.pop("patch")
        t1 = time.time()
        rec["configs"]["C4_iterativo"] = one("C4", MutationProposer(), AgentConfig(depth=2, beam=2, budget_per_branch=100))
        rec["seconds_depth2"] = round(time.time() - t1, 2)
        rec["executions_single"] = misses_single
        rec["executions_total"] = ex.misses
        # calidad de la localizacion: posicion de la linea defectuosa en cada ordenamiento
        base = ex.run(buggy, trace=True)
        lines = statement_lines(buggy)
        fl, ins = faulty_lines(buggy, ref)
        rec["faulty_lines"], rec["insert_points"] = fl, ins
        rec["rank"] = {}
        if fl:
            for label, kw in (("traza_error", dict(use_coverage=False, use_hits=False)), ("cobertura", {})):
                order = rank_lines(base, lines, **kw)
                rec["rank"][label] = min((order.index(l) + 1 for l in fl if l in order), default=None)
            rec["rank"]["orden_fuente"] = min((lines.index(l) + 1 for l in fl if l in lines), default=None)
    json.dump(cache, open(cache_path, "w"))
    json.dump(rec, open(os.path.join(out, "bugs", name + ".json"), "w"), indent=1, ensure_ascii=False)
    c3 = rec["configs"]["C3_completo"]
    print("%-28s cand=%4d C3=%s n=%-4d C4=%s  %.0fs" % (name, rec["n_candidates"], c3["fixed"], c3["validations"],
                                                      rec["configs"]["C4_iterativo"]["fixed"], time.time() - t0), flush=True)
    return name


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quixbugs", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    for d in ("bugs", "cache", "work", "trajectories"):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)
    bugs = a.only or q.list_bugs(a.quixbugs)
    with mp.Pool(a.jobs) as pool:
        for _ in pool.imap_unordered(run_bug, [(a.quixbugs, os.path.abspath(a.out), b) for b in bugs]):
            pass
    print("listo")
