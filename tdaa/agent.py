"""Bucle del agente: observar, localizar, proponer, validar, revertir.

La unica condicion de aceptacion de un parche es que la suite completa pase
dentro del sandbox. Cada validacion consume una unidad del presupuesto.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .proposers import MutationProposer, Observation
from .sandbox import RunResult, Sandbox


@dataclass
class RepairTask:
    name: str
    workdir: str          # directorio de trabajo aislado (copia del proyecto)
    target: str           # archivo a reparar, relativo a workdir
    tests: List[str]      # rutas o node ids de pytest, relativos a workdir
    pytest_args: List[str] = field(default_factory=list)


@dataclass
class AgentConfig:
    budget: int = 100000          # validaciones de parches permitidas
    depth: int = 1                # 1 = parches de una edicion; 2 = encadena una segunda sobre mejoras parciales
    beam: int = 2                 # mejoras parciales que se exploran en profundidad
    budget_per_branch: int = 100  # validaciones por rama en profundidad > 1


@dataclass
class RepairReport:
    task: str
    fixed: bool = False
    patch: Optional[str] = None
    patch_desc: Optional[str] = None
    validations: int = 0          # parches validados hasta el arreglo (o hasta agotar)
    observations: int = 0         # ejecuciones con traza
    initial_failing: int = 0
    n_tests: int = 0
    depth: int = 0
    seconds: float = 0.0
    failure_types: Dict[str, int] = field(default_factory=dict)
    events: List[dict] = field(default_factory=list)
    oracle_calls: int = 0         # parches plausibles revisados por el oraculo
    rejected: List[dict] = field(default_factory=list)   # plausibles rechazados, con su contraejemplo


class Executor:
    """Envuelve el sandbox con una memoria de resultados por contenido del parche.

    Las ejecuciones son deterministas, asi que un parche identico no se vuelve a
    ejecutar. La memoria puede persistirse en disco entre configuraciones.
    """

    def __init__(self, sandbox: Sandbox, task: RepairTask, cache: Optional[dict] = None):
        self.sandbox, self.task = sandbox, task
        self.cache = cache if cache is not None else {}
        self.hits = self.misses = 0

    def run(self, source: str, trace: bool) -> RunResult:
        key = hashlib.sha1(source.encode()).hexdigest() + ("T" if trace else "F")
        if key in self.cache:
            self.hits += 1
            return RunResult.from_json(self.cache[key])
        self.misses += 1
        path = os.path.join(self.task.workdir, self.task.target)
        with open(path, "w") as f:
            f.write(source)
        res = self.sandbox.run(self.task.workdir, self.task.tests, target=self.task.target,
                               trace=trace, pytest_args=self.task.pytest_args)
        self.cache[key] = res.to_json()
        return res


class Agent:
    def __init__(self, executor: Executor, proposer=None, config: Optional[AgentConfig] = None,
                 log: Optional[Callable[[dict], None]] = None, oracle: Optional[Callable] = None):
        self.ex = executor
        self.oracle = oracle      # opcional: fuente -> resultado con .equivalent y .counterexample
        self.proposer = proposer or MutationProposer()
        self.cfg = config or AgentConfig()
        self.log = log

    def _emit(self, report: RepairReport, **ev):
        report.events.append(ev)
        if self.log:
            self.log(ev)

    def repair(self, source: str) -> RepairReport:
        t0 = time.time()
        task = self.ex.task
        report = RepairReport(task=task.name)
        tried = set()
        self._search(source, report, tried, depth=1, budget=self.cfg.budget)
        # deja el archivo en su mejor estado: parche aceptado o fuente original (reversion)
        with open(os.path.join(task.workdir, task.target), "w") as f:
            f.write(report.patch if report.fixed else source)
        report.seconds = round(time.time() - t0, 3)
        return report

    def _search(self, source: str, report: RepairReport, tried: set, depth: int, budget: int) -> bool:
        base = self.ex.run(source, trace=True)                      # OBSERVAR
        report.observations += 1
        if depth == 1:
            report.n_tests = len(base.tests)
            report.initial_failing = len(base.failing)
            for t in base.failing:
                report.failure_types[t.exc_type or "?"] = report.failure_types.get(t.exc_type or "?", 0) + 1
        self._emit(report, step="observe", depth=depth, passed=base.n_passed, failing=len(base.failing),
                   error=base.error)
        if base.all_passed:
            report.fixed, report.patch, report.depth = True, source, depth - 1
            return True
        if base.error and not base.tests:
            return False
        base_pass = set(base.passed)
        obs = Observation(source=source, result=base)
        improving = []
        used = 0
        for cand in self.proposer.propose(obs):                     # LOCALIZAR + PROPONER
            if used >= budget or report.validations >= self.cfg.budget:
                break
            if cand.key in tried:
                continue
            tried.add(cand.key)
            res = self.ex.run(cand.source, trace=False)             # VALIDAR
            used += 1
            report.validations += 1
            ok = res.all_passed
            self._emit(report, step="validate", depth=depth, n=report.validations, line=cand.line, op=cand.op,
                       desc=cand.desc, passed=res.n_passed, accepted=ok)
            obs.memory.append({"desc": "L%d %s %s" % (cand.line, cand.op, cand.desc), "n_passed": res.n_passed})
            if ok and self.oracle is not None:                      # VALIDACION DIFERENCIAL
                verdict = self.oracle(cand.source)
                report.oracle_calls += 1
                if not verdict.equivalent:
                    ok = False
                    report.rejected.append({"desc": "L%d %s: %s" % (cand.line, cand.op, cand.desc),
                                            "counterexample": verdict.counterexample})
                    self._emit(report, step="reject", depth=depth, line=cand.line, op=cand.op, desc=cand.desc,
                               counterexample=verdict.counterexample)
            if ok:
                report.fixed, report.patch, report.depth = True, cand.source, depth
                report.patch_desc = "L%d %s: %s" % (cand.line, cand.op, cand.desc)
                return True
            now = set(res.passed)                                   # REVERTIR (el archivo se reescribe en la siguiente validacion)
            if base_pass < now:                                     # mejora estricta: no rompe nada y arregla algo
                improving.append((len(now), -cand.index, cand))
        if depth < self.cfg.depth:
            improving.sort(key=lambda x: (-x[0], -x[1]))
            for _, _, cand in improving[: self.cfg.beam]:
                self._emit(report, step="descend", depth=depth, desc=cand.desc, line=cand.line)
                if self._search(cand.source, report, tried, depth + 1, self.cfg.budget_per_branch):
                    report.patch_desc = "L%d %s: %s ; %s" % (cand.line, cand.op, cand.desc, report.patch_desc)
                    return True
        return False


def save_events(report: RepairReport, path: str):
    with open(path, "w") as f:
        for ev in report.events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
