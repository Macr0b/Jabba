"""Notes de frais : la fiche en PDF, écrite à la main (aucune bibliothèque de plus), au style du modèle.

A4 paysage, Helvetica (police de base des PDF, codage WinAnsi : rien à embarquer), bleu foncé #1F4E79 et
bleu clair #D6E4F0. Le titre, l'en-tête (Nom / Prénom, Période, Objet), le tableau (en-tête répété sur
chaque page), la ligne TOTAL et « TOTAL GÉNÉRAL » (le montant en jaune), le bloc L'employé / Le gérant
avec la signature dessinée en tracés, et la mention des justificatifs. Deux fiches : les achats (avec TVA)
et les frais kilométriques (sans TVA), seules ou à la suite dans un même PDF.

Sommaire :
  purchases(sheet)          : la fiche d'achats (octets PDF)
  mileage(sheet)            : la fiche des frais kilométriques (octets PDF)
  both(purchase_sheet, mileage_sheet) : les deux à la suite, avec « Total à rembourser » (octets PDF)
  money(value)              : « 1 234,56 € »
  text_width(text, size, bold) : la largeur d'un texte en points (tables des largeurs de Helvetica)
  wrap(text, width, size, bold) : le texte coupé en lignes qui tiennent dans `width`
  interne : WIDTHS, BOLD_WIDTHS, SPECIAL, _char_width, _encode, Canvas, _header_block, _table_head, _rows,
            _total_row, _signatures, _footer, _sheet, _purchase_row, _mileage_row, _signature_paths
"""

import unicodedata
import zlib

DARK, LIGHT, YELLOW, GRAY = (0.122, 0.306, 0.475), (0.839, 0.894, 0.941), (1.0, 0.8, 0.0), (0.45, 0.45, 0.45)
WHITE, BLACK, RULE = (1, 1, 1), (0, 0, 0), (0.85, 0.87, 0.9)
PAGE_W, PAGE_H, MARGIN = 842, 595, 36
NOTE = (
    "Joindre impérativement les justificatifs originaux. Délai de soumission : 30 jours après la date du dernier frais."
)

# Largeurs (en millièmes de corps) des caractères 32 à 126 : Helvetica, puis Helvetica-Bold.
WIDTHS = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
    556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
    556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
    556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
    500, 500, 500, 334, 260, 334, 584,
]  # fmt: skip
BOLD_WIDTHS = [
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
    556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722,
    611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556,
    611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778,
    556, 556, 500, 389, 280, 389, 584,
]  # fmt: skip
SPECIAL = {"€": 556, "«": 556, "»": 556, "°": 400, "’": 222, "–": 556, "—": 1000, "…": 1000, "œ": 944, "Œ": 1000,
           "æ": 889, "ß": 611, "×": 584, "·": 278, " ": 278, " ": 278}  # fmt: skip


def _char_width(char, bold):
    table = BOLD_WIDTHS if bold else WIDTHS
    if " " <= char <= "~":
        return table[ord(char) - 32]
    if char in SPECIAL:
        return SPECIAL[char]
    base = unicodedata.normalize("NFD", char)[0]  # é, à, ç… ont la largeur de leur lettre
    return table[ord(base) - 32] if " " <= base <= "~" else 556


def text_width(text, size, bold=False):
    return sum(_char_width(char, bold) for char in str(text)) * size / 1000


def wrap(text, width, size, bold=False):
    lines = []
    for paragraph in str(text or "").split("\n"):
        line = ""
        for word in paragraph.split(" "):
            while text_width(word, size, bold) > width and len(word) > 1:  # un mot plus long que la case
                cut = len(word)
                while cut > 1 and text_width(word[:cut], size, bold) > width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}" if line else word
            if text_width(candidate, size, bold) <= width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def money(value):
    whole, cents = f"{abs(value):.2f}".split(".")
    groups = f"{int(whole):,}".replace(",", " ")
    return f"{'-' if value < 0 else ''}{groups},{cents} €"


def _encode(text):
    """Le texte en WinAnsi, les caractères spéciaux du PDF protégés ; ce qui ne s'y écrit pas devient « ? »."""
    text = str(text).replace(" ", " ")
    data = text.encode("cp1252", "replace")
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


class Canvas:
    """Des pages de dessin (rectangles, textes, traits) ; `pdf()` assemble le fichier."""

    FONTS = {"regular": "F1", "bold": "F2", "italic": "F3"}

    def __init__(self):
        self.pages = []
        self.new_page()

    def new_page(self):
        self.pages.append(bytearray())
        self.y = PAGE_H - MARGIN

    def _add(self, command):
        self.pages[-1] += command.encode("latin-1") + b"\n"

    def rect(self, x, y, width, height, fill=None, stroke=None):
        parts = []
        if fill:
            parts.append("%.3f %.3f %.3f rg" % fill)
        if stroke:
            parts.append("%.3f %.3f %.3f RG 0.6 w" % stroke)
        operator = "B" if fill and stroke else ("f" if fill else "S")
        self._add(" ".join(parts) + f" {x:.2f} {y:.2f} {width:.2f} {height:.2f} re {operator}")

    def text(self, x, y, value, size=9, style="regular", color=BLACK, align="left", width=0):
        bold = style == "bold"
        if align == "right":
            x += width - text_width(value, size, bold)
        elif align == "center":
            x += (width - text_width(value, size, bold)) / 2
        self.pages[-1] += (
            ("BT %.3f %.3f %.3f rg /%s %.1f Tf %.2f %.2f Td (" % (*color, self.FONTS[style], size, x, y)).encode()
            + _encode(value)
            + b") Tj ET\n"
        )

    def path(self, points, width=0.8, color=BLACK):
        if len(points) < 2:
            return
        moves = " ".join(f"{x:.2f} {y:.2f} {'m' if i == 0 else 'l'}" for i, (x, y) in enumerate(points))
        self._add("%.3f %.3f %.3f RG %.2f w 1 J 1 j %s S" % (*color, width, moves))

    def pdf(self):
        objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None]
        fonts = []
        for name in ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique"):
            objects.append(f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>".encode())
            fonts.append(len(objects))
        resources = "<< /Font << /F1 %d 0 R /F2 %d 0 R /F3 %d 0 R >> >>" % tuple(fonts)
        kids = []
        for content in self.pages:
            packed = zlib.compress(bytes(content))
            objects.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(packed) + packed + b"\nendstream")
            objects.append(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Resources {resources} "
                f"/Contents {len(objects)} 0 R >>".encode()
            )
            kids.append(len(objects))
        objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
        out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for number, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
        start = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
        return bytes(out)


# ---------------------------------------------------------------- les morceaux de la fiche
def _header_block(canvas, sheet, extra=()):
    """Le titre, puis Nom / Prénom, Période, Objet (et les lignes en plus des frais kilométriques)."""
    canvas.text(MARGIN, canvas.y - 18, sheet.get("title") or "FICHE DE REMBOURSEMENT DE FRAIS", 18, "bold", DARK)
    canvas.y -= 46
    rows = [
        [("Nom / Prénom :", sheet.get("name", "")), ("Période :", sheet.get("period", ""))],
        [("Objet :", sheet.get("object", ""))],
        *extra,
    ]
    width = PAGE_W - 2 * MARGIN
    for row in rows:
        canvas.y -= 20
        cell = width / len(row)
        for index, (label, value) in enumerate(row):
            x = MARGIN + index * cell
            canvas.rect(x, canvas.y, 112, 20, fill=LIGHT, stroke=RULE)
            canvas.rect(x + 112, canvas.y, cell - 112, 20, stroke=RULE)
            canvas.text(x + 5, canvas.y + 6.5, label, 9.5, "bold", DARK)
            canvas.text(x + 117, canvas.y + 6.5, wrap(value, cell - 122, 9.5)[0], 9.5)
    canvas.y -= 14


def _table_head(canvas, columns):
    canvas.y -= 20
    x = MARGIN
    for title, width, _ in columns:
        canvas.rect(x, canvas.y, width, 20, fill=DARK)
        canvas.text(x + 5, canvas.y + 6.5, title, 9.5, "bold", WHITE)
        x += width


def _rows(canvas, columns, rows, sheet):
    """Les lignes du tableau ; une nouvelle page (en-tête répété) quand la suivante ne tient plus."""
    for row in rows:
        height = max(len(cell["lines"]) * 11 for cell in row) + 12
        if canvas.y - height < MARGIN + 30:
            canvas.new_page()
            canvas.text(MARGIN, canvas.y - 12, f"{sheet.get('title') or 'FICHE DE REMBOURSEMENT DE FRAIS'} (suite)", 11, "bold", DARK)  # fmt: skip
            canvas.y -= 20
            _table_head(canvas, columns)
        canvas.y -= height
        x = MARGIN
        for (_, width, align), cell in zip(columns, row):
            canvas.rect(x, canvas.y, width, height, stroke=RULE)
            top = canvas.y + height - 6 - 8.5
            start = top - (height - 12 - len(cell["lines"]) * 11) / 2 if cell.get("middle") else top
            for index, line in enumerate(cell["lines"]):
                canvas.text(x + 5, start - index * 11, line, cell.get("size", 8.5), width=width - 10, align=align)
            x += width


def _total_row(canvas, columns, cells, label, grand_label, grand_value):
    """La ligne TOTAL (bleu foncé), les totaux en bleu clair, puis TOTAL GÉNÉRAL avec le montant en jaune."""
    if canvas.y - 26 < MARGIN + 30:
        canvas.new_page()
    canvas.y -= 26
    x = MARGIN
    for index, (_, width, align) in enumerate(columns):
        value = cells[index]
        if value in ("LABEL", "SPAN"):  # « SPAN » : la case TOTAL continue sur cette colonne
            canvas.rect(x, canvas.y, width, 26, fill=DARK)
            if value == "LABEL":
                canvas.text(x + 5, canvas.y + 9, label, 10.5, "bold", WHITE)
        elif value == "GRAND":
            canvas.rect(x, canvas.y, width, 26, fill=DARK)
            canvas.text(x + 5, canvas.y + 8.5, grand_label, 12, "bold", WHITE)
            offset = text_width(grand_label + " ", 12, True)
            canvas.text(x + 5 + offset, canvas.y + 8.5, grand_value, 12, "bold", YELLOW)
        else:
            canvas.rect(x, canvas.y, width, 26, fill=LIGHT)
            if value:
                canvas.text(x + 5, canvas.y + 9, value, 10, "bold", DARK, align=align, width=width - 10)
        x += width
    canvas.y -= 14


def _signature_paths(canvas, signature, x, y, width, height):
    """La signature gardée (tracés de 0 à 1 dans son cadre, y vers le bas) dessinée dans la case."""
    ratio = float(signature.get("ratio") or 3)
    box_w = min(width, height * ratio)
    box_h = box_w / ratio
    for stroke in signature.get("strokes") or []:
        canvas.path([(x + px * box_w, y + box_h - py * box_h) for px, py in stroke], 1.0, DARK)


def _signatures(canvas, sheet):
    if canvas.y - 110 < MARGIN:
        canvas.new_page()
    half = (PAGE_W - 2 * MARGIN) / 2
    canvas.y -= 20
    for index, title in enumerate(("L'employé", "Le gérant")):
        canvas.rect(MARGIN + index * half, canvas.y, half, 20, fill=LIGHT)
        canvas.text(MARGIN + index * half + 5, canvas.y + 6.5, title, 9.5, "bold", DARK)
    canvas.y -= 88
    people = ((sheet.get("name", ""), sheet.get("date", "")), (sheet.get("manager", ""), sheet.get("date", "")))
    for index, (name, day) in enumerate(people):
        x = MARGIN + index * half
        canvas.rect(x, canvas.y, half, 88, stroke=RULE)
        canvas.text(x + 5, canvas.y + 72, f"Nom : {name}", 9.5)
        canvas.text(x + 5, canvas.y + 56, f"Date : {day}", 9.5)
        canvas.text(x + 5, canvas.y + 40, "Signature :", 9.5)
    if sheet.get("signature"):
        _signature_paths(canvas, sheet["signature"], MARGIN + 70, canvas.y + 4, half - 90, 40)
    canvas.text(MARGIN + 12, canvas.y - 12, NOTE, 8, "italic", GRAY)
    canvas.y -= 20


def _footer(canvas):
    if len(canvas.pages) < 2:
        return
    total = len(canvas.pages)
    for number in range(total):
        content = canvas.pages[number]
        label = f"Page {number + 1} / {total}"
        x = PAGE_W - MARGIN - text_width(label, 8)
        content += b"BT 0.45 0.45 0.45 rg /F1 8 Tf %.2f 20 Td (" % x + _encode(label) + b") Tj ET\n"


# ---------------------------------------------------------------- les deux fiches
PURCHASE_COLUMNS = [
    ("Date", 62, "left"),
    ("Description / Objet", 230, "left"),
    ("Coût HT", 72, "right"),
    ("TVA", 56, "right"),
    ("Coût TVA", 72, "right"),
    ("Justificatif / Observations", 278, "left"),
]
MILEAGE_COLUMNS = [
    ("Date", 62, "left"),
    ("Trajet", 300, "left"),
    ("Motif", 222, "left"),
    ("Km", 72, "right"),
    ("Montant", 114, "right"),
]


def _purchase_row(invoice):
    """Une facture : sa date, un sous-article par article (désignation, HT, taux, TVA), son justificatif."""
    labels, hts, rates, vats = [], [], [], []
    for line in invoice["lines"]:
        label = wrap(line["label"], 220, 8.5)
        labels += label
        padding = [""] * (len(label) - 1)
        hts += [money(line["ht"]), *padding]
        rates += [f"{line['rate']:g} %".replace(".", ","), *padding]
        vats += [money(line["tva"]), *padding]
    proof = f"Facture {invoice.get('vendor', '')} N° {invoice.get('number', '')}".replace("  ", " ")
    day = invoice.get("date", "")
    day = f"{day[8:10]}/{day[5:7]}" if len(day) == 10 else day
    return [
        {"lines": [day], "middle": True},
        {"lines": labels},
        {"lines": hts},
        {"lines": rates},
        {"lines": vats},
        {"lines": wrap(proof, 268, 8.5), "middle": True},
    ]


def _mileage_row(trip):
    route = f"{trip['start']} – {trip['end']}" + (" (aller-retour)" if trip.get("round_trip") else "")
    day = trip.get("date", "")
    day = f"{day[8:10]}/{day[5:7]}" if len(day) == 10 else day
    km = f"{trip['km']:g}".replace(".", ",")
    return [
        {"lines": [day]},
        {"lines": wrap(route, 290, 8.5)},
        {"lines": wrap(trip.get("reason", ""), 212, 8.5)},
        {"lines": [km]},
        {"lines": [money(trip["amount"])]},
    ]


def _sheet(canvas, sheet, kind, closing=None, sign=True):
    """Une fiche sur le canevas : en-tête, tableau, totaux ; `closing` (le total à rembourser) avant les signatures."""
    if kind == "purchases":
        columns, rows = PURCHASE_COLUMNS, [_purchase_row(invoice) for invoice in sheet["invoices"]]
        ht = sum(line["ht"] for invoice in sheet["invoices"] for line in invoice["lines"])
        tva = sum(line["tva"] for invoice in sheet["invoices"] for line in invoice["lines"])
        _header_block(canvas, sheet)
        _table_head(canvas, columns)
        _rows(canvas, columns, rows, sheet)
        _total_row(canvas, columns, ["LABEL", "SPAN", money(ht), "", money(tva), "GRAND"], "TOTAL",
                   "TOTAL GÉNÉRAL :", money(ht + tva))  # fmt: skip
    else:
        columns, rows = MILEAGE_COLUMNS, [_mileage_row(trip) for trip in sheet["trips"]]
        extra = [[("Véhicule :", sheet.get("vehicle", "")), ("Barème :", sheet.get("scale", ""))]]
        sheet = {"title": "FICHE DE FRAIS KILOMÉTRIQUES", **sheet}
        _header_block(canvas, sheet, extra)
        _table_head(canvas, columns)
        _rows(canvas, columns, rows, sheet)
        km = f"{sum(trip['km'] for trip in sheet['trips']):g} km".replace(".", ",")
        total = sum(trip["amount"] for trip in sheet["trips"])
        _total_row(canvas, columns, ["LABEL", "SPAN", "", km, "GRAND"], "TOTAL", "TOTAL :", money(total))
    if closing:
        _total_row(canvas, [("", PAGE_W - 2 * MARGIN, "left")], ["GRAND"], "", closing[0], closing[1])
    if sign:
        _signatures(canvas, sheet)


def purchases(sheet):
    canvas = Canvas()
    _sheet(canvas, sheet, "purchases")
    _footer(canvas)
    return canvas.pdf()


def mileage(sheet):
    canvas = Canvas()
    _sheet(canvas, sheet, "mileage")
    _footer(canvas)
    return canvas.pdf()


def both(purchase_sheet, mileage_sheet):
    """Les achats puis les kilomètres, et sur la dernière fiche le total des deux à rembourser."""
    canvas = Canvas()
    _sheet(canvas, purchase_sheet, "purchases", sign=False)
    canvas.new_page()
    goods = sum(line["ht"] + line["tva"] for invoice in purchase_sheet["invoices"] for line in invoice["lines"])
    km = sum(trip["amount"] for trip in mileage_sheet["trips"])
    _sheet(canvas, mileage_sheet, "mileage", ("TOTAL À REMBOURSER (achats + kilomètres) :", money(goods + km)))
    _footer(canvas)
    return canvas.pdf()
