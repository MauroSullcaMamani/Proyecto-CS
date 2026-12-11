"""Figura para la presentacion: localizacion con desempate por orden del archivo y aleatorio."""
import json, os
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = json.load(open(os.path.join(ROOT, "results", "tiebreak_stats.json")))
L = d["localization"]
cats = ["Azar", "Traza de error\n(C1)", "Ochiai, orden\ndel archivo", "Ochiai,\ndesempate al azar"]
o = L["Ochiai + traza + visitas (C2, C3)"]; t = L["traza (C1)"]
top1 = [L["azar"]["top1"], t["random_tiebreak"]["top1"], o["source_order"]["top1"], o["random_tiebreak"]["top1"]]
top5 = [L["azar"]["top5"], t["random_tiebreak"]["top5"], o["source_order"]["top5"], o["random_tiebreak"]["top5"]]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})
fig, ax = plt.subplots(figsize=(4.6, 3.1), dpi=200)
x = range(len(cats)); w = 0.38
b1 = ax.bar([i - w / 2 for i in x], top1, w, color="#00629B", label="Línea defectuosa en 1.er lugar")
b2 = ax.bar([i + w / 2 for i in x], top5, w, color="#9DC3E0", label="Entre las 5 primeras")
for bars in (b1, b2):
    for r in bars:
        ax.text(r.get_x() + r.get_width() / 2, r.get_height() + 0.5, ("%.1f" % r.get_height()).replace(".", ",").replace(",0", ""), ha="center", va="bottom", fontsize=7)
ax.set_xticks(list(x)); ax.set_xticklabels(cats, fontsize=7.5)
ax.set_ylabel("Programas (de 36)"); ax.set_ylim(0, 38)
ax.spines[["top", "right"]].set_visible(False)
ax.legend(frameon=False, fontsize=7, loc="upper left")
fig.tight_layout(); fig.savefig(os.path.join(ROOT, "figures", "fig_localizacion_desempate.png"), facecolor="white")
print("ok")
