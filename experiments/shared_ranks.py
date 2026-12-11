"""Posicion de la linea defectuosa en el ranking Ochiai de los modulos con codigo compartido."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from run_scale_shared import build
from tdaa import Sandbox, quixbugs as q
from tdaa.agent import Executor
from tdaa.localize import rank_lines
from tdaa.mutators import statement_lines
from tdaa.sandbox import RunResult
import math
QUIX = sys.argv[1]; RES = "results"
out = {}
with Sandbox(timeout=2.0) as sb:
    for f in sorted(os.listdir(os.path.join(RES, "scale_shared"))):
        name = f[:-5]
        b = json.load(open(os.path.join(RES, "bugs", f)))
        if not b["faulty_lines"]:
            continue
        src, k = build(QUIX, name)
        buggy = q.buggy_source(QUIX, name)
        bl = buggy.splitlines(); sl = src.splitlines()
        d0 = next(i for i, l in enumerate(bl) if l.startswith("def %s(" % name))
        d1 = next(i for i, l in enumerate(sl) if l.startswith("def _%s_impl(" % name))
        faulty = [l - d0 + d1 for l in b["faulty_lines"]]
        ex = Executor(sb, q.make_task(QUIX, name, os.path.join(RES, "work_shared")))
        base = ex.run(src, trace=True)
        lines = statement_lines(src)
        order = rank_lines(base, lines)
        F = len(base.failing); P = len(base.passed)
        def och(ln):
            ef = sum(1 for t in base.failing if base.coverage.get(t.id, {}).get(ln))
            ep = sum(1 for t in base.passed if base.coverage.get(t, {}).get(ln))
            return round(ef / math.sqrt(F * (ef + ep)), 3) if ef else 0.0
        r = min(order.index(l) + 1 for l in faulty)
        fl = min(faulty, key=lambda l: order.index(l))
        out[name] = {"rank": r, "lines": len(lines), "faulty_score": och(fl), "top_score": och(order[0]),
                     "n_at_or_above": sum(1 for l in lines if och(l) >= och(fl))}
        print(name, out[name], flush=True)
json.dump(out, open(os.path.join(RES, "scale_shared_ranks.json"), "w"), indent=1)
