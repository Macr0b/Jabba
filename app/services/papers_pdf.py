"""Papiers : fusionner des documents, en découper un, tourner ses pages (comme Paperless-ngx).

Fusionner : les PDF choisis, dans l'ordre, deviennent un seul nouveau document. Découper : des morceaux
de pages (« 1-2, 3, 4-6 ») deviennent chacun un nouveau document. Les nouveaux documents entrent dans
Papiers comme un dépôt (lus, devinés, rangés) ; les originaux restent, à supprimer si tu veux.
Tourner : toutes les pages ou certaines (« 2, 4-5 »), comme qpdf mais sans lui : chaque page séparée
(poppler) reçoit son nouveau « /Rotate », rien d'autre ne bouge (aucune perte). Le fichier est remplacé et relu. Tout tourne dans le bac à sable, sur des copies, dans un dossier à lui.

Sommaire :
  merge(ids, title, who)       : le nouveau document
  split(id, ranges, who)       : les nouveaux documents
  cut(document, ranges, who, origin, label) : des morceaux de pages devenus documents
  rotate(id, angle, pages)     : tourner (90, 180, 270 degrés, sens des aiguilles) ; pages vides = toutes
  parse_ranges(text, pages)    : « 1-2, 3 » → [(1, 2), (3, 3)] (ValueError sinon)
  interne : _work, _add, _turn_page_file
"""

import contextlib
import os
import re
import shutil

from PIL import Image, ImageOps

from services import papers, papers_access, papers_ocr, sandbox


@contextlib.contextmanager
def _work():
    folder = os.path.join(papers_ocr.WORK_DIR, os.urandom(8).hex())
    os.makedirs(papers_ocr.WORK_DIR, exist_ok=True)
    sandbox.writable_dir(folder)
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _add(path, title, who, origin="upload", sources=()):
    """Le nouveau document ; fait de documents réservés, il est réservé aux mêmes (papers_access)."""
    name = re.sub(r"[/\\]", "-", title)[:120] + ".pdf"
    visible = papers_access.combined(sources)
    preset = {"visible_to": visible, "owner": next((s.get("owner") for s in sources if s.get("owner")), None)}
    return papers.add_file(path, name, who, preset if visible else None, origin=origin)


def merge(ids, title, who=None):
    if not isinstance(ids, list) or not 2 <= len(ids) <= 50:
        raise ValueError("Choisis de 2 à 50 documents.")
    with _work() as folder:
        parts = []
        for index, document_id in enumerate(ids):
            source = papers.real_path(document_id)
            if not source.lower().endswith(".pdf"):
                source = papers.archive_path(document_id)  # une photo : sa version PDF cherchable
            copy = os.path.join(folder, f"{index:03d}.pdf")
            shutil.copyfile(source, copy)
            parts.append(copy)
        merged = os.path.join(folder, "fusion.pdf")
        papers_ocr._run(["pdfunite", *parts, merged], data=b"")
        sources = [papers.document(document_id) for document_id in ids]
        return _add(merged, title or "Documents fusionnés", who, sources=sources)


def parse_ranges(text, pages):
    ranges = []
    for part in str(text or "").replace(" ", "").split(","):
        found = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not found:
            raise ValueError("Écris les morceaux comme « 1-2, 3, 4-6 ».")
        start, end = int(found[1]), int(found[2] or found[1])
        if not 1 <= start <= end <= pages:
            raise ValueError(f"Pages de 1 à {pages}.")
        ranges.append((start, end))
    if not ranges or len(ranges) > 50:
        raise ValueError("De 1 à 50 morceaux.")
    return ranges


def split(document_id, ranges_text, who=None):
    document = papers.document(document_id)
    if not papers.real_path(document_id).lower().endswith(".pdf"):
        raise ValueError("Seul un PDF se découpe.")
    ranges = parse_ranges(ranges_text, document["pages"] or 1)
    return cut(document, ranges, who)


def cut(document, ranges, who=None, origin="upload", label=None):
    """Chaque morceau de pages (début, fin) devient un document ; `label(index, début, fin)` donne la fin du
    titre (par défaut « p. 2-3 »)."""
    source = papers.real_path(document["id"])
    created = []
    with _work() as folder:
        copy = os.path.join(folder, "source.pdf")
        shutil.copyfile(source, copy)
        papers_ocr._run(["pdfseparate", copy, os.path.join(folder, "page-%d.pdf")], data=b"")
        for index, (start, end) in enumerate(ranges, 1):
            pages = [os.path.join(folder, f"page-{number}.pdf") for number in range(start, end + 1)]
            target = os.path.join(folder, f"morceau-{start}-{end}.pdf")
            if len(pages) == 1:
                shutil.copyfile(pages[0], target)
            else:
                papers_ocr._run(["pdfunite", *pages, target], data=b"")
            ending = label(index, start, end) if label else (f"p. {start}" if start == end else f"p. {start}-{end}")
            created.append(_add(target, f"{document['title']} ({ending})", who, origin, [document]))
    return created


def _turn_page_file(path, angle):
    """Tourne la page d'un PDF d'une page (écrit par pdfseparate), comme le fait qpdf : on change seulement
    son « /Rotate » (la page elle-même n'est pas touchée, rien ne se perd), par une mise à jour ajoutée à
    la fin du fichier (« incremental update » de la norme PDF), sans réécrire le reste."""
    with open(path, "rb") as file:
        data = file.read()
    kid = re.search(rb"/Kids\s*\[\s*(\d+)\s+(\d+)\s+R", data)
    tail = data[data.rindex(b"trailer") :] if b"trailer" in data else b""
    size, root = re.search(rb"/Size\s+(\d+)", tail), re.search(rb"/Root\s+(\d+\s+\d+\s+R)", tail)
    previous = re.search(rb"startxref\s+(\d+)", tail)
    if not (kid and size and root and previous):
        raise ValueError("Cette page ne se laisse pas tourner.")
    number, generation = int(kid[1]), int(kid[2])
    found = list(re.finditer(rb"(?<!\d)%d\s+%d\s+obj(.*?)endobj" % (number, generation), data, re.S))
    if not found:
        raise ValueError("Cette page ne se laisse pas tourner.")
    body = found[-1][1]
    current = re.search(rb"/Rotate\s+(-?\d+)", body)
    value = ((int(current[1]) if current else 0) + angle) % 360
    if current:
        body = body[: current.start()] + b"/Rotate %d" % value + body[current.end() :]
    else:
        body = body.replace(b"<<", b"<< /Rotate %d " % value, 1)
    start = len(data) + (0 if data.endswith(b"\n") else 1)
    update = b"%d %d obj%sendobj\n" % (number, generation, body)
    xref = start + len(update)
    update += b"xref\n%d 1\n%010d %05d n \n" % (number, start, generation)
    update += b"trailer\n<< /Size %s /Root %s /Prev %s >>\nstartxref\n%d\n%%%%EOF\n" % (
        size[1],
        root[1],
        previous[1],
        xref,
    )
    with open(path, "ab") as file:
        file.write((b"" if data.endswith(b"\n") else b"\n") + update)


def rotate(document_id, angle, pages_text=""):
    angle = int(angle) if str(angle).lstrip("-").isdigit() else 0
    angle %= 360
    if angle not in (90, 180, 270):
        raise ValueError("Un quart de tour, un demi ou trois quarts.")
    document = papers.document(document_id)
    source = papers.real_path(document_id)
    with _work() as folder:
        copy = os.path.join(folder, "source" + os.path.splitext(source)[1].lower())
        shutil.copyfile(source, copy)
        turned = os.path.join(folder, "tourne" + os.path.splitext(copy)[1])
        if copy.endswith(".pdf"):
            total = document["pages"] or papers_ocr._pdf_pages(copy)
            ranges = parse_ranges(pages_text, total) if str(pages_text or "").strip() else [(1, total)]
            chosen = {number for start, end in ranges for number in range(start, end + 1)}
            papers_ocr._run(["pdfseparate", copy, os.path.join(folder, "page-%d.pdf")], data=b"")
            parts = [os.path.join(folder, f"page-{number}.pdf") for number in range(1, total + 1)]
            for number in chosen:
                _turn_page_file(parts[number - 1], angle)
            if len(parts) == 1:
                shutil.copyfile(parts[0], turned)
            else:
                papers_ocr._run(["pdfunite", *parts, turned], data=b"")
        else:  # une photo : tournée entière
            with Image.open(copy) as image:
                ImageOps.exif_transpose(image).rotate(-angle, expand=True).save(turned, quality=92)
        papers.replace_file(document_id, turned)
    return papers.document(document_id)
