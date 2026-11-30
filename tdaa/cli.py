"""Linea de comandos: `python -m tdaa fix ARCHIVO --tests RUTA [--project DIR]`."""
from __future__ import annotations

import argparse
import difflib
import os
import shutil
import sys
import tempfile

from .agent import Agent, AgentConfig, Executor, RepairTask
from .mutators import normalize_source
from .proposers import MutationProposer
from .sandbox import Sandbox


def _print_event(ev):
    if ev["step"] == "observe":
        print("[observar]  profundidad=%d  pasan=%d  fallan=%d" % (ev["depth"], ev["passed"], ev["failing"]))
    elif ev["step"] == "validate":
        mark = "ACEPTADO" if ev["accepted"] else "revertido"
        print("[validar %3d] L%-3d %-8s %-28s pasan=%-3d %s" % (ev["n"], ev["line"], ev["op"], ev["desc"][:28], ev["passed"], mark))
    elif ev["step"] == "reject":
        print("[oraculo]   L%-3d %-8s rechazado: %s" % (ev["line"], ev["op"], (ev["counterexample"] or "")[:70]))
    elif ev["step"] == "descend":
        print("[iterar]    conserva mejora parcial en L%d (%s) y vuelve a observar" % (ev["line"], ev["desc"]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tdaa", description="Agente de reparacion guiado por pruebas")
    sub = ap.add_subparsers(dest="cmd", required=True)
    fx = sub.add_parser("fix", help="repara un archivo hasta que su suite de pytest pase")
    fx.add_argument("target", help="archivo a reparar (relativo al proyecto)")
    fx.add_argument("--tests", nargs="+", required=True, help="rutas de pruebas (relativas al proyecto)")
    fx.add_argument("--project", default=".", help="raiz del proyecto (se copia a un directorio temporal)")
    fx.add_argument("--budget", type=int, default=300)
    fx.add_argument("--depth", type=int, default=2)
    fx.add_argument("--localization", choices=["none", "traceback", "coverage"], default="coverage")
    fx.add_argument("--write", action="store_true", help="escribe el parche aceptado en el proyecto original")
    fx.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    work = tempfile.mkdtemp(prefix="tdaa_")
    wd = os.path.join(work, "proj")
    shutil.copytree(a.project, wd, ignore=shutil.ignore_patterns("__pycache__", ".git", ".pytest_cache"))
    original = open(os.path.join(wd, a.target)).read()
    source = normalize_source(original)
    task = RepairTask(name=a.target, workdir=wd, target=a.target, tests=a.tests)
    with Sandbox() as sb:
        agent = Agent(Executor(sb, task), MutationProposer(localization=a.localization),
                      AgentConfig(budget=a.budget, depth=a.depth), log=None if a.quiet else _print_event)
        rep = agent.repair(source)
    print()
    if rep.fixed:
        print("RESULTADO: reparado con %d validaciones en %.1f s  ->  %s" % (rep.validations, rep.seconds, rep.patch_desc))
        sys.stdout.writelines(difflib.unified_diff(source.splitlines(True), rep.patch.splitlines(True),
                                                   "a/" + a.target, "b/" + a.target))
        if a.write:
            with open(os.path.join(a.project, a.target), "w") as f:
                f.write(rep.patch)
    else:
        print("RESULTADO: sin parche tras %d validaciones (%d pruebas fallaban al inicio)" % (rep.validations, rep.initial_failing))
    shutil.rmtree(work, ignore_errors=True)
    return 0 if rep.fixed else 1


if __name__ == "__main__":
    sys.exit(main())
