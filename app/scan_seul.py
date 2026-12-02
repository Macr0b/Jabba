"""Assemble les pages photographiées en un PDF de document (comme Adobe Scan) : JSON sur l'entrée, PDF sur la sortie.

Lancé sans aucun droit par services/papers_scan.py (bac à sable) : ce programme ne voit que ce qu'on lui
passe, n'ouvre aucun fichier et n'écrit que sur sa sortie.
Entrée : {"pages": [{"image": base64, "corners": [[x, y] ×4 en fraction (haut-gauche, haut-droite,
bas-droite, bas-gauche)], "rotate": 0|90|180|270, "filter": "color"|"gray"|"document"}]}.
Pour chaque page : redressée selon ses 4 coins (perspective), tournée, puis le filtre (« document » :
fond blanc, texte noir, comme une photocopie) ; le tout en PDF A4 à 200 points par pouce.
Mode « card » (carte d'identité, carte de visite) : les photos vont par deux, recto en haut et verso en
dessous, sur une même page A4, à la taille réelle d'une carte (85,6 mm de large), comme une photocopie.

Sommaire :
  main : lit la demande, écrit le PDF
  interne : _coefficients, _page, _document_filter, _cards
"""

import base64
import io
import json
import sys

from PIL import Image, ImageFilter, ImageMath, ImageOps

DPI = 200
MAX_SIDE = 2600


def _coefficients(target, source):
    """Les 8 coefficients de Image.PERSPECTIVE qui envoient le rectangle `target` sur le quadrilatère `source`."""
    rows, values = [], []
    for (x, y), (u, v) in zip(target, source):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        values += [u, v]
    size = 8  # élimination de Gauss, sans numpy
    matrix = [row + [value] for row, value in zip(rows, values)]
    for col in range(size):
        pivot = max(range(col, size), key=lambda r: abs(matrix[r][col]))
        matrix[col], matrix[pivot] = matrix[pivot], matrix[col]
        for row in range(size):
            if row != col and matrix[col][col]:
                factor = matrix[row][col] / matrix[col][col]
                matrix[row] = [a - factor * b for a, b in zip(matrix[row], matrix[col])]
    return [matrix[i][size] / matrix[i][i] for i in range(size)]


def _document_filter(image):
    """Fond blanc, texte noir : on retire l'ombre (fond estimé par un grand flou), puis on accentue."""
    gray = ImageOps.grayscale(image)
    background = gray.filter(ImageFilter.GaussianBlur(radius=max(gray.size) // 40 or 1))
    flat = ImageMath.lambda_eval(
        lambda args: args["convert"](args["min"](args["a"] * 255 / (args["b"] + 1), 255), "L"), a=gray, b=background
    )
    # Le papier (proche de 255 après division) devient blanc pur ; l'encre est foncée davantage.
    return flat.point(lambda value: 255 if value > 215 else int(value * value / 255))


def _page(page):
    image = Image.open(io.BytesIO(base64.b64decode(page["image"])))
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    width, height = image.size
    corners = [(x * width, y * height) for x, y in page.get("corners") or [[0, 0], [1, 0], [1, 1], [0, 1]]]
    out_w = int(max(abs(corners[1][0] - corners[0][0]), abs(corners[2][0] - corners[3][0])))
    out_h = int(max(abs(corners[3][1] - corners[0][1]), abs(corners[2][1] - corners[1][1])))
    out_w, out_h = max(out_w, 50), max(out_h, 50)
    target = [(0, 0), (out_w, 0), (out_w, out_h), (0, out_h)]
    image = image.transform((out_w, out_h), Image.PERSPECTIVE, _coefficients(target, corners), Image.BICUBIC)
    image = image.rotate(-int(page.get("rotate") or 0) % 360, expand=True)
    kind = page.get("filter") or "document"
    if kind == "document":
        return _document_filter(image)
    return ImageOps.grayscale(image) if kind == "gray" else image


A4 = (1654, 2339)  # 210 × 297 mm à 200 points par pouce
CARD_WIDTH = round(85.6 / 25.4 * DPI)  # la largeur d'une carte bancaire ou d'identité


def _cards(images):
    """Deux par deux sur une page A4 blanche : recto en haut, verso dessous, centrés, à la taille réelle."""
    sheets = []
    for start in range(0, len(images), 2):
        sheet = Image.new("RGB", A4, "white")
        top = 260
        for card in images[start : start + 2]:
            card = card.convert("RGB")
            width = CARD_WIDTH if card.width >= card.height else round(CARD_WIDTH * 0.63)
            card = card.resize((width, max(1, round(card.height * width / card.width))), Image.LANCZOS)
            sheet.paste(card, ((A4[0] - card.width) // 2, top))
            top += card.height + 160
        sheets.append(sheet)
    return sheets


def main():
    request = json.loads(sys.stdin.buffer.read())
    pages = [_page(page) for page in request["pages"][:50]]
    if request.get("mode") == "card":
        pages = _cards(pages)
    output = io.BytesIO()
    pages[0].save(output, "PDF", resolution=DPI, save_all=True, append_images=pages[1:])
    sys.stdout.buffer.write(output.getvalue())


if __name__ == "__main__":
    main()
