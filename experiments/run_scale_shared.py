"""Escala con codigo compartido: las funciones anadidas SI se ejecutan en todas las pruebas.

Variante mas realista de run_scale.py. El modulo contiene, antes de la funcion
defectuosa, las versiones correctas de los otros programas reparables y una
funcion _shared() que llama a cada una con una entrada fija. La funcion bajo
prueba se envuelve para llamar a _shared() en cada llamada externa (la recursion va directo a la implementacion), asi
que pruebas fallidas y aprobadas ejecutan ese codigo y la cobertura ya no lo
descarta gratis. Uso: python experiments/run_scale_shared.py --quixbugs RUTA [--jobs 2]
"""
import argparse, ast, json, multiprocessing as mp, os, random, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from tdaa import Agent, AgentConfig, Sandbox
from tdaa import quixbugs as q
from tdaa.agent import Executor
from tdaa.mutators import generate_candidates, normalize_source
from tdaa.proposers import MutationProposer
from generators import GENERATORS

SEEDS, BUDGET = 3, 200
HELPERS = [n for n in sorted(GENERATORS) if n != "depth_first_search"]   # sus entradas se escriben como literales


def top_names(src):
    return {n.name for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}


def build(root, name):
    buggy = q.buggy_source(root, name)
    used, parts, calls = top_names(buggy), [], []
    for h in HELPERS:
        if h == name:
            continue
        ref = q.reference_source(root, h)
        if top_names(ref) & used:
            continue
        used |= top_names(ref)
        parts.append(ref)
        args = GENERATORS[h](random.Random(0))
        calls.append("    %s(*%r)" % (h, args))
    shared = "def _shared():\n" + "\n".join(calls) + "\n"
    import re
    impl = re.sub(r"\b%s\(" % name, "_%s_impl(" % name, buggy)      # la recursion llama a la implementacion
    wrapper = "def %s(*args, **kwargs):\n    _shared()\n    return _%s_impl(*args, **kwargs)\n" % (name, name)
    return normalize_source("\n".join(parts) + "\n" + shared + "\n" + wrapper + "\n" + impl), len(parts)


def run_one(args):
    root, out, name = args
    t0 = time.time()
    src, k = build(root, name)
    task = q.make_task(root, name, os.path.join(out, "work_shared"))
    rec = {"bug": name, "helpers": k, "loc": len(src.splitlines()), "n_candidates": len(generate_candidates(src)), "configs": {}}
    with Sandbox(timeout=2.0) as sb:
        ex = Executor(sb, task)
        base = ex.run(src, trace=True)
        rec["base_failing"], rec["base_tests"] = len(base.failing), len(base.tests)
        rep = Agent(ex, MutationProposer(localization="coverage", operator_guidance=True), AgentConfig(budget=BUDGET)).repair(src)
        rec["configs"]["C3"] = {"fixed": rep.fixed, "validations": rep.validations, "patch_desc": rep.patch_desc}
        rec["configs"]["C0"] = []
        for s in range(SEEDS):
            r = Agent(ex, MutationProposer(localization="none", operator_guidance=False, seed=s), AgentConfig(budget=BUDGET)).repair(src)
            rec["configs"]["C0"].append({"fixed": r.fixed, "validations": r.validations})
        rec["executions"] = ex.misses
    rec["seconds"] = round(time.time() - t0, 1)
    json.dump(rec, open(os.path.join(out, "scale_shared", name + ".json"), "w"), indent=1)
    print("%-22s helpers=%d loc=%d cand=%d fallan=%d/%d C3=%s/%d C0=%s %.0fs" % (name, k, rec["loc"], rec["n_candidates"],
          rec["base_failing"], rec["base_tests"], rep.fixed, rep.validations,
          [(d["fixed"], d["validations"]) for d in rec["configs"]["C0"]], rec["seconds"]), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--quixbugs", required=True)
    ap.add_argument("--out", default="results"); ap.add_argument("--jobs", type=int, default=2); ap.add_argument("--only", nargs="*")
    a = ap.parse_args(); out = os.path.abspath(a.out)
    os.makedirs(os.path.join(out, "scale_shared"), exist_ok=True)
    s = json.load(open(os.path.join(out, "summary.json")))
    bugs = a.only or [r["bug"] for r in s["per_bug"] if r["C3"] is not None]
    with mp.Pool(a.jobs) as p:
        list(p.imap_unordered(run_one, [(a.quixbugs, out, b) for b in bugs]))
    print("listo")
