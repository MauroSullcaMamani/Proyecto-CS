"""Convierte la salida real de un comando en una imagen tipo terminal (para el articulo).

Uso: python experiments/capture.py SALIDA.png "titulo" -- comando args...
La imagen muestra exactamente el texto que el comando escribio; si es larga se
recorta por el medio y se indica cuantas lineas se omitieron.
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

out, title = sys.argv[1], sys.argv[2]
cmd = sys.argv[sys.argv.index("--") + 1:]
max_lines = 46
proc = subprocess.run(cmd, capture_output=True, text=True)
lines = (proc.stdout + proc.stderr).rstrip().splitlines()
if len(lines) > max_lines:
    # conserva el inicio, el final y las lineas donde el agente observa o itera (con algo de contexto)
    keep = set(range(8)) | set(range(len(lines) - 22, len(lines)))
    for i, l in enumerate(lines):
        if l.startswith("[observar]") or l.startswith("[iterar]"):
            keep |= {i - 2, i - 1, i, i + 1, i + 2}
    out_lines, prev = [], -1
    for i in sorted(k for k in keep if 0 <= k < len(lines)):
        if i - prev > 1:
            out_lines.append("    ... (%d lineas omitidas) ..." % (i - prev - 1))
        out_lines.append(lines[i])
        prev = i
    lines = out_lines
lines = ["$ " + " ".join(cmd)] + lines
font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 22)
bold = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 22)
cw, lh, pad, bar = font.getlength("M"), 30, 26, 44
width = int(max(len(l) for l in lines) * cw) + 2 * pad
LIGHT = os.environ.get("THEME") == "light"
C = ({"bg": "#FFFFFF", "bar": "#E5EFF5", "title": "#4A5568", "text": "#1B2A3A", "cmd": "#00629B", "ok": "#1A7F59",
      "obs": "#8A5A00", "add": "#1A7F59", "del": "#B4471B", "dim": "#8A8A85"} if LIGHT else
     {"bg": "#1a1a19", "bar": "#383835", "title": "#c3c2b7", "text": "#f0efec", "cmd": "#9ec5f4", "ok": "#6fd3a7",
      "obs": "#f2c14e", "add": "#6fd3a7", "del": "#f08a8a", "dim": "#8a897f"})
img = Image.new("RGB", (width, bar + lh * len(lines) + 2 * pad), C["bg"])
d = ImageDraw.Draw(img)
d.rectangle([0, 0, width, bar], fill=C["bar"])
for i, c in enumerate(("#e66767", "#eda100", "#1baf7a")):
    d.ellipse([18 + i * 30, 13, 36 + i * 30, 31], fill=c)
d.text((width / 2, bar / 2), title, font=font, fill=C["title"], anchor="mm")
for i, l in enumerate(lines):
    color = C["text"]
    f = font
    if l.startswith("$ "):
        color, f = C["cmd"], bold
    elif "ACEPTADO" in l or l.startswith("RESULTADO") or " passed" in l:
        color, f = C["ok"], bold
    elif l.startswith("[observar]") or l.startswith("[iterar]"):
        color = C["obs"]
    elif l.startswith("+") and not l.startswith("+++"):
        color = C["add"]
    elif l.startswith("-") and not l.startswith("---"):
        color = C["del"]
    elif "omitidas" in l:
        color = C["dim"]
    d.text((pad, bar + pad + i * lh), l, font=f, fill=color)
img.save(out)
print(out, img.size, "lineas:", len(lines))
