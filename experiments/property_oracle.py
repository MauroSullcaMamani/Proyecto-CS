"""Revision B-M6: oraculo SIN version de referencia y cobertura de los generadores de entradas.

1) Oraculo por propiedades: para cada programa reparable se escriben propiedades de la
   especificacion (salida ordenada y permutacion, divisores, movimientos legales de Hanoi...)
   y relaciones metamorficas (f(2n) = f(n) en bitcount, simetria de levenshtein...). Ninguna
   usa la implementacion de referencia. Se evalua sobre los mismos 64 parches del analisis de
   recall (los que pasan al menos una prueba fallida), con las 400 entradas de semilla 2.
2) Cobertura de lineas que las 400 entradas (semilla 1) logran sobre la version de referencia.

Uso: python experiments/property_oracle.py --quixbugs RUTA
"""
import argparse, collections, copy, json, math, os, resource, signal, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT); sys.path.insert(0, HERE)
from tdaa import quixbugs as q
from tdaa.mutators import generate_candidates, statement_lines
from generators import make_inputs


class _TO(Exception):
    pass


def _alarm(s, f):
    raise _TO()


def _norm(v):
    return list(v) if isinstance(v, types.GeneratorType) else v


def is_sorted(x):
    return all(a <= b for a, b in zip(x, x[1:]))


def is_perm(a, b):
    return collections.Counter(a) == collections.Counter(b)


def isprime(n):
    return n >= 2 and all(n % d for d in range(2, int(n ** 0.5) + 1))


def split_rpn(tokens):
    """Divide una expresion RPN L R op en (L, R, op)."""
    depth, i = 0, len(tokens) - 2
    while i >= 0:
        depth += 1 if not isinstance(tokens[i], str) else -1
        if depth == 1:
            return tokens[:i], tokens[i:-1], tokens[-1]
        i -= 1
    return None


# Cada propiedad recibe f (el programa a evaluar), los argumentos y la salida ya calculada.
# Devuelve True si se cumple. Las llamadas extra a f son relaciones metamorficas.
def p_bitcount(f, a, y):
    n = a[0]
    return isinstance(y, int) and 0 <= y <= max(1, n.bit_length()) and f(2 * n) == y and f(2 * n + 1) == y + 1


def p_bucketsort(f, a, y):
    return is_sorted(y) and is_perm(y, a[0])


def p_depth_first_search(f, a, y):
    start, goal = a
    if goal is start:
        return y is True
    nodes, stack = set(), [start]
    while stack:                       # nodos del grafo (todos los alcanzables desde start)
        n = stack.pop()
        if id(n) in nodes:
            continue
        nodes.add(id(n)); stack.extend(n.successors)
    has_incoming = id(goal) in nodes   # la meta no aparece en el grafo: no puede ser alcanzable
    return y is False if not has_incoming else isinstance(y, bool)


def p_find_first_in_sorted(f, a, y):
    arr, x = a
    if y == -1:
        return x not in arr
    return isinstance(y, int) and 0 <= y < len(arr) and arr[y] == x and (y == 0 or arr[y - 1] != x)


def p_gcd(f, a, y):
    x, z = a
    if x == 0 and z == 0:
        return y == 0
    ok = isinstance(y, int) and y > 0 and x % y == 0 and z % y == 0
    return ok and f(z, x) == y and f(2 * x, 2 * z) == 2 * y


def p_hanoi(f, a, y):
    h, start, end = a
    pegs = {1: [], 2: [], 3: []}
    pegs[start] = list(range(h, 0, -1))
    for mv in y:
        s, e = mv
        if not pegs[s] or (pegs[e] and pegs[e][-1] < pegs[s][-1]):
            return False
        pegs[e].append(pegs[s].pop())
    return pegs[end] == list(range(h, 0, -1)) and len(y) == 2 ** h - 1


def p_knapsack(f, a, y):
    cap, items = a
    ok = isinstance(y, int) and 0 <= y <= sum(v for w, v in items)
    return ok and f(cap + 5, items) >= y and f(cap, items + [(cap + 1, 99)]) == y and f(cap, []) == 0


def p_levenshtein(f, a, y):
    s, t = a
    ok = isinstance(y, int) and abs(len(s) - len(t)) <= y <= max(len(s), len(t)) and (y == 0) == (s == t)
    return ok and f(t, s) == y and f(s, s) == 0


def p_minimum_spanning_tree(f, a, y):
    edges = a[0]
    y = set(y)
    if not y <= set(edges):
        return False
    parent = {}
    def find(u):
        while parent.setdefault(u, u) != u:
            u = parent[u]
        return u
    for u, v in y:                     # sin ciclos
        ru, rv = find(u), find(v)
        if ru == rv:
            return False
        parent[ru] = rv
    for u, v in edges:                 # abarca: toda arista del grafo une nodos ya conectados
        if find(u) != find(v):
            return False
    return True


def p_next_permutation(f, a, y):
    p = a[0]
    return is_perm(y, p) and list(y) > list(p)


def p_pascal(f, a, y):
    n = a[0]
    return (len(y) == n and all(len(r) == i + 1 and sum(r) == 2 ** i and r == r[::-1] and r[0] == r[-1] == 1
                                for i, r in enumerate(y)))


def p_quicksort(f, a, y):
    return is_sorted(y) and is_perm(y, a[0])


def p_rpn_eval(f, a, y):
    tok = a[0]
    if len(tok) == 1:
        return math.isclose(y, tok[0])
    sp = split_rpn(tok)
    if sp is None:
        return True
    L, R, op = sp
    try:
        sw = f(R + L + [op])           # relacion metamorfica: intercambiar operandos
    except ZeroDivisionError:          # entrada fuera de la precondicion
        return True
    if not (math.isfinite(y) and math.isfinite(sw)):
        return True
    if op in "+*":
        return math.isclose(sw, y, rel_tol=1e-9, abs_tol=1e-9)
    if op == "-":
        return math.isclose(sw, -y, rel_tol=1e-9, abs_tol=1e-9)
    return y == 0 or sw == 0 or math.isclose(sw * y, 1.0, rel_tol=1e-6)


def p_sieve(f, a, y):
    n = a[0]
    return all(isprime(p) and p <= n for p in y) and is_sorted(y) and len(set(y)) == len(y) and ((2 in y) == (n >= 2))


PROPS = {k[2:]: v for k, v in globals().items() if k.startswith("p_")}


def load(src, name, extra):
    mod = types.ModuleType(name)
    if extra not in sys.path:
        sys.path.insert(0, extra)
    exec(compile(src, name, "exec"), mod.__dict__)
    return getattr(mod, name)


def check(src, name, inputs, extra, timeout=0.2):
    """Devuelve el indice de la primera entrada que viola una propiedad, o None. En un proceso hijo."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        signal.signal(signal.SIGALRM, _alarm)
        res, tos = None, 0
        try:
            f = load(src, name, extra)
            prop = PROPS[name]
            def F(*a):
                return _norm(f(*copy.deepcopy(a)))
            for i, args in enumerate(inputs):
                signal.setitimer(signal.ITIMER_REAL, timeout)
                try:
                    try:
                        y = F(*args)
                    except ZeroDivisionError:
                        if name == "rpn_eval":          # division por cero: fuera de la precondicion
                            continue
                        raise
                    ok = prop(F, copy.deepcopy(args), y)
                except _TO:
                    ok = False; tos += 1
                except Exception:
                    ok = False
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                if not ok:
                    res = i; break
        except Exception:
            res = 0
        os.write(w, json.dumps(res).encode()); os._exit(0)
    os.close(w)
    data = b""
    while True:
        chunk = os.read(r, 65536)
        if not chunk:
            break
        data += chunk
    os.waitpid(pid, 0); os.close(r)
    return json.loads(data or b"0")


def ref_coverage(src, name, inputs, extra):
    """Fraccion de lineas ejecutables de la referencia que ejecutan las entradas."""
    hit = set()
    def tr(frame, event, arg):
        if frame.f_code.co_filename == "<ref>":
            if event == "line":
                hit.add(frame.f_lineno)
            return tr
        return None
    mod = types.ModuleType(name)
    exec(compile(src, "<ref>", "exec"), mod.__dict__)
    f = getattr(mod, name)
    signal.signal(signal.SIGALRM, _alarm)
    sys.settrace(tr)
    try:
        for args in inputs:
            signal.setitimer(signal.ITIMER_REAL, 0.5)
            try:
                _norm(f(*copy.deepcopy(args)))
            except Exception:
                pass
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
    finally:
        sys.settrace(None)
    body = [l for l in statement_lines(src) if not src.splitlines()[l - 1].lstrip().startswith("def ")]
    return len(set(body) & hit), len(body)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--quixbugs", required=True); ap.add_argument("--out", default="results")
    a = ap.parse_args()
    extra = os.path.join(a.quixbugs, "python_programs")
    rows = json.load(open(os.path.join(a.out, "oracle_recall.json")))["rows"]
    by = collections.defaultdict(list)
    for r in rows:
        by[r["bug"]].append(r)
    out, cov = [], {}
    for name in sorted(by):
        cands = {c.index: c for c in generate_candidates(q.buggy_source(a.quixbugs, name))}
        inputs = make_inputs(name, 400, seed=2)
        ref = q.reference_source(a.quixbugs, name)
        ref_ok = check(ref, name, inputs, extra)
        hit, tot = ref_coverage(ref, name, make_inputs(name, 400, seed=1), extra)
        cov[name] = {"covered": hit, "lines": tot, "reference_passes_properties": ref_ok is None}
        for r in by[name]:
            first = check(cands[r["index"]].source, name, inputs, extra)
            out.append({"bug": name, "index": r["index"], "truth_equivalent": r["truth_equivalent"], "flagged": first is not None, "first_index": first})
        print(name, cov[name], sum(o["flagged"] for o in out if o["bug"] == name and not o["truth_equivalent"]), "/",
              sum(1 for o in out if o["bug"] == name and not o["truth_equivalent"]), flush=True)
    wrong = [o for o in out if not o["truth_equivalent"]]; right = [o for o in out if o["truth_equivalent"]]
    summ = {"n_incorrect": len(wrong), "detected": sum(o["flagged"] for o in wrong),
            "false_positives": sum(o["flagged"] for o in right), "n_correct": len(right),
            "missed": [(o["bug"], o["index"]) for o in wrong if not o["flagged"]],
            "detected_within_10": sum(1 for o in wrong if o["flagged"] and o["first_index"] < 10),
            "coverage": cov, "coverage_total": [sum(c["covered"] for c in cov.values()), sum(c["lines"] for c in cov.values())],
            "rows": out}
    json.dump(summ, open(os.path.join(a.out, "property_oracle.json"), "w"), indent=1)
    print({k: v for k, v in summ.items() if k not in ("rows", "coverage")})
