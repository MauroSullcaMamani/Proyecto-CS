"""Proceso 'zygote': importa pytest una sola vez y hace fork por cada ejecucion.

Protocolo (lineas JSON por stdin/stdout):
  peticion : {"cwd", "tests", "target", "trace", "timeout", "max_timeouts",
              "wall", "mem_mb", "pytest_args"}
  respuesta: {"tests": [...], "coverage": {...}, "error": str|None}

Cada peticion corre en un proceso hijo con limites de memoria y CPU, de modo
que un parche que entra en bucle infinito o agota la memoria no afecta al agente.
"""
import json
import os
import resource
import signal
import sys
import time

import pytest  # noqa: F401  (import en caliente: es el costo que se quiere pagar una vez)


class TracePlugin:
    """Plugin de pytest: resultado por prueba, excepcion y lineas ejecutadas."""

    def __init__(self, target, trace, max_timeouts):
        self.target = os.path.realpath(target) if target else None
        self.trace = trace
        self.max_timeouts = max_timeouts
        self.tests = []
        self.coverage = {}
        self.n_timeouts = 0
        self._hits = None

    # -- trazado de lineas (sys.monitoring, PEP 669) -------------------------
    HIT_CAP = 2000   # a partir de aqui la linea deja de instrumentarse: acota el costo en bucles infinitos

    def _on_line(self, code, line):
        if code.co_filename != self._target_fn:
            return sys.monitoring.DISABLE
        n = self._hits.get(line, 0) + 1
        self._hits[line] = n
        if n >= self.HIT_CAP:
            return sys.monitoring.DISABLE
        return None

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        if self.trace and self.target:
            mon = sys.monitoring
            tool = mon.COVERAGE_ID
            self._hits = {}
            self._target_fn = self.target
            mon.use_tool_id(tool, "tdaa")
            mon.register_callback(tool, mon.events.LINE, self._on_line)
            mon.set_events(tool, mon.events.LINE)
            mon.restart_events()
            try:
                yield
            finally:
                mon.set_events(tool, 0)
                mon.register_callback(tool, mon.events.LINE, None)
                mon.free_tool_id(tool)
                self.coverage[item.nodeid] = self._hits
        else:
            yield

    # -- resultado por prueba ---------------------------------------------
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        rep = outcome.get_result()
        if rep.when == "setup" and rep.skipped:
            self.tests.append({"id": item.nodeid, "outcome": "skipped"})
            return
        if rep.when != "call":
            if rep.failed:
                self.tests.append({"id": item.nodeid, "outcome": "error",
                                   "exc_type": "SetupError",
                                   "exc_msg": str(rep.longrepr)[:300]})
            return
        rec = {"id": item.nodeid, "duration": round(rep.duration, 4)}
        if rep.passed:
            rec["outcome"] = "passed"
        elif rep.skipped:
            rec["outcome"] = "skipped"
        else:
            ei = call.excinfo
            msg = str(ei.value)[:300] if ei else ""
            rec["exc_type"] = ei.typename if ei else "Unknown"
            rec["exc_msg"] = msg
            rec["outcome"] = "timeout" if msg.startswith("Timeout") else "failed"
            if rec["outcome"] == "timeout":
                rec["exc_type"] = "Timeout"
                self.n_timeouts += 1
            line = None
            if ei is not None and self.target:
                for entry in ei.traceback:
                    try:
                        if os.path.realpath(str(entry.path)) == self.target:
                            line = entry.lineno + 1
                    except Exception:
                        pass
            rec["exc_line"] = line
        self.tests.append(rec)

    def pytest_runtest_setup(self, item):
        if self.max_timeouts and self.n_timeouts >= self.max_timeouts:
            pytest.skip("tdaa: corte por exceso de timeouts")


def _child(req, wfd):
    try:
        mem = int(req.get("mem_mb", 1024)) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        cpu = int(req.get("wall", 20)) + 2
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        os.setsid()
        os.chdir(req["cwd"])
        sys.path.insert(0, req["cwd"])
        sys.dont_write_bytecode = True
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        plugin = TracePlugin(req.get("target"), req.get("trace", False),
                             req.get("max_timeouts", 0))
        args = list(req["tests"]) + ["-q", "-p", "no:cacheprovider",
                                     "--timeout=%s" % req.get("timeout", 1.0),
                                     "--timeout-method=signal"]
        args += req.get("pytest_args", [])
        code = pytest.main(args, plugins=[plugin])
        cut = plugin.max_timeouts and plugin.n_timeouts >= plugin.max_timeouts
        for t in plugin.tests:
            if cut and t["outcome"] == "skipped":
                t["outcome"] = "notrun"
        out = {"tests": plugin.tests, "coverage": plugin.coverage,
               "error": None if plugin.tests else "pytest termino con codigo %s sin pruebas" % int(code)}
    except BaseException as exc:  # el hijo nunca debe propagar
        out = {"tests": [], "coverage": {}, "error": "%s: %s" % (type(exc).__name__, exc)}
    try:
        os.write(wfd, json.dumps(out).encode())
    finally:
        os._exit(0)


def serve():
    for line in sys.stdin:
        req = json.loads(line)
        rfd, wfd = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(rfd)
            _child(req, wfd)
        os.close(wfd)
        deadline = time.time() + float(req.get("wall", 20))
        chunks = []
        os.set_blocking(rfd, False)
        done = False
        killed = False
        while not done:
            try:
                data = os.read(rfd, 1 << 16)
                if data:
                    chunks.append(data)
                else:
                    done = True
            except BlockingIOError:
                if time.time() > deadline:
                    killed = True
                    try:
                        os.killpg(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    done = True
                else:
                    time.sleep(0.002)
        os.close(rfd)
        try:
            os.waitpid(pid, 0)
        except ChildProcessError:
            pass
        raw = b"".join(chunks)
        if killed or not raw:
            resp = {"tests": [], "coverage": {}, "error": "wall-timeout" if killed else "crash"}
        else:
            try:
                resp = json.loads(raw)
            except ValueError:
                resp = {"tests": [], "coverage": {}, "error": "salida corrupta"}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    serve()
