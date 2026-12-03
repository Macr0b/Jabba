"""Papiers : télécharger un document autrement que tel quel, comme les choix d'export des applis de scanner.

  - « light » : un PDF léger, pour un courriel (chaque page en image JPEG à 110 points par pouce) ;
  - « jpeg »  : les pages en images JPEG (une seule : le .jpg ; plusieurs : un .zip, page-1.jpg…).
Les pages sont dessinées par poppler (pdftoppm) dans le bac à sable, depuis le fichier sur l'entrée ;
une photo passe par sa version PDF (faite à la lecture), jamais ouverte directement ici.

Sommaire :
  FORMATS, MAX_PAGES
  convert(id, kind)     : (octets, nom de fichier, type) — ValueError si le format est inconnu
  interne : _page_jpegs, _light_pdf, _zip
"""

import io
import os
import zipfile

from PIL import Image

from services import papers, papers_ocr

FORMATS = ("light", "jpeg")
MAX_PAGES = 100
LIGHT_DPI = 110


def _page_jpegs(path, dpi, quality):
    """Chaque page en JPEG, dessinée par poppler dans le bac à sable (jamais une image d'ailleurs ouverte
    ici, dans l'appli)."""
    pages = min(papers_ocr._pdf_pages(path), MAX_PAGES)
    options = ["-r", str(dpi), "-jpeg", "-jpegopt", f"quality={quality}", "-singlefile"]
    return [
        papers_ocr._run(["pdftoppm", "-f", str(number), "-l", str(number), *options, "-"], path)
        for number in range(1, pages + 1)
    ]


def _light_pdf(images):
    pages = [Image.open(io.BytesIO(image)).convert("RGB") for image in images]
    output = io.BytesIO()
    pages[0].save(output, "PDF", resolution=LIGHT_DPI, save_all=True, append_images=pages[1:])
    return output.getvalue()


def _zip(images, base):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_STORED) as archive:
        for number, image in enumerate(images, 1):
            archive.writestr(f"{base}-{number}.jpg", image)
    return output.getvalue()


def convert(document_id, kind):
    if kind not in FORMATS:
        raise ValueError("Format inconnu.")
    original = papers.real_path(document_id)
    base = os.path.splitext(os.path.basename(original))[0]
    if kind == "jpeg" and original.lower().endswith((".jpg", ".jpeg")):
        with open(original, "rb") as file:
            return file.read(), f"{base}.jpg", "image/jpeg"  # déjà une image JPEG : telle quelle
    # Une photo (PNG, TIFF) : sa version PDF, faite à la lecture, sert de source.
    path = original if original.lower().endswith(".pdf") else papers.archive_path(document_id)
    if kind == "light":
        return _light_pdf(_page_jpegs(path, LIGHT_DPI, 60)), f"{base} (léger).pdf", "application/pdf"
    images = _page_jpegs(path, 150, 85)
    if len(images) == 1:
        return images[0], f"{base}.jpg", "image/jpeg"
    return _zip(images, base), f"{base} (images).zip", "application/zip"
