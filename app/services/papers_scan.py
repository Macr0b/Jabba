"""Papiers : numériser avec le téléphone (comme une appli de scanner). Les photos des pages arrivent avec leurs
4 coins (repérés sur le téléphone, ajustables au doigt), leur rotation et leur filtre ; le serveur les
redresse et les assemble en un PDF (scan_seul.py, dans le bac à sable : sous « nobody », sans droits,
ne voit que ce qu'on lui passe), qui entre dans Papiers comme un document déposé : lu, deviné, rangé,
et rendu cherchable.

Sommaire :
  MAX_PAGES, FILTERS, MODES
  check(pages)          : vérifie la demande (ValueError sinon) ; renvoie les pages nettoyées
  build_pdf(pages, mode) : les octets du PDF (« card » : recto et verso sur une page ; « book » : deux pages par photo)
  preview(page)          : la page telle qu'elle sera dans le PDF, en JPEG léger
  pdf_pages(data)       : un PDF de l'ordinateur, page par page en JPEG (pour le recadrer comme une photo)
  file_name(title)      : le nom du PDF
  pdf_only(pages, title, mode) : le PDF pour l'appareil, sans rien garder ; renvoie (octets, nom)
  scan(pages, who, title, folder, mode) : construit le PDF et le dépose dans Papiers ; renvoie le document
  interne : _limit, _zones, _assemble
"""

import base64
import binascii
import json
import os
import re
import resource
import sys
import tempfile
import time

import config
from services import papers, papers_ocr, sandbox

MAX_PAGES = 30
MAX_IMAGE = 12 * 1024**2  # une photo de téléphone, déjà réduite par l'écran
FILTERS = ("auto", "document", "gray", "color")
MODES = ("pages", "card", "book")  # card : recto et verso sur une page ; book : chaque photo, deux pages (scan_seul.py)
MAX_ERASE = 30
MEMORY = 2 * 1024**3


def _limit():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


def _zones(erase):
    """Les zones de la gomme : au plus 30 rectangles [x0, y0, x1, y1] en fraction de la page."""
    erase = erase or []
    valid = (
        isinstance(erase, list)
        and len(erase) <= MAX_ERASE
        and all(
            isinstance(zone, list)
            and len(zone) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in zone)
            for zone in erase
        )
    )
    if not valid:
        raise ValueError("Zones de gomme invalides.")
    return [[float(v) for v in zone] for zone in erase]


def check(pages):
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
        raise ValueError(f"De 1 à {MAX_PAGES} pages.")
    clean = []
    for page in pages:
        try:
            image = base64.b64decode(str(page.get("image", "")), validate=True)
        except (binascii.Error, AttributeError):
            raise ValueError("Photo illisible.")
        if not image or len(image) > MAX_IMAGE:
            raise ValueError("Photo vide ou trop grande.")
        corners = page.get("corners")
        valid = (
            isinstance(corners, list)
            and len(corners) == 4
            and all(
                isinstance(point, list)
                and len(point) == 2
                and all(isinstance(v, (int, float)) and -0.1 <= v <= 1.1 for v in point)
                for point in corners
            )
        )
        erase = _zones(page.get("erase"))
        rotate = page.get("rotate", 0)
        if rotate not in (0, 90, 180, 270) or page.get("filter", "auto") not in FILTERS:
            raise ValueError("Rotation ou filtre inconnu.")
        clean.append(
            {
                "image": base64.b64encode(image).decode(),
                "corners": corners if valid else None,
                "rotate": rotate,
                "filter": page.get("filter", "auto"),
                "erase": erase,
            }
        )
    return clean


def _assemble(request, timeout):
    with open(os.path.join(config.APP_DIR, "scan_seul.py")) as file:
        code = file.read()
    return sandbox.run(
        [sys.executable, "-I", "-c", code],
        input=json.dumps(request).encode(),
        capture_output=True,
        timeout=timeout,
        preexec_fn=_limit,
    )


def build_pdf(pages, mode="pages"):
    done = _assemble({"pages": pages, "mode": mode}, 300)
    if done.returncode != 0 or not done.stdout.startswith(b"%PDF"):
        raise ValueError("Assemblage impossible : " + done.stderr.decode(errors="replace").strip()[-200:])
    return done.stdout


def preview(page):
    """La page telle qu'elle sera dans le PDF (redressée, tournée, filtrée), en JPEG léger : on voit le
    résultat avant de terminer, comme dans une appli de scanner."""
    done = _assemble({"pages": check([page]), "preview": True}, 60)
    if done.returncode != 0 or not done.stdout.startswith(b"\xff\xd8"):
        raise ValueError("Aperçu impossible : " + done.stderr.decode(errors="replace").strip()[-200:])
    return done.stdout


MAX_PDF = 50 * 1024**2


def pdf_pages(data):
    """Un PDF venu de l'ordinateur, page par page en JPEG (base64), pour le recadrer et le filtrer comme
    une photo. 30 pages au plus ; rendu par poppler dans le bac à sable."""
    if not data.startswith(b"%PDF") or len(data) > MAX_PDF:
        raise ValueError("Un PDF de 50 Mo au plus.")
    try:
        info = papers_ocr._run(["pdfinfo", "-"], data=data, timeout=30)
    except RuntimeError:
        raise ValueError("Ce PDF ne se lit pas.")
    found = re.search(rb"Pages:\s+(\d+)", info)
    count = int(found.group(1)) if found else 0
    if not 1 <= count <= MAX_PAGES:
        raise ValueError(f"De 1 à {MAX_PAGES} pages.")
    pages = []
    for number in range(1, count + 1):
        command = ["pdftoppm", "-f", str(number), "-l", str(number), "-singlefile", "-scale-to", "2000", "-jpeg", "-"]
        pages.append(base64.b64encode(papers_ocr._run(command, data=data)).decode())
    return pages


def file_name(title=""):
    """Le nom du PDF : le titre donné, sinon « Scan du 2026-12-06 à 22h30 »."""
    return (str(title or "").strip()[:120] or time.strftime("Scan du %Y-%m-%d à %Hh%M")).replace("/", "-") + ".pdf"


def pdf_only(pages, title="", mode="pages"):
    """Le PDF pour l'appareil (téléphone, ordinateur) : rien n'est gardé sur le serveur. Renvoie (octets, nom)."""
    if mode not in MODES:
        raise ValueError("Mode inconnu.")
    return build_pdf(check(pages), mode), file_name(title)


def scan(pages, who=None, title="", folder="", mode="pages"):
    if mode not in MODES:
        raise ValueError("Mode inconnu.")
    pdf = build_pdf(check(pages), mode)
    name = file_name(title)
    handle, temporary = tempfile.mkstemp(dir=papers.DATA_DIR, prefix=".scan-")
    try:
        with os.fdopen(handle, "wb") as output:
            output.write(pdf)
        return papers.add_file(temporary, name, who, {"folder": folder}, origin="scan")
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
