"""Agrega results/bugs/*.json, escribe results/summary.json y las figuras del articulo."""
import glob
import json
import os
import statistics as st
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES, FIG = os.path.join(ROOT, "results"), os.path.join(ROOT, "figures")
os.makedirs(FIG, exist_ok=True)
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#52514e", "axes.labelcolor": "#0b0b0b",
                     "xtick.color": "#52514e", "ytick.color": "#52514e", "axes.grid": True,
                     "grid.color": "#e6e5e0", "grid.linewidth": 0.6, "figure.dpi": 200, "savefig.bbox": "tight"})
COL = {"C0": "#52514e", "C1": "#eda100", "C2": "#1baf7a", "C3": "#2a78d6", "C4": "#eb6834"}
NAME = {"C0": "C0 ciego (solo pasa/falla)", "C1": "C1 + traza de error", "C2": "C2 + cobertura (Ochiai)",
        "C3": "C3 + clase de falla", "C4": "C4 + iteración (2 ediciones)"}
KEY = {"C1": "C1_traza_error", "C2": "C2_cobertura", "C3": "C3_completo", "C4": "C4_iterativo"}
BUDGETS = [5, 10, 25, 50, 100]

bugs = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(RES, "bugs", "*.json")))]
N = len(bugs)
seeds = len(bugs[0]["configs"]["C0_ciego"])


def val(b, c, s=None):
    d = b["configs"]["C0_ciego"][s] if c == "C0" else b["configs"][KEY[c]]
    return d["validations"] if d["fixed"] else None


def fixed_at(c, budget, s=None):
    return sum(1 for b in bugs if (v := val(b, c, s)) is not None and v <= budget)


summary = {"n_bugs": N, "n_seeds_blind": seeds, "configs": {}}
for c in ["C0", "C1", "C2", "C3", "C4"]:
    if c == "C0":
        fixed = [fixed_at(c, 10 ** 9, s) for s in range(seeds)]
        ident = [sum(1 for b in bugs if b["configs"]["C0_ciego"][s]["identical_to_reference"]) for s in range(seeds)]
        vals = [st.mean(val(b, c, s) for s in range(seeds)) for b in bugs if val(b, c, 0) is not None]
        at = {k: round(st.mean(fixed_at(c, k, s) for s in range(seeds)), 2) for k in BUDGETS}
        sd = {k: round(st.pstdev([fixed_at(c, k, s) for s in range(seeds)]), 2) for k in BUDGETS}
        summary["configs"][c] = {"fixed": round(st.mean(fixed), 2), "fixed_min": min(fixed), "fixed_max": max(fixed),
                                 "identical": round(st.mean(ident), 2), "identical_min": min(ident), "identical_max": max(ident),
                                 "mean_validations": round(st.mean(vals), 1), "median_validations": round(st.median(vals), 1),
                                 "fixed_at": at, "fixed_at_sd": sd}
    else:
        vals = [v for b in bugs if (v := val(b, c)) is not None]
        summary["configs"][c] = {"fixed": len(vals),
                                 "identical": sum(1 for b in bugs if b["configs"][KEY[c]]["identical_to_reference"]),
                                 "mean_validations": round(st.mean(vals), 1), "median_validations": st.median(vals),
                                 "fixed_at": {k: fixed_at(c, k) for k in BUDGETS}}
# misma base de comparacion: bugs que C3 arregla con una edicion
common = [b for b in bugs if val(b, "C3") is not None and all(val(b, "C0", s) is not None for s in range(seeds))]
summary["common_fixed"] = len(common)
summary["mean_validations_common"] = {c: round(st.mean((st.mean(val(b, "C0", s) for s in range(seeds)) if c == "C0" else val(b, c)) for b in common), 1)
                                      for c in ["C0", "C1", "C2", "C3"]}
summary["median_validations_common"] = {c: round(st.median((st.mean(val(b, "C0", s) for s in range(seeds)) if c == "C0" else val(b, c)) for b in common), 1)
                                        for c in ["C0", "C1", "C2", "C3"]}
wins = sum(1 for b in common if val(b, "C3") < st.mean(val(b, "C0", s) for s in range(seeds)))
summary["c3_beats_blind_on"] = wins
# localizacion
loc = [b for b in bugs if b.get("rank", {}).get("cobertura")]
summary["localization"] = {"n": len(loc), "n_insert_only": N - len(loc)}
for k in ("traza_error", "cobertura", "orden_fuente"):
    r = [b["rank"][k] for b in loc]
    summary["localization"][k] = {"top1": sum(x <= 1 for x in r), "top3": sum(x <= 3 for x in r),
                                  "top5": sum(x <= 5 for x in r), "mean_rank": round(st.mean(r), 2)}
exp = [(b["n_lines"] + 1) / 2 for b in loc]
summary["localization"]["azar"] = {"mean_rank": round(st.mean(exp), 2),
                                   **{"top%d" % k: round(sum(min(1, k / b["n_lines"]) for b in loc), 1) for k in (1, 3, 5)}}
ft = {}
for b in bugs:
    dom = max(b["failure_types"], key=b["failure_types"].get)
    ft[dom] = ft.get(dom, 0) + 1
summary["dominant_failure_type"] = ft
summary["space"] = {"mean_candidates": round(st.mean(b["n_candidates"] for b in bugs), 1),
                    "min_candidates": min(b["n_candidates"] for b in bugs), "max_candidates": max(b["n_candidates"] for b in bugs),
                    "total_candidates": sum(b["n_candidates"] for b in bugs),
                    "mean_loc": round(st.mean(b["loc"] for b in bugs), 1),
                    "total_tests": sum(b["n_tests"] for b in bugs),
                    "executions_single": sum(b["executions_single"] for b in bugs),
                    "executions_total": sum(b["executions_total"] for b in bugs),
                    "seconds_single": round(sum(b["seconds_single_edit_space"] for b in bugs)),
                    "seconds_depth2": round(sum(b["seconds_depth2"] for b in bugs))}
summary["per_bug"] = [{"bug": b["bug"], "loc": b["loc"], "tests": b["n_tests"], "failing": b["initial_failing"],
                       "falla": max(b["failure_types"], key=b["failure_types"].get), "cand": b["n_candidates"],
                       "C0": round(st.mean(val(b, "C0", s) for s in range(seeds)), 1) if val(b, "C0", 0) is not None else None,
                       "C1": val(b, "C1"), "C2": val(b, "C2"), "C3": val(b, "C3"), "C4": val(b, "C4"),
                       "patch": b["configs"]["C4_iterativo"]["patch_desc"],
                       "identical": b["configs"]["C4_iterativo"]["identical_to_reference"],
                       "depth": b["configs"]["C4_iterativo"]["depth"],
                       "rank_cov": b.get("rank", {}).get("cobertura"), "rank_tb": b.get("rank", {}).get("traza_error")} for b in bugs]
json.dump(summary, open(os.path.join(RES, "summary.json"), "w"), indent=1, ensure_ascii=False)
print(json.dumps({k: v for k, v in summary.items() if k != "per_bug"}, indent=1, ensure_ascii=False))

# ---------------- Fig. 2: arreglos acumulados vs presupuesto ----------------
xs = np.arange(1, 201)
fig, ax = plt.subplots(figsize=(3.5, 2.6))
c0 = np.array([[fixed_at("C0", x, s) for x in xs] for s in range(seeds)])
ax.fill_between(xs, c0.min(0), c0.max(0), color=COL["C0"], alpha=0.15, lw=0)
ax.plot(xs, c0.mean(0), color=COL["C0"], lw=1.6, ls=":", label=NAME["C0"])
for c, ls in (("C1", "-."), ("C2", "--"), ("C3", "-")):
    ax.plot(xs, [fixed_at(c, x) for x in xs], color=COL[c], lw=1.8 if c != "C4" else 1.2, ls=ls, label=NAME[c], drawstyle="steps-post")
ax.set_xscale("log")
ax.set_xticks([1, 2, 5, 10, 25, 50, 100, 200], labels=["1", "2", "5", "10", "25", "50", "100", "200"])
ax.set_xlabel("Presupuesto de validaciones por programa")
ax.set_ylabel("Programas reparados (de %d)" % N)
ax.legend(frameon=False, fontsize=6.5, loc="upper left", handlelength=2.6)
fig.savefig(os.path.join(FIG, "fig3_presupuesto.png"))
plt.close(fig)

# ---------------- Fig. 3: validaciones por programa, C0 vs C3 ----------------
rows = sorted(common, key=lambda b: st.mean(val(b, "C0", s) for s in range(seeds)))
fig, ax = plt.subplots(figsize=(3.5, 0.2 * len(rows) + 0.9))
y = np.arange(len(rows))
m0 = [st.mean(val(b, "C0", s) for s in range(seeds)) for b in rows]
m3 = [val(b, "C3") for b in rows]
for yi, a, b_ in zip(y, m0, m3):
    ax.plot([a, b_], [yi, yi], color="#c3c2b7", lw=1.2, zorder=1)
ax.scatter(m0, y, s=26, color=COL["C0"], marker="o", label="C0 ciego (media de %d semillas)" % seeds, zorder=2)
ax.scatter(m3, y, s=30, color=COL["C3"], marker="D", label="C3 guiado por ejecución", zorder=3)
ax.set_yticks(y, [b["bug"] for b in rows], fontsize=6.5)
ax.set_xscale("log")
ax.set_xticks([1, 2, 5, 10, 25, 50, 100, 200], labels=["1", "2", "5", "10", "25", "50", "100", "200"])
ax.set_xlabel("Validaciones hasta el primer parche aceptado")
ax.grid(axis="y", visible=False)
ax.legend(frameon=False, fontsize=6.5, loc="lower center", bbox_to_anchor=(0.4, 1.0), ncol=1)
fig.savefig(os.path.join(FIG, "fig4_por_programa.png"))
plt.close(fig)

# ---------------- Fig. 4: calidad de la localizacion ----------------
L = summary["localization"]
fig, ax = plt.subplots(figsize=(3.5, 2.3))
labels = ["Top-1", "Top-3", "Top-5"]
series = [("azar", "Azar (esperado)", COL["C0"], ""), ("traza_error", "Traza de error", COL["C1"], "//"),
          ("cobertura", "Ochiai + visitas (C2, C3)", COL["C3"], "")]
w = 0.26
for i, (k, lab, col, hatch) in enumerate(series):
    v = [L[k]["top1"], L[k]["top3"], L[k]["top5"]]
    bars = ax.bar(np.arange(3) + (i - 1) * w, v, w * 0.92, color=col, label=lab, hatch=hatch, edgecolor="white", linewidth=0.6)
    for bar, x in zip(bars, v):
        ax.text(bar.get_x() + bar.get_width() / 2, x + 0.4, ("%g" % x).replace(".", ","), ha="center", va="bottom", fontsize=6.5, color="#0b0b0b")
ax.set_xticks(np.arange(3), labels)
ax.set_ylabel("Programas (de %d con línea defectuosa)" % L["n"], fontsize=7.5)
ax.grid(axis="x", visible=False)
ax.legend(frameon=False, fontsize=6.5, loc="upper left")
ax.set_ylim(0, L["n"] * 1.12)
fig.savefig(os.path.join(FIG, "fig5_localizacion.png"))
plt.close(fig)

# ---------------- Fig. 5: desenlace por clase de falla ----------------
classes = sorted(ft, key=lambda k: -ft[k])
_enum = json.load(open(os.path.join(RES, "enum_summary.json")))
_overfit = {p["bug"] for p in _enum["programs"] if p["c3_val"] is not None and not p["c3_correct"]}
cat = {"identico": [], "equiv": [], "sobre": [], "sin": []}
for k in classes:
    bs = [b for b in bugs if max(b["failure_types"], key=b["failure_types"].get) == k]
    d = [b["configs"]["C4_iterativo"] for b in bs]
    cat["identico"].append(sum(x["identical_to_reference"] for x in d))
    cat["equiv"].append(sum(x["fixed"] and not x["identical_to_reference"] and b["bug"] not in _overfit for b, x in zip(bs, d)))
    cat["sobre"].append(sum(x["fixed"] and not x["identical_to_reference"] and b["bug"] in _overfit for b, x in zip(bs, d)))
    cat["sin"].append(sum(not x["fixed"] for x in d))
fig, ax = plt.subplots(figsize=(3.5, 2.2))
left = np.zeros(len(classes))
for k, lab, col, hatch in (("identico", "Correcto: idéntico a la referencia", COL["C3"], ""),
                           ("equiv", "Correcto: equivalente (400 entradas)", "#7fb0ea", ""),
                           ("sobre", "Sobreajuste: pasa la suite, es incorrecto", COL["C4"], "//"),
                           ("sin", "Sin parche", "#c3c2b7", "")):
    v = np.array(cat[k])
    ax.barh(np.arange(len(classes)), v, left=left, color=col, label=lab, hatch=hatch, edgecolor="white", linewidth=1.2, height=0.6)
    for yi, (x, l0) in enumerate(zip(v, left)):
        if x:
            ax.text(l0 + x / 2, yi, str(x), ha="center", va="center", fontsize=7, color="#0b0b0b" if k != "identico" else "white")
    left += v
ax.set_yticks(np.arange(len(classes)), classes, fontsize=7)
ax.invert_yaxis()
ax.set_xlabel("Programas")
ax.grid(axis="y", visible=False)
ax.legend(frameon=False, fontsize=6.5, loc="lower right")
fig.savefig(os.path.join(FIG, "fig2_desenlace.png"))
plt.close(fig)

# ---------------- Fig. 1: arquitectura ----------------
fig, ax = plt.subplots(figsize=(7.0, 3.0))
ax.axis("off"); ax.set_xlim(0, 100); ax.set_ylim(0, 46)


def box(x, y, w, h, title, sub, fc="#f4f3ef", ec="#52514e"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2", fc=fc, ec=ec, lw=0.9))
    ax.text(x + w / 2, y + h - 2.8, title, ha="center", va="center", fontsize=8, weight="bold", color="#0b0b0b")
    ax.text(x + w / 2, y + (h - 5) / 2, sub, ha="center", va="center", fontsize=6.3, color="#52514e", linespacing=1.35)


def arrow(p, q, rad=0.0, color="#0b0b0b", style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=9, lw=0.9, color=color, linestyle=ls,
                                 connectionstyle="arc3,rad=%s" % rad))


Y, H, W = 22, 14, 16.5
xs_ = [1, 21, 41, 61]
box(xs_[0], Y, W, H, "1. Observar", "ejecuta la suite\ncon traza de líneas", fc="#e3eefb")
box(xs_[1], Y, W, H, "2. Localizar", "Ochiai, traza de\nerror y visitas", fc="#e3eefb")
box(xs_[2], Y, W, H, "3. Proponer", "ediciones del AST\no parche de un LLM", fc="#e3eefb")
box(xs_[3], Y, W, H, "4. Validar", "suite completa y\noráculo (opcional)", fc="#e3eefb")
box(82, Y, 17, H, "Aceptar", "todas las\npruebas pasan", fc="#dff3ea", ec="#1baf7a")
for x in xs_[:3]:
    arrow((x + W + 0.6, Y + H / 2), (x + 19.6, Y + H / 2))
arrow((xs_[3] + W + 0.6, Y + H / 2), (81.6, Y + H / 2))
arrow((69, Y + H + 0.7), (49.5, Y + H + 0.7), rad=0.45)
ax.text(59.2, Y + H + 6.6, "5. Revertir y registrar el intento", ha="center", va="bottom", fontsize=6.5, color="#0b0b0b")
arrow((66, Y - 0.7), (9, Y - 0.7), rad=-0.22, color="#eb6834")
ax.text(47, Y - 9.3, "6. Mejora parcial: conservar la edición y volver a observar", ha="center", va="top",
        fontsize=6.5, color="#b8481f")
box(15, 0.8, 70, 8.2, "Sandbox de ejecución", "", fc="#f4f3ef")
ax.text(50, 3.2, "un proceso por ejecución · límites de memoria, CPU y tiempo · copia aislada del proyecto",
        ha="center", va="center", fontsize=6.0, color="#52514e")
arrow((74, Y - 0.7), (74, 9.6), color="#52514e", style="<|-|>", ls="--")
arrow((5, Y - 0.7), (14.5, 6), rad=0.25, color="#52514e", style="<|-|>", ls="--")
fig.savefig(os.path.join(FIG, "fig1_arquitectura.png"))
plt.close(fig)
print("figuras en", FIG)

# ---------------- Fig. 6: experimento de escala ----------------
scale = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(RES, "scale", "*.json")))]
if scale:
    fixable = [b for b in bugs if val(b, "C3") is not None]
    pts = {"C0": {1: st.mean(sum(1 for b in fixable if val(b, "C0", s) <= 200) for s in range(seeds))},
           "C1": {1: sum(1 for b in fixable if val(b, "C1") <= 200)}, "C3": {1: sum(1 for b in fixable if val(b, "C3") <= 200)}}
    lo, hi = {1: pts["C0"][1]}, {1: pts["C0"][1]}
    for k in sorted({r["k"] for r in scale}):
        rs = [r for r in scale if r["k"] == k]
        ns = len(rs[0]["configs"]["C0"])
        per_seed = [sum(r["configs"]["C0"][s]["fixed"] for r in rs) for s in range(ns)]
        pts["C0"][k + 1], lo[k + 1], hi[k + 1] = st.mean(per_seed), min(per_seed), max(per_seed)
        pts["C1"][k + 1] = sum(r["configs"]["C1"]["fixed"] for r in rs)
        pts["C3"][k + 1] = sum(r["configs"]["C3"]["fixed"] for r in rs)
    xs6 = sorted(pts["C0"])
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    ax.fill_between(xs6, [lo[x] for x in xs6], [hi[x] for x in xs6], color=COL["C0"], alpha=0.15, lw=0)
    for c, ls, mk, lab in (("C0", ":", "o", "C0 ciego (media de semillas)"), ("C3", "-", "D", "C3 guiado por ejecución")):
        ax.plot(xs6, [pts[c][x] for x in xs6], color=COL[c], ls=ls, marker=mk, ms=5, lw=1.8, label=lab)
    for c, dy in (("C0", -12), ("C3", 5)):
        for x in xs6[1:]:
            ax.annotate(("%.1f" % pts[c][x]).replace(".", ",") if c == "C0" else "%d" % pts[c][x], (x, pts[c][x]),
                        textcoords="offset points", xytext=(0, dy), ha="center", fontsize=6.5, color="#0b0b0b")
    shared = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(RES, "scale_shared", "*.json")))]
    if shared:
        xsh = 1 + st.median(r["helpers"] for r in shared)
        nsd = len(shared[0]["configs"]["C0"])
        y0 = st.mean(sum(r["configs"]["C0"][s]["fixed"] for r in shared) for s in range(nsd))
        y3 = sum(r["configs"]["C3"]["fixed"] for r in shared)
        ax.plot([xsh], [y3], ls="none", marker="D", ms=6, mfc="white", mec=COL["C3"], mew=1.6, label="C3, código compartido")
        ax.plot([xsh], [y0], ls="none", marker="o", ms=6, mfc="white", mec=COL["C0"], mew=1.6, label="C0, código compartido")
        ax.annotate("%d" % y3, (xsh, y3), textcoords="offset points", xytext=(0, -12), ha="center", fontsize=6.5)
        ax.annotate(("%.1f" % y0).replace(".", ","), (xsh, y0), textcoords="offset points", xytext=(0, 5), ha="center", fontsize=6.5)
    ax.set_yticks(range(0, len(fixable) + 1, 2))
    ax.set_xticks(sorted(set(xs6) | ({int(xsh)} if shared else set())))
    ax.set_xlim(0, xs6[-1] + 2)
    ax.set_ylim(0, len(fixable) + 1)
    ax.set_xlabel("Funciones en el módulo")
    ax.set_ylabel("Reparados con 200 validaciones (de %d)" % len(fixable), fontsize=7.5)
    ax.legend(frameon=False, fontsize=6.2, loc="upper center", bbox_to_anchor=(0.45, -0.28), ncol=2, columnspacing=1.0, handlelength=2.2)
    fig.savefig(os.path.join(FIG, "fig6_escala.png"))
    plt.close(fig)
    json.dump({"reparados": pts, "c0_min": lo, "c0_max": hi}, open(os.path.join(RES, "scale_summary.json"), "w"), indent=1)
