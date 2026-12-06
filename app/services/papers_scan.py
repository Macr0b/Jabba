"""Papiers : numériser avec le téléphone (comme une appli de scanner). Les photos des pages arrivent avec leurs
4 coins (repérés sur le téléphone, ajustables au doigt), leur rotation et leur filtre ; le serveur les
redresse et les assemble en un PDF (scan_seul.py, dans le bac à sable : sous « nobody », sans droits,
ne voit que ce qu'on lui passe), qui entre dans Papiers comme un document déposé : lu, deviné, rangé,
et rendu cherchable.

Sommaire :
  MAX_PAGES, FILTERS, MODES
  check(pages)          : vérifie la demande (ValueError sinon) ; renvoie les pages nettoyées
  build_pdf(pages, mode) : les octets du PDF (mode « card » : recto et verso sur une page)
  preview(page)          : la page telle qu'elle sera dans le PDF, en JPEG léger
  file_name(title)      : le nom du PDF
  pdf_only(pages, title, mode) : le PDF pour l'appareil, sans rien garder ; renvoie (octets, nom)
  scan(pages, who, title, folder, mode) : construit le PDF et le dépose dans Papiers ; renvoie le document
  interne : _limit, _assemble
"""

import base64
import binascii
import json
import os
import resource
import sys
import tempfile
import time

import config
from services import papers, sandbox

MAX_PAGES = 30
MAX_IMAGE = 12 * 1024**2  # une photo de téléphone, déjà réduite par l'écran
FILTERS = ("auto", "document", "gray", "color")
MODES = ("pages", "card")  # card : recto et verso d'une carte sur une même page (scan_seul.py)
MEMORY = 2 * 1024**3


def _limit():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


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
        rotate = page.get("rotate", 0)
        if rotate not in (0, 90, 180, 270) or page.get("filter", "auto") not in FILTERS:
            raise ValueError("Rotation ou filtre inconnu.")
        clean.append(
            {
                "image": base64.b64encode(image).decode(),
                "corners": corners if valid else None,
                "rotate": rotate,
                "filter": page.get("filter", "auto"),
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
