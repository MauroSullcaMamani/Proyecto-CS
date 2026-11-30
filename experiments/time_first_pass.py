"""Mide desde cero (sin memoria de ejecuciones) la primera pasada C1-C3 sobre los 40 programas.

Escribe results/timing_first_pass.json con ejecuciones y segundos por programa.
Uso: python experiments/time_first_pass.py --quixbugs RUTA [--jobs 2]
"""
import argparse, json, multiprocessing as mp, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from tdaa import Agent, AgentConfig, Sandbox
from tdaa import quixbugs as q
from tdaa.agent import Executor
from tdaa.proposers import MutationProposer

CONFIGS = [dict(localization="traceback", operator_guidance=False),
           dict(localization="coverage", operator_guidance=False),
           dict(localization="coverage", operator_guidance=True)]

def run(args):
    root, out, name = args
    t0 = time.time()
    task = q.make_task(root, name, os.path.join(out, "work_timing"))
    buggy = q.buggy_source(root, name)
    with Sandbox() as sb:
        ex = Executor(sb, task, {})
        for kw in CONFIGS:
            Agent(ex, MutationProposer(**kw), AgentConfig()).repair(buggy)
    return {"bug": name, "executions": ex.misses, "seconds": round(time.time() - t0, 2)}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--quixbugs", required=True)
    ap.add_argument("--out", default="results"); ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args(); out = os.path.abspath(a.out)
    t0 = time.time()
    with mp.Pool(a.jobs) as p:
        rows = list(p.imap_unordered(run, [(a.quixbugs, out, b) for b in q.list_bugs(a.quixbugs)]))
    res = {"wall_seconds": round(time.time() - t0, 1), "jobs": a.jobs,
           "executions": sum(r["executions"] for r in rows), "cpu_seconds_sum": round(sum(r["seconds"] for r in rows), 1),
           "per_bug": sorted(rows, key=lambda r: r["bug"])}
    json.dump(res, open(os.path.join(out, "timing_first_pass.json"), "w"), indent=1)
    print(res["executions"], res["cpu_seconds_sum"], res["wall_seconds"])
