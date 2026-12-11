"""Analiza la enumeracion completa: sobreajuste, tamano de la suite y localizacion.

Lee results/enum/*.json y escribe results/enum_summary.json y dos figuras.
Todo es analisis fuera de linea: no ejecuta parches.
"""
import glob
import json
import math
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import matplotlib                                                   # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt                                     # noqa: E402

from tdaa.localize import rank_lines                                # noqa: E402
from tdaa.proposers import MutationProposer, Observation            # noqa: E402
from tdaa.sandbox import RunResult                                  # noqa: E402

RES, FIG = os.path.join(ROOT, "results"), os.path.join(ROOT, "figures")
FRACS = [0.0, 0.25, 0.5, 0.75, 1.0]          # 0.0 = una sola prueba (la minima que falla)
DRAWS = 200
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#52514e", "xtick.color": "#52514e",
                     "ytick.color": "#52514e", "axes.grid": True, "grid.color": "#e6e5e0", "grid.linewidth": 0.6,
                     "figure.dpi": 200, "savefig.bbox": "tight"})
COL = {"C0": "#52514e", "C1": "#eda100", "C3": "#2a78d6", "C4": "#eb6834", "ok": "#1baf7a"}

bugs = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(RES, "enum", "*.json")))]
buggy_src = {}
sys.path.insert(0, HERE)
from tdaa import quixbugs as q                                      # noqa: E402
QUIX = os.environ.get("QUIXBUGS", "/home/claude/ext/QuixBugs")


def restrict(base, ids):
    keep = set(ids)
    return RunResult(tests=[t for t in base.tests if t.id in keep],
                     coverage={k: v for k, v in base.coverage.items() if k in keep})


def first_accepted(order, cands, idx, need_equivalent=False):
    """Primer candidato del orden que pasa las pruebas `idx` (y el oraculo si se pide). Devuelve (cand, validaciones)."""
    n = 0
    for c in order:
        n += 1
        rec = cands[c.index]
        if all(rec["vec"][i] == "1" for i in idx) and (not need_equivalent or rec["equivalent"]):
            return rec, n
    return None, n


summary = {"programs": [], "by_fraction": {}}
per_frac = {f: {"accepted": [], "wrong": [], "plaus": [], "plaus_wrong": [], "top1": [], "rank": []} for f in FRACS}
for b in bugs:
    name = b["bug"]
    src = q.buggy_source(QUIX, name)
    base = RunResult.from_json(b["base"])
    cands = b["candidates"]
    ids = b["tests"]
    failing = [i for i, t in enumerate(base.tests) if not t.ok]
    plaus = [c for c in cands if c["plausible"]]
    row = {"bug": name, "tests": len(ids), "failing": len(failing), "candidates": len(cands),
           "plausible": len(plaus), "plausible_correct": sum(c["equivalent"] for c in plaus),
           "equivalent_any": sum(c["equivalent"] for c in cands),
           "oracle_errors": sum(1 for c in cands if c["oracle_error"]),
           "incorrect": [{"desc": "L%d %s: %s" % (c["line"], c["op"], c["desc"]), "diverged": c["diverged"],
                          "compared": c["compared"], "counterexample": c["counterexample"]} for c in plaus if not c["equivalent"]]}
    # agente C3 sin y con oraculo, suite completa
    order = list(MutationProposer().propose(Observation(src, base)))
    acc, n = first_accepted(order, cands, range(len(ids)))
    acc_o, n_o = first_accepted(order, cands, range(len(ids)), need_equivalent=True)
    n_oracle = sum(1 for c in order[:n_o] if cands[c.index]["plausible"]) if acc_o else len(plaus)
    row.update({"c3_val": n if acc else None, "c3_correct": bool(acc and acc["equivalent"]),
                "c3o_val": n_o if acc_o else None, "c3o_oracle_calls": n_oracle})
    summary["programs"].append(row)
    # submuestreo de la suite
    rnd = random.Random(7)
    n_t = len(ids)
    for f in FRACS:
        k = 1 if f == 0.0 else max(1, math.ceil(f * n_t))
        acc_l, wrong_l, pl_l, pw_l, top1_l, rank_l = [], [], [], [], [], []
        draws = 1 if f == 1.0 else DRAWS
        for _ in range(draws):
            if f == 1.0:
                idx = list(range(n_t))
            else:
                while True:
                    idx = sorted(rnd.sample(range(n_t), k))
                    if any(i in failing for i in idx):
                        break
            sub = restrict(base, [ids[i] for i in idx])
            order = list(MutationProposer().propose(Observation(src, sub)))
            acc, _ = first_accepted(order, cands, idx)
            acc_l.append(acc is not None)
            wrong_l.append(acc is not None and not acc["equivalent"])
            ps = [c for c in cands if all(c["vec"][i] == "1" for i in idx)]
            pl_l.append(len(ps))
            pw_l.append(sum(not c["equivalent"] for c in ps))
            if b["faulty_lines"]:
                r = rank_lines(sub, b["lines"])
                best = min(r.index(l) + 1 for l in b["faulty_lines"] if l in r)
                rank_l.append(best)
                top1_l.append(best == 1)
        d = per_frac[f]
        d["accepted"].append(st.mean(acc_l))
        d["wrong"].append(st.mean(wrong_l))
        d["plaus"].append(st.mean(pl_l))
        d["plaus_wrong"].append(st.mean(pw_l))
        if rank_l:
            d["top1"].append(st.mean(top1_l))
            d["rank"].append(st.mean(rank_l))
    print("%-22s pruebas=%-3d cand=%-4d plausibles=%d correctos=%d | C3 val=%s correcto=%s | C3+oraculo val=%s llamadas=%d" % (
        name, n_t, len(cands), row["plausible"], row["plausible_correct"], row["c3_val"], row["c3_correct"],
        row["c3o_val"], row["c3o_oracle_calls"]), flush=True)

def boot(num, den=None, reps=5000, seed=11):
    """IC 95 % por bootstrap sobre programas: media(num)/media(den) o media(num)."""
    rnd = random.Random(seed); n = len(num); vals = []
    for _ in range(reps):
        idx = [rnd.randrange(n) for _ in range(n)]
        a = st.mean(num[i] for i in idx)
        if den is not None:
            b = st.mean(den[i] for i in idx)
            if b == 0:
                continue
            a = a / b
        vals.append(a)
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 3), round(vals[int(0.975 * len(vals)) - 1], 3)]


for f in FRACS:
    d = per_frac[f]
    summary["by_fraction"][str(f)] = {
        "wrong_given_accepted_ci": boot(d["wrong"], d["accepted"]), "top1_ci": boot(d["top1"]),
        "accepted_rate": round(st.mean(d["accepted"]), 3),            # probabilidad media de aceptar algun parche
        "wrong_rate": round(st.mean(d["wrong"]), 3),                  # probabilidad media de aceptar uno incorrecto
        "wrong_given_accepted": round(st.mean(d["wrong"]) / st.mean(d["accepted"]), 3),
        "mean_plausible": round(st.mean(d["plaus"]), 2),
        "mean_plausible_wrong": round(st.mean(d["plaus_wrong"]), 2),
        "top1": round(st.mean(d["top1"]), 3), "mean_rank": round(st.mean(d["rank"]), 2), "n_rank": len(d["rank"])}
P = summary["programs"]
summary["totals"] = {"programs": len(P), "candidates": sum(p["candidates"] for p in P),
                     "plausible": sum(p["plausible"] for p in P),
                     "plausible_correct": sum(p["plausible_correct"] for p in P),
                     "c3_correct": sum(p["c3_correct"] for p in P),
                     "c3o_fixed": sum(p["c3o_val"] is not None for p in P),
                     "oracle_calls": sum(p["c3o_oracle_calls"] for p in P),
                     "oracle_errors": sum(p["oracle_errors"] for p in P)}
json.dump(summary, open(os.path.join(RES, "enum_summary.json"), "w"), indent=1, ensure_ascii=False)
print(json.dumps({"by_fraction": summary["by_fraction"], "totals": summary["totals"]}, indent=1))

# ---------------- figura: sobreajuste segun el tamano de la suite ----------------
labels = ["1 prueba", "25 %", "50 %", "75 %", "100 %"]
xs = list(range(len(FRACS)))
B = summary["by_fraction"]
fig, ax = plt.subplots(figsize=(3.5, 2.4))
wr = [100 * B[str(f)]["wrong_given_accepted"] for f in FRACS]
lo = [100 * B[str(f)]["wrong_given_accepted_ci"][0] for f in FRACS]; hi = [100 * B[str(f)]["wrong_given_accepted_ci"][1] for f in FRACS]
ax.fill_between(xs, lo, hi, color=COL["C4"], alpha=0.15, lw=0)
ax.plot(xs, wr, color=COL["C4"], marker="o", lw=1.8, ms=5)
for x, y in zip(xs, wr):
    ax.annotate(("%.1f" % y).replace(".", ","), (x, y), textcoords="offset points", xytext=(7, 4), ha="left", fontsize=7)
ax.set_xticks(xs, labels)
ax.set_xlabel("Pruebas de la suite que ve el agente")
ax.set_ylabel("Parches aceptados incorrectos (%)", fontsize=8)
ax.set_ylim(0, max(hi) * 1.1 + 1)
fig.savefig(os.path.join(FIG, "fig7_sobreajuste.png"))
plt.close(fig)

fig, ax = plt.subplots(figsize=(3.5, 2.4))
t1 = [100 * B[str(f)]["top1"] for f in FRACS]
lo1 = [100 * B[str(f)]["top1_ci"][0] for f in FRACS]; hi1 = [100 * B[str(f)]["top1_ci"][1] for f in FRACS]
ax.fill_between(xs, lo1, hi1, color=COL["C3"], alpha=0.15, lw=0)
ax.plot(xs, t1, color=COL["C3"], marker="D", lw=1.8, ms=5)
for x, y in zip(xs, t1):
    ax.annotate(("%.1f" % y).replace(".", ","), (x, y), textcoords="offset points", xytext=(7, 4), ha="left", fontsize=7)
ax.set_xticks(xs, labels)
ax.set_xlabel("Pruebas de la suite que ve el agente")
ax.set_ylabel("Línea defectuosa en 1.er lugar (%)", fontsize=8)
ax.set_ylim(0, max(hi1) * 1.1 + 1)
fig.savefig(os.path.join(FIG, "fig8_localizacion_suite.png"))
plt.close(fig)
print("figuras listas (banda sombreada = IC 95 % bootstrap sobre programas)")
