"""Papiers : scanner une pile de documents d'un coup, séparés par une page intercalaire (les « pages de
séparation » de Paperless-ngx, sans code-barres : une page imprimée en grosses lettres, que la lecture
reconnaît).

Tu imprimes la page intercalaire une fois, tu la glisses entre chaque document de la pile, tu scannes le
tout en un seul PDF : à la lecture, Jabba repère les pages intercalaires, fait un document de chaque
morceau entre elles (lu, deviné, rangé comme d'habitude), et met le gros scan à la corbeille.

Sommaire :
  MARKER
  separator_pdf()              : la page intercalaire à imprimer (PDF A4)
  separator_pages(text)        : les numéros des pages intercalaires dans le texte lu (pages séparées par \\f)
  split_at_separators(id, text, pages) : découpe si besoin ; vrai si le document a été remplacé par ses morceaux
  interne : _ranges, _font
"""

import io

from PIL import Image, ImageDraw, ImageFont

from services import papers, papers_match

MARKER = "SÉPARATEUR JABBA"
_KEY = papers_match.plain(MARKER).replace(" ", "")


def _font(size):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def separator_pdf():
    """Une page A4 (150 ppp) : le repère trois fois en très gros (lu même de travers ou pâle), et le mode d'emploi."""
    page = Image.new("L", (1240, 1754), 255)
    draw = ImageDraw.Draw(page)
    for top in (260, 760, 1260):
        draw.rectangle((90, top - 60, 1150, top + 190), outline=0, width=8)
        draw.text((620, top + 65), MARKER, fill=0, font=_font(96), anchor="mm")
    note = "Page intercalaire de Papiers (Jabba) : glisse-la entre deux documents, puis scanne toute la pile."
    draw.text((620, 1660), note, fill=0, font=_font(26), anchor="mm")
    output = io.BytesIO()
    page.save(output, "PDF", resolution=150)
    return output.getvalue()


def separator_pages(text):
    pages = str(text or "").split("\f")
    return [number for number, page in enumerate(pages, 1) if _KEY in papers_match.plain(page).replace(" ", "")]


def _ranges(separators, total):
    """Les morceaux entre les pages intercalaires (une page intercalaire en tête ou en double ne crée rien)."""
    ranges, start = [], 1
    for page in [*separators, total + 1]:
        if page - 1 >= start:
            ranges.append((start, page - 1))
        start = page + 1
    return ranges


def split_at_separators(document_id, text, total):
    from services import papers_pdf  # papers_pdf utilise papers, qui utilise ce module : import ici

    document = papers.document(document_id)
    separators = separator_pages(text)
    if not separators or not document["name"].lower().endswith(".pdf") or (total or 0) < 2:
        return False
    ranges = _ranges(separators, total)
    if ranges:
        count = len(ranges)
        papers_pdf.cut(document, ranges, document.get("by"), document.get("source", "upload"),
                       label=lambda index, start, end: f"{index} sur {count}")  # fmt: skip
    papers.delete(document_id)  # le gros scan : à la corbeille, ses morceaux sont là
    return True
