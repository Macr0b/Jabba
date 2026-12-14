"""Papiers : les cases à remplir d'un formulaire PDF, pour « Remplir et signer » : chaque case de texte
devient un endroit où taper, chaque case à cocher une case à toucher. Lu par champs_seul.py, dans le bac à
sable ; gardé en mémoire tant que le fichier ne change pas.

Sommaire :
  fields(id)    : [{page, kind ("text" | "check" | "signature"), name, x, y, width, height}] (vide si ce n'est pas un formulaire)
  interne : _cache, _one_at_a_time, MAX_SIZE
"""

import json
import os
import sys
import threading

import config
from services import papers, papers_ocr, sandbox

_cache = {}  # id -> (empreinte, cases)
_one_at_a_time = threading.Semaphore(1)  # une lecture à la fois : plusieurs demandes ne chargent pas le serveur
MAX_SIZE = 30 * 1024**2


def fields(document_id):
    document = papers.document(document_id)
    path = papers.real_path(document_id)
    if not path.lower().endswith(".pdf"):
        return []  # une photo n'a pas de cases
    cached = _cache.get(document_id)
    if cached and cached[0] == document.get("sha256"):
        return cached[1]
    if os.path.getsize(path) > MAX_SIZE:
        return []  # trop gros pour un formulaire : on remplit à la main
    with _one_at_a_time, open(os.path.join(config.APP_DIR, "champs_seul.py")) as code_file, open(path, "rb") as pdf:
        done = sandbox.run(
            [sys.executable, "-I", "-c", code_file.read()],
            stdin=pdf,
            capture_output=True,
            timeout=60,
            preexec_fn=papers_ocr._limit,
        )
    try:
        found = json.loads(done.stdout) if done.returncode == 0 else []
    except ValueError:
        found = []
    _cache[document_id] = (document.get("sha256"), found)
    return found
