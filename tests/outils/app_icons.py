"""Fabrique les icônes des outils qui s'installent comme une appli à part (app/static/icone-<outil>-<taille>.png).

À relancer après avoir rendu un outil installable (app/interface_files.py, APPS) :
    python3 tests/outils/app_icons.py
Même style pour toutes : fond sombre, dessin clair, une touche turquoise. Un outil sans dessin à lui reçoit
son initiale ; test_app_icons vérifie qu'aucune ne manque.

Sommaire :
  DARK, LIGHT, MID, ACCENT, SIZES, SCALE
  draw_papiers, draw_videotheque, draw_atelier, draw_courses, draw_taches, draw_photos, draw_initial
  make(tool_id, name)   : écrit les trois tailles
  main()                : toutes les icônes manquantes (--toutes : les refait toutes)
"""

import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "..", "..", "app", "static")
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))

DARK, LIGHT, MID, ACCENT = (11, 21, 20), (236, 240, 238), (120, 135, 130), (62, 211, 180)
SIZES = (180, 192, 512)
SCALE = 4  # dessiné en grand puis réduit : des bords nets


def draw_atelier(d, u):
    """Un engrenage, l'axe en turquoise."""
    cx = cy = 256 * u
    for k in range(8):
        a = k * math.pi / 4
        points = []
        for da, r in ((-0.2, 150), (-0.13, 190), (0.13, 190), (0.2, 150)):
            points.append((cx + math.cos(a + da) * r * u, cy + math.sin(a + da) * r * u))
        d.polygon(points, fill=LIGHT)
    d.ellipse([cx - 155 * u, cy - 155 * u, cx + 155 * u, cy + 155 * u], fill=LIGHT)
    d.ellipse([cx - 70 * u, cy - 70 * u, cx + 70 * u, cy + 70 * u], fill=DARK)
    d.ellipse([cx - 38 * u, cy - 38 * u, cx + 38 * u, cy + 38 * u], fill=ACCENT)


def draw_courses(d, u):
    """Un panier, l'anse en turquoise."""
    d.arc([156 * u, 96 * u, 356 * u, 296 * u], 180, 360, fill=ACCENT, width=26 * u)
    d.rounded_rectangle([86 * u, 186 * u, 426 * u, 236 * u], 14 * u, fill=LIGHT)
    d.polygon([(110 * u, 226 * u), (402 * u, 226 * u), (366 * u, 420 * u), (146 * u, 420 * u)], fill=LIGHT)
    for x in (196, 256, 316):
        d.rounded_rectangle([(x - 10) * u, 262 * u, (x + 10) * u, 384 * u], 10 * u, fill=MID)


def draw_taches(d, u):
    """Une liste : trois cases cochées en turquoise, trois lignes."""
    for row, y in enumerate((150, 256, 362)):
        box = [96 * u, (y - 40) * u, 176 * u, (y + 40) * u]
        d.rounded_rectangle(box, 16 * u, outline=LIGHT, width=14 * u)
        if row < 2:
            d.line([(116 * u, y * u), (134 * u, (y + 20) * u), (166 * u, (y - 26) * u)], fill=ACCENT, width=18 * u)
        d.rounded_rectangle(
            [216 * u, (y - 14) * u, (416 - row * 50) * u, (y + 14) * u], 14 * u, fill=LIGHT if row == 2 else MID
        )


def draw_papiers(d, u):
    """Une feuille dans les coins de cadrage du scanner."""
    for x, y, sx, sy in ((96, 96, 1, 1), (416, 96, -1, 1), (96, 416, 1, -1), (416, 416, -1, -1)):
        d.line([(x * u, (y + 44 * sy) * u), (x * u, y * u), ((x + 44 * sx) * u, y * u)], fill=ACCENT, width=14 * u)
    d.polygon(
        [(166 * u, 126 * u), (316 * u, 126 * u), (366 * u, 176 * u), (366 * u, 400 * u), (166 * u, 400 * u)], fill=LIGHT
    )
    d.polygon([(316 * u, 126 * u), (366 * u, 176 * u), (316 * u, 176 * u)], fill=(190, 198, 194))
    for k, y in enumerate((206, 246, 286, 326, 366)):
        d.rounded_rectangle([196 * u, (y - 6) * u, (336 if k % 2 == 0 else 296) * u, (y + 6) * u], 6 * u, fill=MID)


def draw_videotheque(d, u):
    """Une pellicule, la lecture en turquoise."""
    d.rounded_rectangle([90 * u, 126 * u, 422 * u, 386 * u], 28 * u, fill=LIGHT)
    for x in range(126, 400, 64):
        for y in (146, 346):
            d.rounded_rectangle([x * u, y * u, (x + 34) * u, (y + 20) * u], 6 * u, fill=DARK)
    d.polygon([(226 * u, 196 * u), (226 * u, 316 * u), (326 * u, 256 * u)], fill=ACCENT)


def draw_photos(d, u):
    """Une photo : un cadre, des montagnes, le soleil en turquoise."""
    d.rounded_rectangle([86 * u, 126 * u, 426 * u, 386 * u], 30 * u, fill=LIGHT)
    d.rounded_rectangle([116 * u, 156 * u, 396 * u, 356 * u], 14 * u, fill=DARK)
    d.polygon(
        [(126 * u, 346 * u), (226 * u, 226 * u), (306 * u, 316 * u), (346 * u, 276 * u), (386 * u, 346 * u)], fill=MID
    )
    d.ellipse([316 * u, 176 * u, 366 * u, 226 * u], fill=ACCENT)


def draw_initial(d, u, name):
    """Pas de dessin à lui : son initiale, soulignée en turquoise."""
    font = ImageFont.load_default(size=260 * u)
    d.text((256 * u, 236 * u), name[:1].upper(), font=font, fill=LIGHT, anchor="mm")
    d.rounded_rectangle([196 * u, 380 * u, 316 * u, 404 * u], 12 * u, fill=ACCENT)


DRAWINGS = {
    "papiers": draw_papiers,
    "videotheque": draw_videotheque,
    "atelier": draw_atelier,
    "courses": draw_courses,
    "taches": draw_taches,
    "photos": draw_photos,
}


def make(tool_id, name):
    big = Image.new("RGB", (512 * SCALE, 512 * SCALE), DARK)
    d = ImageDraw.Draw(big)
    if tool_id in DRAWINGS:
        DRAWINGS[tool_id](d, SCALE)
    else:
        draw_initial(d, SCALE, name)
    for size in SIZES:
        big.resize((size, size), Image.LANCZOS).save(os.path.join(STATIC, f"icone-{tool_id}-{size}.png"), optimize=True)


def main():
    from interface_files import APPS

    everything = "--toutes" in sys.argv
    for tool_id, tool in APPS.items():
        missing = not all(os.path.exists(os.path.join(STATIC, f"icone-{tool_id}-{s}.png")) for s in SIZES)
        if everything or missing:
            make(tool_id, tool["name"])
            print("icône :", tool_id)


if __name__ == "__main__":
    main()
