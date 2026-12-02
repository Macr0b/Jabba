"""Papiers : fusionner des documents, ou en découper un (le « fusionner / découper » de Paperless-ngx).

Fusionner : les PDF choisis, dans l'ordre, deviennent un seul nouveau document. Découper : des morceaux
de pages (« 1-2, 3, 4-6 ») deviennent chacun un nouveau document. Les nouveaux documents entrent dans
Papiers comme un dépôt (lus, devinés, rangés) ; les originaux restent, à supprimer si tu veux.
poppler (pdfseparate, pdfunite) tourne dans le bac à sable, sur des copies, dans un dossier à lui.

Sommaire :
  merge(ids, title, who)       : le nouveau document
  split(id, ranges, who)       : les nouveaux documents
  parse_ranges(text, pages)    : « 1-2, 3 » → [(1, 2), (3, 3)] (ValueError sinon)
  interne : _work, _add
"""

import contextlib
import os
import re
import shutil

from services import papers, papers_ocr, sandbox


@contextlib.contextmanager
def _work():
    folder = os.path.join(papers_ocr.WORK_DIR, os.urandom(8).hex())
    os.makedirs(papers_ocr.WORK_DIR, exist_ok=True)
    sandbox.writable_dir(folder)
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _add(path, title, who):
    name = re.sub(r"[/\\]", "-", title)[:120] + ".pdf"
    return papers.add_file(path, name, who)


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
        return _add(merged, title or "Documents fusionnés", who)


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
    source = papers.real_path(document_id)
    if not source.lower().endswith(".pdf"):
        raise ValueError("Seul un PDF se découpe.")
    ranges = parse_ranges(ranges_text, document["pages"] or 1)
    created = []
    with _work() as folder:
        copy = os.path.join(folder, "source.pdf")
        shutil.copyfile(source, copy)
        papers_ocr._run(["pdfseparate", copy, os.path.join(folder, "page-%d.pdf")], data=b"")
        for start, end in ranges:
            pages = [os.path.join(folder, f"page-{number}.pdf") for number in range(start, end + 1)]
            target = os.path.join(folder, f"morceau-{start}-{end}.pdf")
            if len(pages) == 1:
                shutil.copyfile(pages[0], target)
            else:
                papers_ocr._run(["pdfunite", *pages, target], data=b"")
            label = f"p. {start}" if start == end else f"p. {start}-{end}"
            created.append(_add(target, f"{document['title']} ({label})", who))
    return created
