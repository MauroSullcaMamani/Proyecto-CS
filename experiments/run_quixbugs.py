"""Experimento sobre QuixBugs (40 programas Python con un defecto de una línea).

Fase 1 (exhaustiva): valida todos los parches candidatos de cada programa y
guarda el resultado en disco. El veredicto de un parche es determinista, así
que se calcula una sola vez.
Fase 2 (repeticiones): ejecuta el agente con cada nivel de retroalimentación
y cada semilla. Las validaciones se sirven desde la memoria de la fase 1; el
coste que se reporta es el número de validaciones que el agente solicitó.

Uso: python experiments/run_quixbugs.py RUTA_QUIXBUGS [--seeds 30] [--jobs 2]
"""
import argparse
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tdaa import FeedbackLevel, MutationProposer, RepairAgent, Sandbox, generate  # noqa: E402
from tdaa.feedback import RunResult  # noqa: E402
from tdaa.mutators import normalized  # noqa: E402
from tdaa.sandbox import source_key  # noqa: E402

OUT = Path(__file__).resolve().parent / "results"


def programs(quix):
    names = sorted(p.stem for p in (Path(quix) / "python_programs").glob("*.py"))
    return [n for n in names if n != "node" and not n.endswith("_test")]


def run_bug(args):
    quix, name, seeds = args
    target = f"python_programs/{name}.py"
    cache_path = OUT / "cache" / f"{name}.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    t0 = time.time()
    with Sandbox(quix, [target], [f"python_testcases/test_{name}.py"]) as sb:
        source = sb.originals[target]
        cands = generate(source)
        factory = lambda s, r: MutationProposer(generate(s), r)  # noqa: E731
        # Fase 1
        for i, c in enumerate(cands):
            key = source_key({target: c.source})
            if key not in cache:
                cache[key] = sb.run({target: c.source}, fail_fast=True).to_json()
                if i % 50 == 0:
                    cache_path.write_text(json.dumps(cache))
        plausible = [c for c in cands
                     if RunResult.from_json(cache[source_key({target: c.source})]).all_passed]
        # Fase 2
        runs = []
        for level in FeedbackLevel:
            for seed in range(seeds):
                res = RepairAgent(sb, target, factory, level=level, budget=10**6,
                                  seed=seed, cache=cache).run()
                runs.append({"level": int(level), "seed": seed, "fixed": res.fixed,
                             "validations": res.validations,
                             "cid": res.patch.cid if res.patch else None})
        cache_path.write_text(json.dumps(cache))
        base = RunResult.from_json(cache["baseline:trace"])
        correct = normalized((Path(quix) / "correct_python_programs" / f"{name}.py").read_text())
        info = {
            "name": name,
            "loc": len([l for l in source.split('"""')[0].splitlines() if l.strip()]),
            "candidates": len(cands),
            "operators": sorted({c.operator for c in cands}),
            "baseline": {"failing": len(base.failing), "passing": len(base.passing),
                         "timeouts": sum(t.outcome == "timeout" for t in base.tests),
                         "exc": sorted({t.exc_type for t in base.failing if t.exc_type})},
            "plausible": [{"cid": c.cid, "line": c.lineno, "operator": c.operator,
                           "edit": c.description, "identical": c.source == correct,
                           "source": c.source} for c in plausible],
            "runs": runs,
            "sandbox_runs": sb.runs,
            "seconds": round(time.time() - t0, 1),
        }
    (OUT / "bugs" / f"{name}.json").write_text(json.dumps(info, indent=1))
    return name, len(cands), len(plausible), info["seconds"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("quixbugs")
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    (OUT / "cache").mkdir(parents=True, exist_ok=True)
    (OUT / "bugs").mkdir(parents=True, exist_ok=True)
    names = a.only or programs(a.quixbugs)
    todo = [(a.quixbugs, n, a.seeds) for n in names if not (OUT / "bugs" / f"{n}.json").exists()]
    print(f"{len(todo)} programas pendientes", flush=True)
    with Pool(a.jobs) as pool:
        for name, nc, npl, secs in pool.imap_unordered(run_bug, todo):
            print(f"{name:32s} candidatos={nc:4d} plausibles={npl:2d} {secs:7.1f}s", flush=True)
