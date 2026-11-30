"""Proceso de trabajo del sandbox.

Se ejecuta DENTRO del entorno aislado (sin red, con límites de memoria y CPU).
Mantiene pytest importado y, por cada orden recibida por stdin, se bifurca
(fork): el hijo importa el programa candidato desde cero, ejecuta las pruebas
y escribe el informe; el padre vigila el reloj y mata al hijo si se excede.

Protocolo: una línea JSON por orden, una línea JSON por respuesta.
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time


def _child(order, root, report_path):
    import pytest

    from tdaa.pytest_plugin import EvidencePlugin

    # Silencia la salida de pytest: la evidencia viaja por el informe JSON.
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.dup2(devnull, 2)
    started = time.time()
    plugin = EvidencePlugin(
        [os.path.join(root, t) for t in order["targets"]],
        trace=order.get("trace", False),
        test_timeout=order.get("test_timeout", 2.0),
    )
    plugin.root = os.path.realpath(root)
    args = ["-q", "-p", "no:cacheprovider", "--no-header", "-o", "addopts="]
    if order.get("fail_fast"):
        args.append("-x")
    args += order["test_args"]
    try:
        code = int(pytest.main(args, plugins=[plugin]))
    except BaseException as exc:  # el candidato puede romper la sesión entera
        code = -1
        plugin.collect_errors.append({"nodeid": "<session>", "message": repr(exc)[:500]})
    data = plugin.result(started)
    data["exit_code"] = code
    with open(report_path, "w") as fh:
        json.dump(data, fh)
    os._exit(0)


def main():
    root = os.path.realpath(sys.argv[1])
    os.chdir(root)
    sys.path.insert(0, root)
    sys.dont_write_bytecode = True
    import pytest  # noqa: F401  (se importa una vez; los hijos lo heredan)

    report_path = os.path.join(root, ".tdaa_report.json")
    out = sys.stdout
    for line in sys.stdin:
        order = json.loads(line)
        if os.path.exists(report_path):
            os.unlink(report_path)
        pid = os.fork()
        if pid == 0:
            os.setsid()
            _child(order, root, report_path)
        deadline = time.time() + order.get("wall_timeout", 120.0)
        status = "ok"
        while True:
            done, _ = os.waitpid(pid, os.WNOHANG)
            if done:
                break
            if time.time() > deadline:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                os.waitpid(pid, 0)
                status = "killed"
                break
            time.sleep(0.002)
        if status == "ok" and os.path.exists(report_path):
            with open(report_path) as fh:
                data = json.load(fh)
        else:
            data = {"tests": [], "collect_errors": [], "exit_code": -9, "wall": None}
            status = "killed" if status == "killed" else "crashed"
        data["status"] = status
        out.write(json.dumps(data) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
