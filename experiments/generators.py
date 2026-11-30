"""Generadores de entradas aleatorias para la prueba diferencial de los 14 programas reparables.

Cada generador recibe un random.Random y devuelve una tupla de argumentos. Las
entradas respetan la precondicion del programa (por ejemplo, listas ordenadas en
find_first_in_sorted) y son pequenas para que la referencia termine rapido,
porque algunas versiones de QuixBugs son exponenciales (levenshtein).
"""
import os
import sys

QUIX = os.environ.get("QUIXBUGS", "/home/claude/ext/QuixBugs")
sys.path.insert(0, os.path.join(QUIX, "python_programs"))
from node import Node  # noqa: E402

# contraejemplos legibles: un nodo se muestra con su valor y sus sucesores
Node.__repr__ = lambda self: "N(%s->%s)" % (self.value, [getattr(n, "value", n) for n in (self.successors or [])])


def g_bitcount(r):
    return (r.choice([r.randint(0, 64), r.randint(0, 10 ** 6), r.randint(0, 2 ** 40)]),)


def g_bucketsort(r):
    k = r.randint(1, 12)
    return ([r.randrange(k) for _ in range(r.randint(0, 15))], k)


def g_depth_first_search(r):
    n = r.randint(1, 8)
    nodes = [Node(value=i, successors=[]) for i in range(n)]
    for a in nodes:
        a.successors = [b for b in nodes if r.random() < 0.25]
    return (r.choice(nodes), r.choice(nodes + [Node(value="fuera", successors=[])]))


def g_find_first_in_sorted(r):
    arr = sorted(r.randint(0, 9) for _ in range(r.randint(0, 12)))
    return (arr, r.randint(-1, 10))


def g_gcd(r):
    return (r.randint(0, 500), r.randint(0, 500))


def g_hanoi(r):
    start, end = r.sample([1, 2, 3], 2)
    return (r.randint(0, 7), start, end)


def g_knapsack(r):
    items = [(r.randint(1, 15), r.randint(0, 40)) for _ in range(r.randint(0, 8))]
    return (r.randint(0, 40), items)


def g_levenshtein(r):
    alpha = "abc"
    return ("".join(r.choice(alpha) for _ in range(r.randint(0, 6))),
            "".join(r.choice(alpha) for _ in range(r.randint(0, 6))))


def g_minimum_spanning_tree(r):
    n = r.randint(2, 7)
    edges, w = {}, r.sample(range(1, 1000), 30)
    for u in range(n):
        for v in range(u + 1, n):
            if r.random() < 0.5 and len(edges) < 30:
                edges[(u, v)] = w[len(edges)]          # pesos distintos: el arbol minimo es unico
    if not edges:
        edges[(0, 1)] = w[0]
    return (edges,)


def g_next_permutation(r):
    perm = r.sample(range(10), r.randint(2, 7))
    if perm == sorted(perm, reverse=True):              # sin siguiente permutacion: fuera de la precondicion
        perm.reverse()
    return (perm,)


def g_pascal(r):
    return (r.randint(1, 14),)


def g_quicksort(r):
    return ([r.randint(0, 9) for _ in range(r.randint(0, 12))],)


def g_rpn_eval(r):
    """Expresion RPN valida con operandos float y divisor distinto de cero en lo posible."""
    def build(depth):
        if depth == 0 or r.random() < 0.3:
            return [float(r.randint(1, 9))]
        return build(depth - 1) + build(depth - 1) + [r.choice("+-*/")]
    return (build(r.randint(1, 3)),)


def g_sieve(r):
    return (r.randint(0, 200),)


GENERATORS = {k[2:]: v for k, v in globals().items() if k.startswith("g_")}


def make_inputs(name, n=400, seed=1):
    import random
    r = random.Random(seed)
    return [GENERATORS[name](r) for _ in range(n)]
