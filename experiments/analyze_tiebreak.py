"""Revision B-M4 y B-m1: localizacion y ablacion con desempate aleatorio, y distribucion de C0 por semilla.

Fuera de linea: usa la observacion con traza guardada en results/cache y el resultado de cada
parche de la enumeracion (results/enum), sin volver a ejecutar nada.
Uso: python experiments/analyze_tiebreak.py
"""
import glob, hashlib, json, os, random, statistics as st, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from scipy.stats import wilcoxon, binomtest
from tdaa import quixbugs as q
from tdaa.localize import rank_lines
from tdaa.mutators import statement_lines
from tdaa.proposers import MutationProposer, Observation
from tdaa.sandbox import RunResult

QUIX = os.environ.get("QUIXBUGS", "/home/claude/ext/QuixBugs")
RES = os.path.join(ROOT, "results")
DRAWS, SEEDS = 1000, 20


def base_of(name):
    src = q.buggy_source(QUIX, name)
    cache = json.load(open(os.path.join(RES, "cache", name + ".json")))
    return src, RunResult.from_json(cache[hashlib.sha1(src.encode()).hexdigest() + "T"])


out = {"localization": {}, "ablation": {}, "c0_by_seed": {}}
# ---------------- P3 con desempate aleatorio
LOC = {"traza (C1)": dict(use_traceback=True, use_coverage=False, use_hits=False),
       "Ochiai puro": dict(use_traceback=False, use_coverage=True, use_hits=False),
       "Ochiai + traza + visitas (C2, C3)": dict(use_traceback=True, use_coverage=True, use_hits=True)}
progs = []
for f in sorted(glob.glob(os.path.join(RES, "bugs", "*.json"))):
    b = json.load(open(f))
    if b.get("faulty_lines"):
        progs.append(b)
for lab, kw in LOC.items():
    t1 = t3 = t5 = rk = 0.0
    src_order = {"top1": 0, "top3": 0, "top5": 0, "rank": 0.0}
    for b in progs:
        src, base = base_of(b["bug"])
        lines = statement_lines(src)
        r0 = min(rank_lines(base, lines, **kw).index(l) + 1 for l in b["faulty_lines"] if l in lines)
        src_order["top1"] += r0 <= 1; src_order["top3"] += r0 <= 3; src_order["top5"] += r0 <= 5; src_order["rank"] += r0
        rnd = random.Random(7)
        for _ in range(DRAWS):
            sh = list(lines); rnd.shuffle(sh)
            r = min(rank_lines(base, sh, **kw).index(l) + 1 for l in b["faulty_lines"] if l in lines)
            t1 += r <= 1; t3 += r <= 3; t5 += r <= 5; rk += r
    n = len(progs)
    out["localization"][lab] = {"random_tiebreak": {"top1": round(t1 / DRAWS, 2), "top3": round(t3 / DRAWS, 2), "top5": round(t5 / DRAWS, 2), "mean_rank": round(rk / DRAWS / n, 2)},
                                "source_order": {**{k: v for k, v in src_order.items() if k != "rank"}, "mean_rank": round(src_order["rank"] / n, 2)}}
out["localization_n"] = len(progs)
# azar puro: esperado
exp = {"top1": 0.0, "top3": 0.0, "top5": 0.0, "rank": 0.0}
for b in progs:
    L = len(statement_lines(q.buggy_source(QUIX, b["bug"])))
    for k in (1, 3, 5):
        exp["top%d" % k] += min(1.0, k / L)
    exp["rank"] += (L + 1) / 2
out["localization"]["azar"] = {"top1": round(exp["top1"], 2), "top3": round(exp["top3"], 2), "top5": round(exp["top5"], 2), "mean_rank": round(exp["rank"] / len(progs), 2)}

# ---------------- ablacion (validaciones) con desempate aleatorio, 20 semillas
CFG = {"C1": dict(localization="traceback", operator_guidance=False),
       "C2": dict(localization="coverage", operator_guidance=False),
       "C3": dict(localization="coverage", operator_guidance=True)}
KEY = {"C1": "C1_traza_error", "C2": "C2_cobertura", "C3": "C3_completo"}
rows = []
for f in sorted(glob.glob(os.path.join(RES, "enum", "*.json"))):
    e = json.load(open(f)); name = e["bug"]
    b = json.load(open(os.path.join(RES, "bugs", name + ".json")))
    src, base = base_of(name)
    plaus = {c["index"]: c["plausible"] for c in e["candidates"]}
    obs = Observation(src, base)
    def vals(prop):
        for i, c in enumerate(prop.propose(obs)):
            if plaus[c.index]:
                return i + 1
        return None
    row = {"bug": name, "C0": st.mean(d["validations"] for d in b["configs"]["C0_ciego"]),
           "C0_min": min(d["validations"] for d in b["configs"]["C0_ciego"]), "C0_max": max(d["validations"] for d in b["configs"]["C0_ciego"])}
    for cid, kw in CFG.items():
        v_src = vals(MutationProposer(**kw))
        assert v_src == b["configs"][KEY[cid]]["validations"], (name, cid, v_src)   # reproduce la corrida original
        vs = [vals(MutationProposer(tiebreak="random", seed=s, **kw)) for s in range(SEEDS)]
        row[cid] = {"source": v_src, "random_mean": st.mean(vs), "random_min": min(vs), "random_max": max(vs)}
    rows.append(row)
out["ablation"]["per_bug"] = rows
for cid in ("C1", "C2", "C3"):
    rm = [r[cid]["random_mean"] for r in rows]
    c0 = [r["C0"] for r in rows]
    w = wilcoxon(c0, rm)
    wins = sum(a < b for a, b in zip(rm, c0)); ties = sum(a == b for a, b in zip(rm, c0))
    out["ablation"][cid] = {"median_random": round(st.median(rm), 2), "mean_random": round(st.mean(rm), 2),
                            "median_source": st.median(r[cid]["source"] for r in rows),
                            "wilcoxon_p_vs_C0": round(float(w.pvalue), 3), "beats_C0": wins, "ties_C0": ties,
                            "sign_p": round(binomtest(wins, len(rows) - ties).pvalue, 3)}
# ---------------- C0 por semilla (B-m1)
seed_meds = []
for s in range(SEEDS):
    seed_meds.append(st.median(json.load(open(os.path.join(RES, "bugs", r["bug"] + ".json")))["configs"]["C0_ciego"][s]["validations"] for r in rows))
out["c0_by_seed"] = {"median_of_means": st.median(r["C0"] for r in rows), "seed_medians_min": min(seed_meds), "seed_medians_max": max(seed_meds),
                     "seed_medians_median": st.median(seed_meds),
                     "per_program_range": {r["bug"]: [r["C0_min"], r["C0_max"]] for r in rows}}
json.dump(out, open(os.path.join(RES, "tiebreak_stats.json"), "w"), indent=1, ensure_ascii=False)
print(json.dumps({k: v for k, v in out.items() if k != "ablation"}, indent=1, ensure_ascii=False)[:3000])
print(json.dumps({k: v for k, v in out["ablation"].items() if k != "per_bug"}, indent=1))

# ---------------- prueba pareada de la localizacion con desempate aleatorio frente al azar
pairs = []
for b in progs:
    src, base = base_of(b["bug"])
    lines = statement_lines(src); L = len(lines)
    rnd = random.Random(7); rk = 0.0; t1 = 0.0
    for _ in range(DRAWS):
        sh = list(lines); rnd.shuffle(sh)
        r = min(rank_lines(base, sh).index(l) + 1 for l in b["faulty_lines"] if l in lines)
        rk += r; t1 += r <= 1
    pairs.append({"bug": b["bug"], "L": L, "exp_rank_ochiai": rk / DRAWS, "exp_rank_random": (L + 1) / 2,
                  "p_top1_ochiai": t1 / DRAWS, "p_top1_random": 1 / L})
w = wilcoxon([p["exp_rank_ochiai"] for p in pairs], [p["exp_rank_random"] for p in pairs])
better = sum(p["exp_rank_ochiai"] < p["exp_rank_random"] - 1e-9 for p in pairs)
worse = sum(p["exp_rank_ochiai"] > p["exp_rank_random"] + 1e-9 for p in pairs)
out["localization_test"] = {"wilcoxon_rank_p": round(float(w.pvalue), 4), "better": better, "worse": worse, "n": len(pairs),
                            "per_program": pairs}
json.dump(out, open(os.path.join(RES, "tiebreak_stats.json"), "w"), indent=1, ensure_ascii=False)
print("rango esperado Ochiai vs azar: p =", round(float(w.pvalue), 4), "mejor", better, "peor", worse)
