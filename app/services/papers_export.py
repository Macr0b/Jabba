"""Papiers : tout exporter d'un coup (le « document_exporter » de Paperless-ngx) — ta porte de sortie et ta
sauvegarde lisible partout.

Un .zip avec :
  - documents/… : chaque fichier original, rangé comme dans le dossier des papiers (année/nom) ;
  - papiers.csv : une ligne par document (numéro, titre, date, expéditeur, type, étiquettes, tes champs,
    note, vérifié, fichier) pour un tableur ;
  - papiers.json : tout, y compris le texte lu de chaque document, les listes (expéditeurs, types,
    étiquettes, champs), les règles et les vues — de quoi tout reconstruire ailleurs.
Mêmes limites que les autres téléchargements groupés (services/zip_download.py).

Sommaire :
  build()                     : (chemin du .zip temporaire, nom proposé)
  interne : _names, _row, _metadata
"""

import csv
import datetime
import io
import json
import os
import tempfile
import zipfile

from services import papers, papers_access, zip_download

FORMAT = 1


def _names(state):
    return {
        entry["id"]: entry["name"] for kind in ("correspondents", "types", "tags", "fields") for entry in state[kind]
    }


def _row(document, names, fields, archive_name):
    values = document.get("fields", {})
    return [
        document["asn"], document["title"], document["date"], names.get(document["correspondent"], ""),
        names.get(document["type"], ""), ", ".join(names.get(tag, tag) for tag in document["tags"]),
        *[values.get(field["id"], "") for field in fields],
        document.get("note", ""), "non" if document["inbox"] else "oui", archive_name,
    ]  # fmt: skip


def _metadata(state, documents, files):
    names, fields = _names(state), state["fields"]
    table = io.StringIO()
    writer = csv.writer(table, delimiter=";")
    writer.writerow(["Numéro", "Titre", "Date", "Expéditeur", "Type", "Étiquettes",
                     *[field["name"] for field in fields], "Note", "Vérifié", "Fichier"])  # fmt: skip
    entries = []
    for document in documents:
        archive_name = files.get(document["id"], ("", ""))[1]
        writer.writerow(_row(document, names, fields, archive_name))
        entries.append({**document, "file": archive_name, "text": papers._text(document["id"])})
    lists = {kind: state[kind] for kind in papers.LIST_KINDS}
    exported = {"format": FORMAT, "exported": datetime.datetime.now().isoformat(timespec="seconds"), **lists}
    return "﻿" + table.getvalue(), json.dumps({**exported, "documents": entries}, ensure_ascii=False, indent=1)


def build(viewer=None):
    """`viewer` : seulement les documents que ce compte voit (papers_access)."""
    state = papers._read()
    documents = [
        document
        for document in state["documents"]
        if document["status"] != "pending" and (viewer is None or papers_access.can_see(document, viewer))
    ]
    files = {}
    for document in documents:
        try:
            real = papers.real_path(document["id"])
        except KeyError:
            continue  # fichier disparu : sa fiche est quand même exportée
        relative = document["path"].removeprefix(state["root"]).lstrip("/")
        if papers_access.is_private(document):
            relative = "réservés/" + os.path.basename(real)
        files[document["id"]] = (real, "documents/" + relative)
    total = sum(os.path.getsize(real) for real, _ in files.values())
    zip_download._check_limits(len(files), total, papers.DATA_DIR)
    table, data = _metadata(state, documents, files)
    handle, output = tempfile.mkstemp(dir=papers.DATA_DIR, prefix=".export-papiers-", suffix=".zip")
    os.close(handle)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_STORED, allowZip64=True) as archive:
        archive.writestr("papiers.csv", table, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("papiers.json", data, compress_type=zipfile.ZIP_DEFLATED)
        for real, name in files.values():
            archive.write(real, name)
    return output, f"Papiers {datetime.date.today().isoformat()}.zip"
