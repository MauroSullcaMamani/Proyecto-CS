"""Entorno aislado de ejecucion de pruebas.

`Sandbox.run` ejecuta pytest sobre un directorio de trabajo en un proceso hijo
(creado por el zygote) con limite de memoria, de CPU y de tiempo de pared, y
devuelve el resultado de cada prueba junto con la traza de lineas ejecutadas.
El aislamiento es a nivel de proceso; no es un contenedor.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class TestOutcome:
    __test__ = False  # evita que pytest la recolecte
    id: str
    outcome: str                      # passed | failed | timeout | error | skipped | notrun
    exc_type: Optional[str] = None
    exc_msg: Optional[str] = None
    exc_line: Optional[int] = None    # linea del archivo objetivo donde se origino la falla
    duration: float = 0.0

    @property
    def ok(self) -> bool:
        return self.outcome in ("passed", "skipped")


@dataclass
class RunResult:
    tests: List[TestOutcome] = field(default_factory=list)
    coverage: Dict[str, Dict[int, int]] = field(default_factory=dict)  # prueba -> {linea: veces}
    error: Optional[str] = None

    @property
    def passed(self) -> List[str]:
        return [t.id for t in self.tests if t.outcome == "passed"]

    @property
    def failing(self) -> List[TestOutcome]:
        return [t for t in self.tests if not t.ok]

    @property
    def all_passed(self) -> bool:
        return self.error is None and bool(self.tests) and not self.failing

    @property
    def n_passed(self) -> int:
        return len(self.passed)

    def to_json(self) -> dict:
        return {"tests": [t.__dict__ for t in self.tests],
                "coverage": {k: {str(a): b for a, b in v.items()} for k, v in self.coverage.items()},
                "error": self.error}

    @classmethod
    def from_json(cls, d: dict) -> "RunResult":
        fields = TestOutcome.__dataclass_fields__
        tests = [TestOutcome(**{k: v for k, v in t.items() if k in fields}) for t in d.get("tests", [])]
        cov = {k: {int(a): b for a, b in v.items()} for k, v in d.get("coverage", {}).items()}
        return cls(tests, cov, d.get("error"))


class Sandbox:
    """Ejecutor de pruebas con aislamiento por proceso."""

    def __init__(self, timeout: float = 2.0, wall: float = 20.0, mem_mb: int = 1024,
                 max_timeouts: int = 1):
        self.timeout, self.wall, self.mem_mb, self.max_timeouts = timeout, wall, mem_mb, max_timeouts
        self._proc: Optional[subprocess.Popen] = None
        self.n_runs = 0

    def _ensure(self):
        if self._proc is None or self._proc.poll() is not None:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
            self._proc = subprocess.Popen([sys.executable, "-m", "tdaa._zygote"], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          text=True, env=env, cwd=root)

    def run(self, cwd: str, tests: List[str], target: Optional[str] = None, trace: bool = False,
            pytest_args: Optional[List[str]] = None) -> RunResult:
        self._ensure()
        req = {"cwd": os.path.abspath(cwd), "tests": tests, "trace": trace,
               "target": os.path.abspath(os.path.join(cwd, target)) if target else None,
               "timeout": self.timeout, "wall": self.wall * (3 if trace else 1),
               "mem_mb": self.mem_mb, "max_timeouts": 0 if trace else self.max_timeouts,
               "pytest_args": pytest_args or []}
        self._proc.stdin.write(json.dumps(req) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        self.n_runs += 1
        if not line:
            self.close()
            return RunResult(error="zygote caido")
        return RunResult.from_json(json.loads(line))

    def close(self):
        if self._proc is not None:
            try:
                self._proc.stdin.close()
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
