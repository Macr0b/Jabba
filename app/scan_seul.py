"""Assemble les pages photographiées en un PDF de document (comme une appli de scanner) : JSON sur l'entrée, PDF sur la sortie.

Lancé sans aucun droit par services/papers_scan.py (bac à sable) : ce programme ne voit que ce qu'on lui
passe, n'ouvre aucun fichier et n'écrit que sur sa sortie.
Entrée : {"pages": [{"image": base64, "corners": [[x, y] ×4 en fraction (haut-gauche, haut-droite,
bas-droite, bas-gauche)], "rotate": 0|90|180|270, "filter": "auto"|"document"|"gray"|"color",
"erase": [[x0, y0, x1, y1] en fraction de la page redressée : zones repeintes couleur papier (un doigt, une agrafe)]}]}
(avec "preview": true : l'aperçu de la première page en JPEG, au lieu du PDF).
Pour chaque page : redressée selon ses 4 coins (perspective), tournée, puis le filtre : « auto » (couleur
nette : ombre retirée, papier blanc, couleurs gardées), « document » (noir et blanc net), « gray »,
« color » (la photo telle quelle) ; le tout en PDF A4 à 200 points par pouce.
Mode « card » (carte d'identité, carte de visite) : les photos vont par deux, recto en haut et verso en
dessous, sur une même page A4, à la taille réelle d'une carte (85,6 mm de large), comme une photocopie.
Mode « book » (livre ouvert, cahier) : chaque photo donne deux pages, la gauche puis la droite.

Sommaire :
  main : lit la demande, écrit le PDF
  interne : _coefficients, _page, _filtered, _paper, _erase, _background, _flatten, _levels, _document_filter,
            _auto_filter, _cards, _halves
"""

import base64
import io
import json
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageMath, ImageOps

DPI = 200
MAX_SIDE = 2600
PREVIEW_SIDE = 1100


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


def _background(gray):
    """La feuille sans son encre : sur une image réduite, chaque point prend le plus clair de ses voisins
    (le texte disparaît), puis un flou ; c'est l'ombre et le dégradé de lumière à retirer."""
    small = gray.resize((max(1, gray.width // 8), max(1, gray.height // 8)), Image.BILINEAR)
    small = small.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(4))
    return small.resize(gray.size, Image.BILINEAR)


def _flatten(channel, background):
    """Le canal divisé par le fond : le papier devient blanc partout, même dans l'ombre du téléphone."""
    return ImageMath.lambda_eval(
        lambda args: args["convert"](args["min"](args["a"] * 255 / (args["b"] + 1), 255), "L"), a=channel, b=background
    )


def _levels(image, white=232):
    """Le papier (au-dessus de `white`) en blanc pur ; l'encre étirée jusqu'au noir, sans écraser les gris
    (les lettres gardent des bords doux : pas l'effet « photocopie baveuse »)."""
    histogram = ImageOps.grayscale(image).histogram()
    total, seen, black = sum(histogram), 0, 0
    for value, count in enumerate(histogram):  # le point noir : les 1 % les plus foncés
        seen += count
        if seen >= total * 0.01:
            black = min(value, white - 60)
            break
    scale = 255 / (white - black)
    curve = [
        0 if v <= black else 255 if v >= white else round(((v - black) * scale / 255) ** 1.15 * 255) for v in range(256)
    ]
    return image.point(curve * len(image.getbands()))


def _document_filter(image):
    """Noir et blanc net : ombre retirée, papier blanc, texte noir aux bords doux (comme les applis de scanner)."""
    gray = ImageOps.grayscale(image)
    return _levels(_flatten(gray, _background(gray)))


def _auto_filter(image):
    """Couleur nette (le réglage « auto » des applis de scanner) : même retrait de l'ombre, mais les couleurs restent
    (tampons, logos, surligneur)."""
    background = _background(ImageOps.grayscale(image))
    flat = Image.merge("RGB", [_flatten(channel, background) for channel in image.split()])
    return _levels(flat, white=238)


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
    return _erase(_filtered(image, page.get("filter") or "auto"), page.get("erase") or [])


def _filtered(image, kind):
    if kind == "document":
        return _document_filter(image)
    if kind == "auto":
        return _auto_filter(image)
    return ImageOps.grayscale(image) if kind == "gray" else image


def _paper(image):
    """La couleur du papier : le clair le plus courant (9 pixels sur 10 sont plus sombres ou égaux)."""
    small = image.copy()
    small.thumbnail((200, 200))
    colors = []
    for band in small.split():
        histogram, count, total = band.histogram(), 0, small.width * small.height
        level = next(v for v in range(256) if (count := count + histogram[v]) >= total * 0.9)
        colors.append(level)
    return tuple(colors) if len(colors) > 1 else colors[0]


def _erase(image, zones):
    """La gomme : chaque zone repeinte couleur papier."""
    if not zones:
        return image
    color, (width, height) = _paper(image), image.size
    paint = ImageDraw.Draw(image)
    for x0, y0, x1, y1 in zones[:30]:
        paint.rectangle(
            [min(x0, x1) * width, min(y0, y1) * height, max(x0, x1) * width, max(y0, y1) * height], fill=color
        )
    return image


def _halves(images):
    """Livre ouvert : chaque photo coupée au milieu, la page de gauche puis celle de droite."""
    result = []
    for image in images:
        middle = image.width // 2
        result += [image.crop((0, 0, middle, image.height)), image.crop((middle, 0, image.width, image.height))]
    return result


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
    if request.get("preview"):  # aperçu d'une page, tel qu'il sera dans le PDF, en JPEG léger
        page = _page(request["pages"][0])
        page.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE))
        page.convert("RGB").save(sys.stdout.buffer, "JPEG", quality=82)
        return
    pages = [_page(page) for page in request["pages"][:50]]
    if request.get("mode") == "card":
        pages = _cards(pages)
    elif request.get("mode") == "book":
        pages = _halves(pages)
    output = io.BytesIO()
    pages[0].save(output, "PDF", resolution=DPI, save_all=True, append_images=pages[1:])
    sys.stdout.buffer.write(output.getvalue())


if __name__ == "__main__":
    main()
