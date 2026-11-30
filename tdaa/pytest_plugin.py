"""Plugin de pytest que convierte una ejecución de pruebas en evidencia estructurada.

Por cada prueba registra:
  * el veredicto (passed / failed / timeout / error),
  * el tipo y el mensaje de la excepción,
  * los marcos de la pila que caen dentro de los archivos objetivo,
  * (opcional) las líneas de los archivos objetivo que la prueba ejecutó.

El plugin no depende del resto del paquete: se instancia dentro del proceso
aislado y su única salida es un diccionario serializable a JSON.
"""
from __future__ import annotations

import os
import signal
import sys
import time

import pytest


class TestTimeout(Exception):
    """Se lanza dentro de la prueba cuando agota su tiempo.

    Al ser una excepción ordinaria conserva la pila, de modo que el informe
    indica en qué línea del programa estaba el flujo de control (por ejemplo,
    dentro de un bucle infinito).
    """

    __test__ = False  # evita que pytest la tome por una clase de pruebas


class EvidencePlugin:
    def __init__(self, targets, trace=False, test_timeout=2.0):
        self.targets = {os.path.realpath(t) for t in targets}
        self.trace = trace
        self.test_timeout = float(test_timeout)
        self.tests = []
        self.collect_errors = []
        self._lines = None
        self._order = 0

    # ------------------------------------------------------------------ traza
    def _tracer(self, frame, event, arg):
        if frame.f_code.co_filename in self._target_names:
            return self._local_tracer
        return None

    def _local_tracer(self, frame, event, arg):
        if event == "line":
            self._lines.add((frame.f_code.co_filename, frame.f_lineno))
        return self._local_tracer

    # ------------------------------------------------------------------ hooks
    def pytest_sessionstart(self, session):
        self._target_names = set(self.targets)

    def pytest_collectreport(self, report):
        if report.failed:
            self.collect_errors.append(
                {"nodeid": report.nodeid, "message": str(report.longrepr)[-1500:]}
            )

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        def on_alarm(signum, frame):
            raise TestTimeout(f"la prueba superó {self.test_timeout:.1f} s")

        old = signal.signal(signal.SIGALRM, on_alarm)
        limit = self.test_timeout * (2 if self.trace else 1)
        signal.setitimer(signal.ITIMER_REAL, limit)
        if self.trace:
            self._lines = set()
            sys.settrace(self._tracer)
        try:
            yield
        finally:
            sys.settrace(None)
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        report = outcome.get_result()
        if report.when == "call" or (report.when == "setup" and not report.passed):
            self.tests.append(self._record(item, call, report))

    # -------------------------------------------------------------- registros
    def _record(self, item, call, report):
        rec = {
            "id": item.nodeid,
            "order": self._order,
            "outcome": report.outcome,
            "duration": round(getattr(report, "duration", 0.0), 4),
            "exc_type": None,
            "message": None,
            "frames": [],
            "covered": [],
        }
        self._order += 1
        if self.trace and self._lines is not None:
            rec["covered"] = sorted(
                [os.path.relpath(f, self.root), ln] for f, ln in self._lines
            )
            self._lines = None
        if report.skipped:
            return rec
        exc = call.excinfo
        if exc is not None and not report.passed:
            rec["exc_type"] = exc.type.__name__
            rec["message"] = str(exc.value)[:600]
            if exc.type is TestTimeout:
                rec["outcome"] = "timeout"
            frames = []
            for entry in exc.traceback:
                path = os.path.realpath(str(entry.path))
                if path in self.targets:
                    frames.append(
                        [os.path.relpath(path, self.root), entry.lineno + 1, entry.name]
                    )
            # Una recursión infinita produce cientos de marcos idénticos.
            rec["frames"] = frames[-12:]
        return rec

    def result(self, started):
        return {
            "tests": self.tests,
            "collect_errors": self.collect_errors,
            "wall": round(time.time() - started, 3),
        }
