"""Comprueba que el veredicto de cada parche candidato es reproducible.

Vuelve a validar desde cero todos los candidatos de los programas indicados y
compara el veredicto (pasa / no pasa) con el guardado en la memoria del
experimento principal.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tdaa import Sandbox, generate  # noqa: E402
from tdaa.feedback import RunResult  # noqa: E402
from tdaa.sandbox import source_key  # noqa: E402

OUT = Path(__file__).resolve().parent / "results"
quix, names = sys.argv[1], sys.argv[2:]
report = {}
for name in names:
    target = f"python_programs/{name}.py"
    cache = json.loads((OUT / "cache" / f"{name}.json").read_text())
    same = diff = 0
    with Sandbox(quix, [target], [f"python_testcases/test_{name}.py"]) as sb:
        for c in generate(sb.originals[target]):
            old = RunResult.from_json(cache[source_key({target: c.source})]).all_passed
            new = sb.run({target: c.source}, fail_fast=True).all_passed
            same += old == new
            diff += old != new
    report[name] = {"iguales": same, "distintos": diff}
    print(name, report[name], flush=True)
(OUT / "replication.json").write_text(json.dumps(report, indent=1))
