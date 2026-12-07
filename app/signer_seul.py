"""Pose du texte, des coches et une signature sur une page : JSON sur l'entrée, la page en PDF sur la sortie.

Lancé sans aucun droit par services/papers_sign.py (bac à sable), comme scan_seul.py : ne voit que ce
qu'on lui passe, n'ouvre aucun fichier et n'écrit que sur sa sortie.
Entrée : {"image": base64 (la page rendue en PNG), "dpi": 150, "items": [...]} ; positions et tailles en
fraction de la page (0 à 1, depuis le haut à gauche) :
  {"kind": "text", "x", "y", "size" (hauteur des lettres), "text"}
  {"kind": "check", "x", "y", "size"}
  {"kind": "signature", "x", "y", "width", "ratio" (largeur / hauteur), "strokes": [[[x, y], …], …] (0 à 1 dans son cadre)}
La page garde sa taille réelle (même résolution en entrée et en sortie).

Sommaire :
  main : lit la demande, écrit la page en PDF
  interne : INK, _text, _check, _signature
"""

import base64
import io
import json
import sys

from PIL import Image, ImageDraw, ImageFont

INK = (20, 32, 92)  # bleu stylo


def _text(draw, item, width, height):
    size = max(8, int(item["size"] * height))
    font = ImageFont.load_default(size=size)
    draw.text((item["x"] * width, item["y"] * height), item["text"], font=font, fill=INK)


def _check(draw, item, width, height):
    side = max(8, item["size"] * height)
    left, top = item["x"] * width, item["y"] * height
    points = [(left, top + side * 0.55), (left + side * 0.38, top + side * 0.9), (left + side, top + side * 0.1)]
    draw.line(points, fill=INK, width=max(2, int(side / 7)), joint="curve")


def _signature(draw, item, width, height):
    box_w = item["width"] * width
    box_h = box_w / max(0.2, item["ratio"])
    left, top = item["x"] * width, item["y"] * height
    thickness = max(2, int(box_w / 110))
    for stroke in item["strokes"]:
        points = [(left + x * box_w, top + y * box_h) for x, y in stroke]
        if len(points) == 1:
            points = points * 2
        draw.line(points, fill=INK, width=thickness, joint="curve")
        for x, y in (points[0], points[-1]):
            draw.ellipse([x - thickness / 2, y - thickness / 2, x + thickness / 2, y + thickness / 2], fill=INK)


def main():
    request = json.loads(sys.stdin.buffer.read())
    page = Image.open(io.BytesIO(base64.b64decode(request["image"]))).convert("RGB")
    draw = ImageDraw.Draw(page)
    painters = {"text": _text, "check": _check, "signature": _signature}
    for item in request["items"]:
        painters[item["kind"]](draw, item, *page.size)
    output = io.BytesIO()
    page.save(output, "PDF", resolution=request.get("dpi", 150))
    sys.stdout.buffer.write(output.getvalue())


if __name__ == "__main__":
    main()
