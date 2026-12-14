"""Papiers : remplir et signer un document (comme les applis de signature) : du texte, des coches, la date
et ta signature posés sur les pages, puis une copie signée qui entre dans Papiers à côté de l'original.

Seules les pages touchées sont refaites (rendues en image puis repeintes par signer_seul.py, dans le bac à
sable) ; les autres restent telles quelles, sans perte. La copie est lue et rangée comme un dépôt, dans le
même dossier et avec les mêmes étiquettes que l'original, qui ne bouge pas.
Ta signature et ton paraphe (le tracé seulement) sont gardés pour la prochaine fois, par compte, dans un fichier privé.

Sommaire :
  MAX_ITEMS, DPI, PREVIEW_WIDTH
  page_count(id)             : le nombre de pages
  page_image(id, number)     : la page en JPEG, pour poser les éléments dessus
  check_items(items, pages)  : la demande vérifiée (ValueError sinon)
  stamp(id, items, who)      : la copie signée (le nouveau document)
  MARKS                      : ce qu'on garde : la signature, le paraphe (« initials »)
  read_signature(login, mark) / save_signature(login, value, mark) : ta signature (ou ton paraphe) gardée
  interne : _source, _number, _clean_signature, _paint, _key
"""

import base64
import json
import os
import shutil
import sys

import config
from services import json_files, papers, papers_ocr, papers_pdf, sandbox

MAX_ITEMS = 60
MAX_STROKES, MAX_POINTS = 60, 4000
DPI = 150
PREVIEW_WIDTH = 1000
SIGNATURES_FILE = os.path.join(papers.DATA_DIR, "papiers-signatures.json")


def _source(document_id):
    """Le PDF du document (pour une photo : sa version PDF cherchable)."""
    path = papers.real_path(document_id)
    return path if path.lower().endswith(".pdf") else papers.archive_path(document_id)


def page_count(document_id):
    return papers_ocr._pdf_pages(_source(document_id))


def page_image(document_id, number):
    if not 1 <= number <= page_count(document_id):
        raise KeyError("page")
    command = ["pdftoppm", "-f", str(number), "-l", str(number), "-singlefile", "-scale-to-x", str(PREVIEW_WIDTH)]
    return papers_ocr._run([*command, "-scale-to-y", "-1", "-jpeg", "-"], _source(document_id))


def _number(value, low=0.0, high=1.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError("Position ou taille hors de la page.")
    return float(value)


def _clean_signature(item):
    strokes = item.get("strokes")
    if not isinstance(strokes, list) or not 1 <= len(strokes) <= MAX_STROKES:
        raise ValueError("Signature vide ou trop longue.")
    clean = [[[_number(x, -0.05, 1.05), _number(y, -0.05, 1.05)] for x, y in stroke] for stroke in strokes]
    if sum(len(stroke) for stroke in clean) > MAX_POINTS or any(not stroke for stroke in clean):
        raise ValueError("Signature vide ou trop longue.")
    return {
        "width": _number(item.get("width"), 0.03, 1),
        "ratio": _number(item.get("ratio"), 0.2, 10),
        "strokes": clean,
    }


def check_items(items, pages):
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        raise ValueError(f"De 1 à {MAX_ITEMS} éléments.")
    clean = []
    for item in items:
        kind = item.get("kind") if isinstance(item, dict) else None
        page = item.get("page") if kind else None
        if kind not in ("text", "check", "signature") or not isinstance(page, int) or not 1 <= page <= pages:
            raise ValueError("Élément inconnu.")
        entry = {"kind": kind, "page": page, "x": _number(item.get("x")), "y": _number(item.get("y"))}
        if kind == "signature":
            entry.update(_clean_signature(item))
        else:
            entry["size"] = _number(item.get("size"), 0.005, 0.2)
        if kind == "text":
            text = str(item.get("text") or "").replace("\n", " ").strip()[:300]
            if not text:
                continue
            entry["text"] = text
        clean.append(entry)
    if not clean:
        raise ValueError("Rien à poser sur le document.")
    return clean


def _paint(page_pdf, items):
    """Une page (PDF d'une page) repeinte avec ses éléments ; renvoie les octets du PDF."""
    image = papers_ocr._run(["pdftoppm", "-singlefile", "-r", str(DPI), "-png", "-"], page_pdf)
    with open(os.path.join(config.APP_DIR, "signer_seul.py")) as file:
        code = file.read()
    request = {"image": base64.b64encode(image).decode(), "dpi": DPI, "items": items}
    done = sandbox.run(
        [sys.executable, "-I", "-c", code],
        input=json.dumps(request).encode(),
        capture_output=True,
        timeout=120,
        preexec_fn=papers_ocr._limit,
    )
    if done.returncode != 0 or not done.stdout.startswith(b"%PDF"):
        raise ValueError("Signature impossible : " + done.stderr.decode(errors="replace").strip()[-200:])
    return done.stdout


def stamp(document_id, items, who=None):
    document = papers.document(document_id)
    pages = page_count(document_id)
    items = check_items(items, pages)
    with papers_pdf._work() as folder:
        copy = os.path.join(folder, "source.pdf")
        shutil.copyfile(_source(document_id), copy)
        papers_ocr._run(["pdfseparate", copy, os.path.join(folder, "page-%d.pdf")], data=b"")
        parts = [os.path.join(folder, f"page-{number}.pdf") for number in range(1, pages + 1)]
        for number in sorted({item["page"] for item in items}):
            painted = _paint(parts[number - 1], [item for item in items if item["page"] == number])
            parts[number - 1] = os.path.join(folder, f"signee-{number}.pdf")
            with open(parts[number - 1], "wb") as file:
                file.write(painted)
        signed = os.path.join(folder, "signe.pdf")
        if len(parts) == 1:
            shutil.copyfile(parts[0], signed)
        else:
            papers_ocr._run(["pdfunite", *parts, signed], data=b"")
        name = f"{document['title']} (signé)".replace("/", "-")[:120] + ".pdf"
        preset = {"title": f"{document['title']} (signé)", "tags": document.get("tags") or []}
        preset["folder"] = document.get("folder") or ""
        if document.get("visible_to"):  # réservé : la copie aussi, aux mêmes personnes
            preset.update(visible_to=document["visible_to"], owner=document.get("owner"))
        return papers.add_file(signed, name, who, preset)


MARKS = ("signature", "initials")


def _key(login, mark):
    if mark not in MARKS:
        raise ValueError("Signature ou paraphe seulement.")
    return login if mark == "signature" else f"paraphe:{login}"  # le paraphe, à côté de la signature


def read_signature(login, mark="signature"):
    return json_files.load(SIGNATURES_FILE).get(_key(login, mark))


def save_signature(login, value, mark="signature"):
    """La signature (ou le paraphe) dessinée, gardée pour ce compte (None : oubliée)."""
    key = _key(login, mark)
    signature = None if value is None else _clean_signature({**value, "width": 0.3})
    state = json_files.load(SIGNATURES_FILE)
    if signature is None:
        state.pop(key, None)
    else:
        state[key] = {"ratio": signature["ratio"], "strokes": signature["strokes"]}
    json_files.save(SIGNATURES_FILE, state, private=True)
    return state.get(key)
