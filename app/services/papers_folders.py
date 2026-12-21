"""Papiers : « Ranger dans… » (choisir le dossier d'un document, comme le « Déplacer vers » des applis de scanner et le
choix de dossier du téléphone) et « Exporter vers… » (en mettre une copie dans n'importe quel dossier).

Les dossiers sont ceux du dossier des papiers (Admin › Comptabilité › Énergie…), sauf « À classer ».
« Nouveau dossier ici » en crée un sur le moment ; un dossier créé ainsi reste, même vide. Les derniers
dossiers choisis sont proposés en premier. Dans le dossier choisi, le fichier prend le nom que donne la
fin du modèle de rangement (services/papers_paths.py).

Sommaire :
  MAX_FOLDERS, MAX_RECENT
  tree()                         : les dossiers (chemins relatifs, dans l'ordre), et les derniers choisis
  create(parent, name)           : un nouveau dossier (renvoie son chemin)
  choose(ids, folder)            : range ces documents dans ce dossier ("" : rangement par le modèle)
  export_to(ids, destination)    : une copie de chaque fichier dans un dossier de Fichiers, Nextcloud compris (renvoie combien)
  interne : _remember, _taken, _send_to_nextcloud
"""

import os
import shutil

import httpx

import config
from services import disk_browser, files_source, nextcloud_files, papers, papers_access, papers_paths, workshop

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


def _taken(client, path):
    return client.request("PROPFIND", nextcloud_files.dav_url(path), headers={"Depth": "0"}).status_code == 207


def _send_to_nextcloud(source, folder):
    """Une copie dans un dossier des fichiers de Nextcloud (WebDAV) ; « (2) » si le nom est pris."""
    nextcloud_files.require_nextcloud()
    base, extension = os.path.splitext(os.path.basename(source))
    headers = {"Host": config.NC_HOST} if config.NC_HOST else {}
    with httpx.Client(auth=(config.NC_USER, config.NC_APP_PASSWORD), headers=headers, timeout=600) as client:
        name, number = base + extension, 2
        # 207 : le nom est pris. Rien d'autre ne compte comme « pris » (une redirection bouclerait) ; 100 essais au plus.
        while _taken(client, f"{folder}/{name}"):
            if number > 100:
                raise ValueError("Trop de fichiers du même nom dans ce dossier.")
            name, number = f"{base} ({number}){extension}", number + 1
        with open(source, "rb") as content:
            response = client.put(nextcloud_files.dav_url(f"{folder}/{name}"), content=content)
    if response.status_code >= 400:
        raise ValueError("Nextcloud refuse d'écrire dans ce dossier (lecture seule ?).")


def export_to(ids, destination):
    """Une copie de chaque fichier dans un dossier de Fichiers (un disque, « Mes dossiers »…) ; l'original
    reste rangé dans Papiers. Un nom déjà pris reçoit « (2) »."""
    if not isinstance(ids, list) or not 1 <= len(ids) <= 1000:
        raise ValueError("Choisis de 1 à 1000 documents.")
    try:
        target, _ = disk_browser.resolve(str(destination or "").strip("/"), *papers._disks())
    except disk_browser.Refusal:
        target = None
    if target and papers_access.in_guest_folder(target):
        raise ValueError("Ce dossier est lu par les invités du Wi-Fi : on n'y copie pas de papiers.")
    sources = [papers.real_path(document_id) for document_id in ids]  # tous vérifiés avant de copier
    if not target or not os.path.isdir(target):
        if files_source.files_source() != "nextcloud":
            raise ValueError("Dossier introuvable.")
        for source in sources:  # un dossier des fichiers de Nextcloud : envoyé comme depuis l'écran Fichiers
            _send_to_nextcloud(source, str(destination or ""))
        return len(sources)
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
