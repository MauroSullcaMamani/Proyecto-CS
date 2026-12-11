"""Oraculo diferencial: compara un parche con una implementacion de referencia.

La suite de pruebas solo revisa unas pocas entradas. El oraculo genera cientos
de entradas nuevas, ejecuta el parche y la referencia sobre cada una y reporta
la primera entrada en la que difieren (un contraejemplo). Es la misma idea que
la prueba diferencial de parches de PatchDiff, aplicada a funciones aisladas.

Todo se ejecuta en un proceso hijo con limites de memoria y CPU, y cada llamada
tiene su propio tiempo limite, porque un parche puede no terminar.
"""
from __future__ import annotations

import copy
import json
import math
import os
import resource
import signal
import sys
import time
import types
from dataclasses import dataclass, field
from typing import Callable, List, Optional


class _CallTimeout(Exception):
    pass


def _alarm(signum, frame):
    raise _CallTimeout()


def _normalize(value):
    """Convierte generadores y otros iterables perezosos en listas para poder comparar."""
    if isinstance(value, types.GeneratorType):
        return [_normalize(v) for v in value]
    return value


def _equal(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return (math.isnan(a) and math.isnan(b)) or math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and type(a) is type(b):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b))
    try:
        return bool(a == b)
    except Exception:
        return False


def _call(fn, args, timeout):
    """Devuelve ('ok', valor), ('exc', tipo) o ('timeout', None)."""
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        return "ok", _normalize(fn(*copy.deepcopy(args)))
    except _CallTimeout:
        return "timeout", None
    except RecursionError:
        return "exc", "RecursionError"
    except Exception as e:  # el parche puede lanzar cualquier cosa
        return "exc", type(e).__name__
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def _load(src: str, name: str, extra_path: Optional[str]):
    mod = types.ModuleType(name)
    if extra_path and extra_path not in sys.path:
        sys.path.insert(0, extra_path)
    exec(compile(src, name, "exec"), mod.__dict__)
    return mod


@dataclass
class OracleResult:
    compared: int = 0                 # entradas en las que la referencia termino
    diverged: int = 0                 # entradas con salida distinta
    counterexample: Optional[str] = None
    kinds: dict = field(default_factory=dict)   # tipo de divergencia -> veces
    error: Optional[str] = None
    truncated: bool = False           # se corto tras varios tiempos limite
    first_index: Optional[int] = None # posicion (0-based) de la primera entrada en la que difieren

    @property
    def equivalent(self) -> bool:
        return self.error is None and self.compared > 0 and self.diverged == 0


def _child(candidate, reference, func, inputs, timeout, extra_path, wfd, max_timeouts):
    try:
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        sys.setrecursionlimit(3000)
        signal.signal(signal.SIGALRM, _alarm)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        ref = getattr(_load(reference, "referencia", extra_path), func)
        res = OracleResult()
        try:
            cand = getattr(_load(candidate, "candidato", extra_path), func)
        except Exception as e:
            res.error = "el parche no carga: %s" % type(e).__name__
            cand = None
        if cand is not None:
            for pos, args in enumerate(inputs):
                rk, rv = _call(ref, args, timeout)
                if rk == "timeout":
                    continue                       # entrada demasiado grande para la referencia
                ck, cv = _call(cand, args, timeout)
                res.compared += 1
                same = (rk == ck) and _equal(rv, cv)
                if not same:
                    res.diverged += 1
                    kind = "tiempo limite" if ck == "timeout" else ("excepcion" if ck == "exc" or rk == "exc" else "valor distinto")
                    res.kinds[kind] = res.kinds.get(kind, 0) + 1
                    if ck == "timeout" and res.kinds["tiempo limite"] >= max_timeouts:
                        res.truncated = True               # el parche no termina: no hace falta seguir
                        break
                    if res.first_index is None:
                        res.first_index = pos
                    if res.counterexample is None:
                        res.counterexample = ("entrada=%s esperado=%s obtenido=%s" % (
                            _short(args), _short(rv if rk == "ok" else rk + ":" + str(rv)),
                            _short(cv if ck == "ok" else ck + ":" + str(cv))))
        out = res.__dict__
    except BaseException as e:
        out = OracleResult(error="%s: %s" % (type(e).__name__, e)).__dict__
    os.write(wfd, json.dumps(out).encode())
    os._exit(0)


def _short(x, n=160):
    s = repr(x)
    return s if len(s) <= n else s[: n - 3] + "..."


def differential_check(candidate: str, reference: str, func: str, inputs: List[tuple],
                       timeout: float = 0.2, wall: float = 300.0, extra_path: Optional[str] = None,
                       max_timeouts: int = 3) -> OracleResult:
    """Compara `func` del parche y de la referencia sobre `inputs` (lista de tuplas de argumentos)."""
    rfd, wfd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(rfd)
        _child(candidate, reference, func, inputs, timeout, extra_path, wfd, max_timeouts)
    os.close(wfd)
    os.set_blocking(rfd, False)
    deadline, chunks = time.time() + wall, []
    while True:
        try:
            data = os.read(rfd, 1 << 16)
            if not data:
                break
            chunks.append(data)
        except BlockingIOError:
            if time.time() > deadline:
                os.kill(pid, signal.SIGKILL)
                break
            time.sleep(0.005)
    os.close(rfd)
    os.waitpid(pid, 0)
    raw = b"".join(chunks)
    if not raw:
        return OracleResult(error="el proceso del oraculo no respondio")
    return OracleResult(**json.loads(raw))


def make_oracle(reference: str, func: str, inputs: List[tuple], **kw) -> Callable[[str], OracleResult]:
    """Fabrica un oraculo para el agente: recibe el fuente del parche y devuelve el veredicto."""
    return lambda candidate: differential_check(candidate, reference, func, inputs, **kw)
