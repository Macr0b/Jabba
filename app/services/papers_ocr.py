"""Papiers : lire le texte d'un document (PDF ou photo), son nombre de pages, et faire son aperçu.

Comme Paperless-ngx : le texte d'un PDF qui en a (pdftotext) ; sinon, une page après l'autre en image
(pdftoppm) puis lue par la reconnaissance de caractères (tesseract, français et anglais). Une photo
(JPEG, PNG, TIFF) passe directement par tesseract.
Tout tourne dans le bac à sable (services/sandbox.py) : sous « nobody », sans droits, sans accès aux
fichiers ; le document lui est donné sur l'entrée standard, déjà ouvert par l'appli. Un fichier piégé
ne peut rien faire. 1 Go de mémoire et un temps limité par programme.

Sommaire :
  KINDS                    : extension → "pdf" ou "image"
  read(path)               : {"text", "pages", "ocr"} (ocr : vrai si le texte vient de la reconnaissance)
  thumbnail(path)          : JPEG de la première page (ou de la photo), ~400 px
  interne : MAX_OCR_PAGES, _run, _pdf_pages, _ocr_page, _limit
"""

import os
import re
import resource

from services import sandbox

KINDS = {".pdf": "pdf", ".jpg": "image", ".jpeg": "image", ".png": "image", ".tif": "image", ".tiff": "image"}
MAX_OCR_PAGES = 20
MEMORY = 1024**3
LANGUAGES = "fra+eng"


def _limit():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


def _run(command, path=None, data=None, timeout=120):
    """Un programme sans droits, le document (ou `data`) sur son entrée : sa sortie, en octets.
    Un seul fil de calcul (OMP_THREAD_LIMIT) : le serveur reste fluide pendant une lecture."""
    options = {
        "capture_output": True,
        "timeout": timeout,
        "preexec_fn": _limit,
        "env": {**os.environ, "OMP_THREAD_LIMIT": "1"},
    }
    if data is not None:
        done = sandbox.run(command, input=data, **options)
    else:
        with open(path, "rb") as file:
            done = sandbox.run(command, stdin=file, **options)
    if done.returncode != 0:
        raise RuntimeError((done.stderr or b"").decode(errors="replace").strip()[-300:] or "lecture impossible")
    return done.stdout


def _pdf_pages(path):
    found = re.search(rb"Pages:\s+(\d+)", _run(["pdfinfo", "-"], path, timeout=30))
    return int(found.group(1)) if found else 1


def _ocr_page(png):
    return _run(["tesseract", "stdin", "stdout", "-l", LANGUAGES], data=png, timeout=180).decode(errors="replace")


def read(path):
    kind = KINDS.get(os.path.splitext(path)[1].lower())
    if kind == "image":
        with open(path, "rb") as file:
            return {"text": _ocr_page(file.read()).strip(), "pages": 1, "ocr": True}
    if kind != "pdf":
        raise ValueError("Format non pris en charge : PDF, JPEG, PNG ou TIFF.")
    pages = _pdf_pages(path)
    text = _run(["pdftotext", "-layout", "-l", "200", "-", "-"], path).decode(errors="replace")
    if len(text.strip()) >= 40 * min(pages, 5):  # un vrai texte (pas seulement un tampon ou un numéro)
        return {"text": text.strip(), "pages": pages, "ocr": False}
    parts = []
    for page in range(1, min(pages, MAX_OCR_PAGES) + 1):  # un scan : chaque page en image, puis lue
        png = _run(
            ["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile", "-r", "250", "-gray", "-png", "-"], path
        )
        parts.append(_ocr_page(png))
    return {"text": "\n\f".join(parts).strip(), "pages": pages, "ocr": True}


def thumbnail(path):
    if KINDS.get(os.path.splitext(path)[1].lower()) == "pdf":
        return _run(["pdftoppm", "-f", "1", "-l", "1", "-singlefile", "-scale-to", "400", "-jpeg", "-"], path)
    return sandbox.thumbnail(path, 400)
