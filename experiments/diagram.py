"""Diagrama de arquitectura y capturas de consola (texto real -> imagen)."""
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

HERE = Path(__file__).resolve().parent
FIG = HERE / "figures"
ROOT = HERE.parent
INK, MUTED, BLUE, PALE, ORANGE = "#1f1f1e", "#6b6a65", "#2a78d6", "#e8f1fd", "#fde9df"


def box(ax, x, y, w, h, title, lines=(), fc="white", ec=MUTED, tsize=8):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=fc, ec=ec, lw=0.9))
    ax.text(x + w / 2, y + h - 0.16, title, ha="center", va="top", fontsize=tsize,
            color=INK, fontweight="bold")
    for i, l in enumerate(lines):
        ax.text(x + w / 2, y + h - 0.44 - 0.22 * i, l, ha="center", va="top", fontsize=6.6, color=INK)


def arrow(ax, a, b, label=None, rad=0.0, dy=0.1, color=MUTED):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=9, lw=0.9, color=color,
                                 connectionstyle=f"arc3,rad={rad}"))
    if label:
        ax.text((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + dy, label, ha="center", va="bottom",
                fontsize=6.3, color=MUTED)


def architecture():
    plt.rcParams.update({"font.family": "DejaVu Serif"})
    fig, ax = plt.subplots(figsize=(7.1, 3.3))
    ax.set_xlim(0, 20); ax.set_ylim(0, 9); ax.axis("off")
    S = 5.4

    def card(x, y, w, h, title, lines=(), fc="white", ec=MUTED, ts=6.9):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                    fc=fc, ec=ec, lw=0.9))
        ax.text(x + w / 2, y + h - 0.3, title, ha="center", va="top", fontsize=ts,
                color=INK, fontweight="bold")
        for i, l in enumerate(lines):
            ax.text(x + w / 2, y + h - 0.95 - 0.52 * i, l, ha="center", va="top", fontsize=S, color=INK)

    card(0.1, 5.6, 3.3, 2.4, "Proyecto", ["código con el defecto", "suite de pruebas", "(oráculo)"])
    card(0.1, 1.0, 3.3, 2.4, "Salida", ["parche validado", "trayectoria (JSONL)"])
    ax.add_patch(FancyBboxPatch((4.1, 0.3), 9.6, 8.4, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc=PALE, ec=BLUE, lw=1.1))
    ax.text(8.9, 8.4, "Agente (bucle de control)", ha="center", va="top", fontsize=8.2,
            color=INK, fontweight="bold")
    w, h = 2.75, 1.7
    xs = [4.45, 7.52, 10.6]
    top, bot = 5.4, 1.5
    card(xs[0], top, w, h, "1. Observar", ["ejecuta la suite"])
    card(xs[1], top, w, h, "2. Localizar", ["prioridad por línea"])
    card(xs[2], top, w, h, "3. Proponer", ["siguiente parche"])
    card(xs[2], bot, w, h, "4. Validar", ["suite sobre el parche"])
    card(xs[1], bot, w, h, "5. Reflexionar", ["aceptar o revertir"])
    card(xs[0], bot, w, h, "Memoria", ["veredictos ya vistos"])
    arrow(ax, (xs[0] + w, top + h / 2), (xs[1], top + h / 2))
    arrow(ax, (xs[1] + w, top + h / 2), (xs[2], top + h / 2))
    arrow(ax, (xs[2] + w / 2, top), (xs[2] + w / 2, bot + h))
    arrow(ax, (xs[2], bot + h / 2), (xs[1] + w, bot + h / 2))
    arrow(ax, (xs[1] + w / 2, bot + h), (xs[2] + 0.5, top))
    ax.text(8.6, 4.3, "revierte y reintenta", ha="right", va="center", fontsize=S, color=MUTED)
    arrow(ax, (xs[1], bot + h / 2), (xs[0] + w, bot + h / 2))
    card(15.4, 4.6, 4.5, 4.1, "Sandbox", ["copia temporal del proyecto", "un proceso por parche (fork)",
         "sin red, límite de memoria", "tiempo máximo por prueba",
         "informe: veredicto, pila,", "cobertura"])
    card(15.4, 0.3, 4.5, 3.4, "Proponente", ["intercambiable", "reglas: 11 operadores de mutación",
         "LLM: API compatible con OpenAI", "ambos reciben la misma evidencia"],
         fc=ORANGE, ec="#eb6834")
    arrow(ax, (13.7, 7.4), (15.4, 7.4)); arrow(ax, (15.4, 6.2), (13.7, 6.2))
    ax.text(14.55, 7.55, "parche", ha="center", va="bottom", fontsize=S - 0.4, color=MUTED)
    ax.text(14.55, 6.05, "evidencia", ha="center", va="top", fontsize=S - 0.4, color=MUTED)
    arrow(ax, (13.7, 2.6), (15.4, 2.6)); arrow(ax, (15.4, 1.4), (13.7, 1.4))
    ax.text(14.55, 2.75, "prioridad", ha="center", va="bottom", fontsize=S - 0.4, color=MUTED)
    ax.text(14.55, 1.25, "candidato", ha="center", va="top", fontsize=S - 0.4, color=MUTED)
    arrow(ax, (3.4, 6.8), (4.1, 6.8)); arrow(ax, (4.1, 2.2), (3.4, 2.2))
    fig.savefig(FIG / "fig_arquitectura.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def console(name, command, text, width_in=7.1, fontsize=6.6):
    lines = f"$ {command}".split("\n") + text.rstrip("\n").split("\n")
    h = 0.135 * len(lines) + 0.45
    fig = plt.figure(figsize=(width_in, h))
    fig.patch.set_facecolor("#1b1d21")
    ax = fig.add_axes([0, 0, 1, 1]); ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 1 - 0.26 / h), 1, 0.26 / h, color="#2c2f36", transform=ax.transAxes))
    for i, c in enumerate(["#e0605a", "#e3b341", "#5fb760"]):
        ax.add_patch(plt.Circle((0.014 + i * 0.016, 1 - 0.13 / h), 0.0045, color=c,
                                transform=ax.transAxes))
    for i, l in enumerate(lines):
        color = "#d6d8dc"
        if l.startswith("$") or l.startswith("      --tests"):
            color = "#8fc3ff"
        elif "TODAS LAS PRUEBAS PASAN" in l or "REPARADO |" in l or " passed" in l or l.startswith("    +"):
            color = "#7fd98b"
        elif l.startswith("    -") and not l.startswith("    ---"):
            color = "#f08c82"
        fig.text(0.012, 1 - (0.36 + 0.135 * (i + 0.5)) / h, l, family="DejaVu Sans Mono",
                 fontsize=fontsize, color=color, va="center")
    fig.savefig(FIG / f"{name}.png", dpi=300, facecolor=fig.get_facecolor())
    plt.close(fig)


def run(args, cwd=ROOT):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True).stdout


if __name__ == "__main__":
    quix = sys.argv[1]
    architecture()
    base = ["--project", quix, "--target", "python_programs/breadth_first_search.py",
            "--tests", "python_testcases/test_breadth_first_search.py", "--seed", "4"]
    shown = "python -m tdaa repair --project QuixBugs --target python_programs/breadth_first_search.py \\\n" \
            "      --tests python_testcases/test_breadth_first_search.py"
    out = run([sys.executable, "-m", "tdaa", "repair", *base, "--level", "1"])
    (FIG / "captura_reparacion.txt").write_text(out)
    console("captura_reparacion", shown + " --level 1", out)
    out0 = run([sys.executable, "-m", "tdaa", "repair", *base, "--level", "0", "--quiet"])
    (FIG / "captura_binario.txt").write_text(out0)
    console("captura_binario", shown + " --level 0 --quiet", out0)
    tests = run([sys.executable, "-m", "pytest", "tests", "-v", "--no-header", "-p", "no:cacheprovider"])
    tests = "\n".join(l[:118] for l in tests.split("\n") if l.strip())
    (FIG / "captura_pruebas.txt").write_text(tests)
    console("captura_pruebas", "python -m pytest tests -v", tests)
