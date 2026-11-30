"""Convierte la salida real de un comando en una imagen tipo terminal (para el articulo).

Uso: python experiments/capture.py SALIDA.png "titulo" -- comando args...
La imagen muestra exactamente el texto que el comando escribio; si es larga se
recorta por el medio y se indica cuantas lineas se omitieron.
"""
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
img = Image.new("RGB", (width, bar + lh * len(lines) + 2 * pad), "#1a1a19")
d = ImageDraw.Draw(img)
d.rectangle([0, 0, width, bar], fill="#383835")
for i, c in enumerate(("#e66767", "#eda100", "#1baf7a")):
    d.ellipse([18 + i * 30, 13, 36 + i * 30, 31], fill=c)
d.text((width / 2, bar / 2), title, font=font, fill="#c3c2b7", anchor="mm")
for i, l in enumerate(lines):
    color = "#f0efec"
    f = font
    if l.startswith("$ "):
        color, f = "#9ec5f4", bold
    elif "ACEPTADO" in l or l.startswith("RESULTADO") or " passed" in l:
        color, f = "#6fd3a7", bold
    elif l.startswith("[observar]") or l.startswith("[iterar]"):
        color = "#f2c14e"
    elif l.startswith("+") and not l.startswith("+++"):
        color = "#6fd3a7"
    elif l.startswith("-") and not l.startswith("---"):
        color = "#f08a8a"
    elif "omitidas" in l:
        color = "#8a897f"
    d.text((pad, bar + pad + i * lh), l, font=f, fill=color)
img.save(out)
print(out, img.size, "lineas:", len(lines))
