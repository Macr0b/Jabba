"""Prépare une photo pour un tirage : image sur l'entrée standard, JPEG sur la sortie.

Lancé par services/sandbox.py (print_frame), sans aucun droit : ce programme ne voit que l'image qu'on lui
passe, n'ouvre aucun fichier et n'écrit que sur sa sortie. L'image est remise droite (orientation de
l'appareil), puis recadrée au format du tirage (rapport long/court, dans le sens de la photo), autour du point
choisi (x, y de 0 à 1). Rapport 0 : pas de recadrage, juste un JPEG.

Sommaire :
  main : lit l'image, la recadre, écrit le JPEG
  frame(width, height, ratio, x, y) : la zone gardée (gauche, haut, droite, bas)
"""

import io
import sys

from PIL import Image, ImageOps


def frame(width, height, ratio, x, y):
    if ratio <= 0:
        return 0, 0, width, height
    wanted = ratio if width >= height else 1 / ratio  # largeur / hauteur voulue
    if width / height > wanted:
        keep_w, keep_h = round(height * wanted), height
    else:
        keep_w, keep_h = width, round(width / wanted)
    left = min(max(round(x * width - keep_w / 2), 0), width - keep_w)
    top = min(max(round(y * height - keep_h / 2), 0), height - keep_h)
    return left, top, left + keep_w, top + keep_h


def main():
    ratio, x, y = (float(value) for value in sys.argv[1:4])
    with Image.open(io.BytesIO(sys.stdin.buffer.read())) as image:
        image = ImageOps.exif_transpose(image)
        image = image.crop(frame(image.width, image.height, ratio, x, y))
        output = io.BytesIO()
        image.convert("RGB").save(output, "JPEG", quality=92)
    sys.stdout.buffer.write(output.getvalue())


if __name__ == "__main__":
    main()
