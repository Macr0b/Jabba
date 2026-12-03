"""Papiers : « Ranger dans… » (choisir le dossier d'un document, comme le « Déplacer vers » des applis de scanner et le
choix de dossier de l'iPhone) et « Exporter vers… » (en mettre une copie dans n'importe quel dossier).

Les dossiers sont ceux du dossier des papiers (Admin › Comptabilité › Énergie…), sauf « À classer ».
« Nouveau dossier ici » en crée un sur le moment ; un dossier créé ainsi reste, même vide. Les derniers
dossiers choisis sont proposés en premier. Dans le dossier choisi, le fichier prend le nom que donne la
fin du modèle de rangement (services/papers_paths.py).

Sommaire :
  MAX_FOLDERS, MAX_RECENT
  tree()                         : les dossiers (chemins relatifs, dans l'ordre), et les derniers choisis
  create(parent, name)           : un nouveau dossier (renvoie son chemin)
  choose(ids, folder)            : range ces documents dans ce dossier ("" : rangement par le modèle)
  export_to(ids, destination)    : une copie de chaque fichier dans un dossier de Fichiers (renvoie combien)
  interne : _remember
"""

import os
import shutil

from services import disk_browser, papers, papers_paths, workshop

MAX_FOLDERS = 2000
MAX_RECENT = 6
MAX_DEPTH = 8


def tree():
    state = papers._read()
    root = papers._root_real(state)
    folders = []
    if root:
        for current, children, _ in os.walk(root):
            relative = os.path.relpath(current, root)
            depth = 0 if relative == "." else relative.count(os.sep) + 1
            children[:] = sorted(
                (c for c in children if not c.startswith(".") and not (depth == 0 and c == papers.INBOX)),
                key=str.lower,
            )
            if depth >= MAX_DEPTH:
                children[:] = []
            if relative != ".":
                folders.append(relative.replace(os.sep, "/"))
            if len(folders) >= MAX_FOLDERS:
                break
    folders.sort(key=lambda path: [part.lower() for part in path.split("/")])
    return {"folders": folders, "recent": [f for f in state.get("recent_folders", []) if f in folders]}


def _remember(state, folder):
    if folder:
        state["recent_folders"] = [folder, *[f for f in state.get("recent_folders", []) if f != folder]][:MAX_RECENT]


def create(parent, name):
    path = papers_paths.clean_folder(f"{parent or ''}/{name or ''}")
    if not str(name or "").strip() or not path:
        raise ValueError("Donne un nom au dossier.")
    with papers._lock:
        state = papers._read()
        root = papers._root_real(state)
        if not root:
            raise ValueError("Choisis d'abord le dossier des papiers.")
        real = os.path.join(root, *path.split("/"))
        current = root
        for part in path.split("/"):  # chaque niveau créé au compte du serveur, comme dans Fichiers
            current = os.path.join(current, part)
            if not os.path.isdir(current):
                os.mkdir(current)
                disk_browser.finish_upload(current)
        if not os.path.realpath(real).startswith(os.path.realpath(root) + os.sep):
            raise ValueError("Dossier refusé.")
        state["folders"] = sorted({*state.get("folders", []), path})
        papers._write(state)
    return path


def choose(ids, folder):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 1000:
        raise ValueError("Choisis de 1 à 1000 documents.")
    folder = papers_paths.clean_folder(folder)
    with papers._lock:
        state = papers._read()
        documents = [workshop._find(state["documents"], document_id, "document") for document_id in ids]
        for document in documents:
            document["folder"] = folder
        _remember(state, folder)
        papers._write(state)
    for document in documents:
        papers._file_away(document["id"])
    return len(documents)


def export_to(ids, destination):
    """Une copie de chaque fichier dans un dossier de Fichiers (un disque, « Mes dossiers »…) ; l'original
    reste rangé dans Papiers. Un nom déjà pris reçoit « (2) »."""
    if not isinstance(ids, list) or not 1 <= len(ids) <= 1000:
        raise ValueError("Choisis de 1 à 1000 documents.")
    try:
        target, _ = disk_browser.resolve(str(destination or "").strip("/"), *papers._disks())
    except disk_browser.Refusal:
        target = None
    if not target or not os.path.isdir(target):
        raise ValueError(
            "Ce dossier n'est que dans Nextcloud : choisis-en un dans « Mes dossiers », « Téléchargements » ou sur un disque."
        )
    sources = [papers.real_path(document_id) for document_id in ids]  # tous vérifiés avant de copier
    for source in sources:
        base, extension = os.path.splitext(os.path.basename(source))
        copy, number = os.path.join(target, base + extension), 2
        while os.path.exists(copy):
            copy, number = os.path.join(target, f"{base} ({number}){extension}"), number + 1
        try:
            shutil.copyfile(source, copy)
        except OSError:
            raise ValueError("Impossible d'écrire dans ce dossier (lecture seule ?).") from None
        disk_browser.finish_upload(copy)
    return len(sources)
