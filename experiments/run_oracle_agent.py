"""Corre el agente C3 real con y sin oraculo diferencial sobre los programas reparables.

Reutiliza la memoria de ejecuciones del benchmark (results/cache), asi que solo
ejecuta lo que falte. Escribe results/oracle_agent.json.
Uso: python experiments/run_oracle_agent.py --quixbugs RUTA
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from tdaa import Agent, Sandbox                                    # noqa: E402
from tdaa import quixbugs as q                                     # noqa: E402
from tdaa.agent import Executor                                    # noqa: E402
from tdaa.mutators import same_program                             # noqa: E402
from tdaa.oracle import make_oracle                                # noqa: E402
from generators import GENERATORS, make_inputs                     # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--quixbugs", required=True)
ap.add_argument("--out", default="results")
a = ap.parse_args()
out = os.path.abspath(a.out)
rows = []
with Sandbox() as sb:
    for name in sorted(GENERATORS):
        cp = os.path.join(out, "cache", name + ".json")
        cache = json.load(open(cp)) if os.path.exists(cp) else {}
        buggy, ref = q.buggy_source(a.quixbugs, name), q.reference_source(a.quixbugs, name)
        task = q.make_task(a.quixbugs, name, os.path.join(out, "work_oracle"))
        oracle = make_oracle(ref, name, make_inputs(name, 400, seed=2),       # semilla distinta a la del analisis
                             extra_path=os.path.join(a.quixbugs, "python_programs"))
        t0 = time.time()
        plain = Agent(Executor(sb, task, cache)).repair(buggy)
        guarded = Agent(Executor(sb, task, cache), oracle=oracle).repair(buggy)
        r = {"bug": name, "plain_fixed": plain.fixed, "plain_validations": plain.validations,
             "plain_identical": bool(plain.fixed and same_program(plain.patch, ref)),
             "oracle_fixed": guarded.fixed, "oracle_validations": guarded.validations,
             "oracle_calls": guarded.oracle_calls, "rejected": guarded.rejected,
             "oracle_patch": guarded.patch_desc, "seconds": round(time.time() - t0, 2)}
        rows.append(r)
        print("%-22s sin oraculo: %s/%d  con oraculo: %s/%d llamadas=%d rechazos=%d" % (
            name, plain.fixed, plain.validations, guarded.fixed, guarded.validations,
            guarded.oracle_calls, len(guarded.rejected)), flush=True)
json.dump(rows, open(os.path.join(out, "oracle_agent.json"), "w"), indent=1, ensure_ascii=False)
