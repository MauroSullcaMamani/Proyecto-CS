"""Estadisticas pedidas en la revision: formulas espectrales alternativas, significancia de P3
y detalles del ejemplo de sieve. Fuera de linea: lee results/cache, results/bugs y results/enum."""
import glob, hashlib, json, math, os, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from tdaa import quixbugs as q
from tdaa.mutators import statement_lines
from tdaa.sandbox import RunResult
QUIX = os.environ.get("QUIXBUGS", "/home/claude/ext/QuixBugs")
RES = os.path.join(ROOT, "results")


def spectra(res, lines):
    failed = [t.id for t in res.tests if not t.ok]; passed = res.passed
    F, P = len(failed), len(passed)
    out = {}
    for ln in lines:
        ef = sum(1 for t in failed if res.coverage.get(t, {}).get(ln))
        ep = sum(1 for t in passed if res.coverage.get(t, {}).get(ln))
        och = ef / math.sqrt(F * (ef + ep)) if ef and F else 0.0
        fr, pr = (ef / F if F else 0.0), (ep / P if P else 0.0)
        tar = fr / (fr + pr) if (fr + pr) else 0.0
        den = ep + (F - ef)
        dst = (ef * ef / den) if den else (float("inf") if ef else 0.0)
        out[ln] = {"ochiai": och, "tarantula": tar, "dstar": dst}
    return out


def rank(res, lines, score):
    """Mismo desempate que tdaa.localize.rank_lines: sospecha, traza de error, visitas, orden del archivo."""
    tb, hot = {}, {}
    for t in res.failing:
        if t.exc_line and t.outcome != "timeout":
            tb[t.exc_line] = tb.get(t.exc_line, 0) + 1
        if t.outcome == "timeout":
            for ln, n in res.coverage.get(t.id, {}).items():
                hot[ln] = max(hot.get(ln, 0), n)
    mh = max(hot.values(), default=0) or 1; nf = len(res.failing) or 1
    pos = {ln: i for i, ln in enumerate(lines)}
    return sorted(lines, key=lambda ln: (-round(score[ln], 6), -tb.get(ln, 0) / nf, -round(hot.get(ln, 0) / mh, 2), pos[ln]))


def poisson_binomial_tail(ps, k):
    """P(X >= k) para una suma de Bernoulli independientes con probabilidades ps."""
    dist = [1.0]
    for p in ps:
        new = [0.0] * (len(dist) + 1)
        for i, v in enumerate(dist):
            new[i] += v * (1 - p); new[i + 1] += v * p
        dist = new
    return sum(dist[k:])


out = {"formulas": {}, "significance": {}}
progs = []
for f in sorted(glob.glob(os.path.join(RES, "bugs", "*.json"))):
    b = json.load(open(f))
    if not b.get("faulty_lines"):
        continue
    src = q.buggy_source(QUIX, b["bug"])
    cache = json.load(open(os.path.join(RES, "cache", b["bug"] + ".json")))
    res = RunResult.from_json(cache[hashlib.sha1(src.encode()).hexdigest() + "T"])
    lines = statement_lines(src)
    sp = spectra(res, lines)
    r = {}
    for form in ("ochiai", "tarantula", "dstar"):
        order = rank(res, lines, {ln: sp[ln][form] for ln in lines})
        r[form] = min(order.index(l) + 1 for l in b["faulty_lines"] if l in order)
    progs.append({"bug": b["bug"], "L": len(lines), **r})
n = len(progs)
for form in ("ochiai", "tarantula", "dstar"):
    rs = [p[form] for p in progs]
    out["formulas"][form] = {"top1": sum(x <= 1 for x in rs), "top3": sum(x <= 3 for x in rs), "top5": sum(x <= 5 for x in rs),
                             "mean_rank": round(sum(rs) / n, 2)}
for k in (1, 3, 5):
    ps = [min(1.0, k / p["L"]) for p in progs]
    obs = out["formulas"]["ochiai"]["top%d" % k]
    out["significance"]["top%d" % k] = {"observed": obs, "expected": round(sum(ps), 2),
                                        "p_value": round(poisson_binomial_tail(ps, obs), 3)}
out["n_programs"] = n
# ejemplo de sieve: que pruebas pasa el parche "negar condicion"
e = json.load(open(os.path.join(RES, "enum", "sieve.json")))
base = e["base"]["tests"]
failing = [i for i, t in enumerate(base) if t["outcome"] not in ("passed", "skipped")]
ex = [c for c in e["candidates"] if c["op"] == "BOOL" and not c["equivalent"] and c["vec"].count("1") == 2]
out["sieve"] = [{"desc": "L%d %s %s" % (c["line"], c["op"], c["desc"]), "vec": c["vec"],
                 "passes_failing_tests": [base[i]["id"].split("::")[-1] for i in failing if c["vec"][i] == "1"],
                 "counterexample": c["counterexample"]} for c in ex]
out["sieve_failing_tests"] = [base[i]["id"].split("::")[-1] for i in failing]
json.dump(out, open(os.path.join(RES, "review_stats.json"), "w"), indent=1, ensure_ascii=False)
print(json.dumps(out, indent=1, ensure_ascii=False))

# ---------------- tiempo por reparacion (suma de duraciones de pytest de cada validacion) ----------------
from tdaa.proposers import MutationProposer, Observation
from tdaa.mutators import generate_candidates


def run_seconds(entry):
    return sum(t.get("duration") or 0.0 for t in entry["tests"])


times = {"C0": [], "C1": [], "C2": [], "C3": []}
per_exec = []
for f in sorted(glob.glob(os.path.join(RES, "bugs", "*.json"))):
    b = json.load(open(f))
    if not b["configs"]["C3_completo"]["fixed"]:
        continue
    src = q.buggy_source(QUIX, b["bug"])
    cache = json.load(open(os.path.join(RES, "cache", b["bug"] + ".json")))
    base = RunResult.from_json(cache[hashlib.sha1(src.encode()).hexdigest() + "T"])
    def secs(prop, n):
        tot = 0.0
        for c in list(prop.propose(Observation(src, base)))[:n]:
            e = cache.get(hashlib.sha1(c.source.encode()).hexdigest() + "F")
            tot += run_seconds(e)
            per_exec.append(run_seconds(e))
        return tot
    times["C3"].append(secs(MutationProposer(), b["configs"]["C3_completo"]["validations"]))
    times["C2"].append(secs(MutationProposer(operator_guidance=False), b["configs"]["C2_cobertura"]["validations"]))
    times["C1"].append(secs(MutationProposer(localization="traceback", operator_guidance=False), b["configs"]["C1_traza_error"]["validations"]))
    times["C0"].append(st.mean(secs(MutationProposer(localization="none", operator_guidance=False, seed=s), d["validations"])
                               for s, d in enumerate(b["configs"]["C0_ciego"])))
import statistics as st2
out["seconds_per_repair"] = {k: {"median": round(st2.median(v), 1), "mean": round(st2.mean(v), 1), "max": round(max(v), 1)} for k, v in times.items()}
out["test_seconds_per_execution_mean"] = round(st2.mean(per_exec), 3)
json.dump(out, open(os.path.join(RES, "review_stats.json"), "w"), indent=1, ensure_ascii=False)
print(json.dumps(out["seconds_per_repair"], indent=1), out["test_seconds_per_execution_mean"])
