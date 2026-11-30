"""Prueba diferencial de los parches plausibles contra la versión de referencia.

La suite de QuixBugs es el único oráculo que ve el agente. Para saber si un
parche plausible es además correcto, aquí (fuera del bucle del agente) se
compara su salida con la del programa corregido de QuixBugs sobre entradas
aleatorias. Un parche es "idéntico" si coincide con la corrección de
referencia, "equivalente" si nunca difiere en las entradas generadas y
"sobreajustado" si difiere en alguna.
"""
import ast
import json
import random
import signal
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUIX = Path(sys.argv[1])
N = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
sys.path.insert(0, str(QUIX / "python_testcases"))
from node import Node  # noqa: E402


def strip(src):
    tree = ast.parse(src)
    for n in ast.walk(tree):
        if isinstance(getattr(n, "body", None), list):
            n.body = [s for s in n.body if not (isinstance(s, ast.Expr)
                      and isinstance(s.value, ast.Constant)
                      and isinstance(s.value.value, str))] or [ast.Pass()]
    return ast.unparse(tree)


def load(src, name):
    ns = {}
    exec(compile(src, name, "exec"), ns)
    return ns[name]


def sorted_ints(r):
    return sorted(r.randint(0, 12) for _ in range(r.randint(0, 8)))


def graph(r, cyclic_ok=True):
    n = r.randint(1, 6)
    nodes = [Node(str(i)) for i in range(n)]
    for i, nd in enumerate(nodes):
        pool = nodes if cyclic_ok else nodes[i + 1:]
        nd.successors = r.sample(pool, r.randint(0, min(2, len(pool))))
    return nodes


def linked(r):
    n = r.randint(1, 6)
    nodes = [Node(str(i)) for i in range(n)]
    for a, b in zip(nodes, nodes[1:]):
        a.successor = b
    if r.random() < 0.5:
        nodes[-1].successor = r.choice(nodes)
    return nodes[0]


def rpn(r):
    toks, depth = [], 0
    for _ in range(r.randint(1, 7)):
        if depth >= 2 and r.random() < 0.5:
            toks.append(r.choice("+-*/")); depth -= 1
        else:
            toks.append(float(r.randint(1, 9))); depth += 1
    while depth > 1:
        toks.append(r.choice("+-*/")); depth -= 1
    return toks


def mst_graph(r):
    n = r.randint(2, 6)
    edges = {}
    for i in range(1, n):                       # árbol aleatorio: grafo conexo
        edges[(r.randrange(i), i)] = None
    for _ in range(r.randint(0, n)):
        a, b = r.sample(range(n), 2)
        edges[(min(a, b), max(a, b))] = None
    weights = r.sample(range(1, 100), len(edges))   # pesos distintos: MST único
    return {e: w for e, w in zip(edges, weights)}


# Entradas dentro del dominio que documenta cada programa.
GEN = {
    "depth_first_search": lambda r: (lambda g: (g[0], r.choice(g)))(graph(r, cyclic_ok=False)),
    "detect_cycle": lambda r: (linked(r),),
    "find_first_in_sorted": lambda r: (sorted_ints(r), r.randint(0, 12)),
    "find_in_sorted": lambda r: (sorted_ints(r), r.randint(0, 12)),
    "get_factors": lambda r: (r.randint(1, 3000),),
    "knapsack": lambda r: (r.randint(0, 30), [(r.randint(1, 12), r.randint(1, 30))
                                              for _ in range(r.randint(0, 5))]),
    "levenshtein": lambda r: ("".join(r.choice("abc") for _ in range(r.randint(0, 6))),
                              "".join(r.choice("abc") for _ in range(r.randint(0, 6)))),
    "minimum_spanning_tree": lambda r: (mst_graph(r),),
    "next_permutation": lambda r: ([r.randint(0, 4) for _ in range(r.randint(2, 6))],),
    "quicksort": lambda r: ([r.randint(0, 9) for _ in range(r.randint(0, 8))],),
    "rpn_eval": lambda r: (rpn(r),),
}


class Timeout(Exception):
    pass


def call(fn, args):
    def alarm(*_):
        raise Timeout()
    signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, 1.0)
    try:
        out = fn(*args)
        if hasattr(out, "__next__"):
            out = list(out)
        return ("ok", out)
    except Timeout:
        return ("timeout", None)
    except RecursionError:
        return ("error", "RecursionError")
    except Exception as exc:
        return ("error", type(exc).__name__)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


results = {}
for path in sorted((HERE / "results" / "bugs").glob("*.json")):
    bug = json.loads(path.read_text())
    name = bug["name"]
    if not bug["plausible"]:
        continue
    ref_src = (QUIX / "correct_python_programs" / f"{name}.py").read_text()
    ref_norm = strip(ref_src)
    out = []
    for p in bug["plausible"]:
        entry = {"cid": p["cid"], "operator": p["operator"], "line": p["line"], "edit": p["edit"]}
        if strip(p["source"]) == ref_norm:
            entry["verdict"] = "identico"
        else:
            ref, cand = load(ref_src, name), load(p["source"], name)
            r1, r2 = random.Random(1234), random.Random(1234)
            mismatch = None
            for i in range(N):
                a, b = call(ref, GEN[name](r1)), call(cand, GEN[name](r2))
                if a[0] == "error" and b[0] == "error":
                    continue        # entrada fuera de dominio para ambos
                if a != b:
                    mismatch = {"caso": i, "referencia": repr(a)[:80], "parche": repr(b)[:80]}
                    break
            entry["verdict"] = "sobreajustado" if mismatch else "equivalente"
            entry["mismatch"] = mismatch
        out.append(entry)
        print(f"{name:24s} cid={p['cid']:<4d} {p['operator']} L{p['line']:<3d} {entry['verdict']:14s}"
              f" {entry.get('mismatch') or ''}")
    results[name] = out
(HERE / "results" / "differential.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))
