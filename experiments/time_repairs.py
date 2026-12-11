"""Tiempo de pared por reparacion, sin cache, para C3 y C0 (3 semillas) en los programas reparables.

Uso: python experiments/time_repairs.py --quixbugs RUTA [--out results]
Cada configuracion arranca con una memoria de ejecuciones vacia, de modo que cada validacion
ejecuta la suite de verdad. La observacion inicial con traza se mide aparte.
"""
import argparse, json, os, statistics as st, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tdaa import Agent, AgentConfig, Sandbox
from tdaa import quixbugs as q
from tdaa.agent import Executor
from tdaa.proposers import MutationProposer

ap = argparse.ArgumentParser(); ap.add_argument("--quixbugs", required=True); ap.add_argument("--out", default="results")
a = ap.parse_args()
names = sorted(f[:-5] for f in os.listdir(os.path.join(a.out, "bugs"))
               if json.load(open(os.path.join(a.out, "bugs", f)))["configs"]["C3_completo"]["fixed"])
rows = []
with Sandbox() as sb:
    for name in names:
        buggy = q.buggy_source(a.quixbugs, name)
        task = q.make_task(a.quixbugs, name, os.path.join(a.out, "work_time"))
        row = {"bug": name}
        ex = Executor(sb, task, {})
        t0 = time.time(); ex.run(buggy, trace=True); row["observe_s"] = round(time.time() - t0, 2)
        for label, prop in [("C3", MutationProposer())] + [("C0_%d" % s, MutationProposer(localization="none", operator_guidance=False, seed=s)) for s in range(3)]:
            ex = Executor(sb, task, {})
            t0 = time.time()
            rep = Agent(ex, prop, AgentConfig()).repair(buggy)
            row[label] = {"fixed": rep.fixed, "validations": rep.validations, "seconds": round(time.time() - t0, 2)}
        rows.append(row)
        print(name, row, flush=True)
c3 = [r["C3"]["seconds"] for r in rows]
c0 = [st.mean(r["C0_%d" % s]["seconds"] for s in range(3)) for r in rows]
per_val = sum(r["C3"]["seconds"] + sum(r["C0_%d" % s]["seconds"] for s in range(3)) for r in rows) / \
          sum(r["C3"]["validations"] + sum(r["C0_%d" % s]["validations"] for s in range(3)) for r in rows)
out = {"rows": rows, "C3_median_s": round(st.median(c3), 1), "C3_mean_s": round(st.mean(c3), 1), "C3_max_s": round(max(c3), 1),
       "C0_median_s": round(st.median(c0), 1), "C0_mean_s": round(st.mean(c0), 1), "C0_max_s": round(max(c0), 1),
       "seconds_per_validation": round(per_val, 3), "observe_median_s": round(st.median(r["observe_s"] for r in rows), 2)}
json.dump(out, open(os.path.join(a.out, "timing_repairs.json"), "w"), indent=1)
print({k: v for k, v in out.items() if k != "rows"})
