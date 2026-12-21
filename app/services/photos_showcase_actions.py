"""Photos › Immich en vitrine : les gestes faits dans Immich que Jabba reporte sur les fichiers, en plus de la
corbeille et du rangement de « À ranger » (services/photos_showcase.py).

- Changer une photo d'album : retire-la de l'album de son dossier et ajoute-la à l'album d'un autre dossier
  (dans l'ordre que tu veux, en moins de 10 minutes) : le fichier change de dossier, déclic entier. Ajoutée
  sans être retirée, elle est juste dans deux albums ; retirée sans aller ailleurs, elle revient dans son
  album au bout de 10 minutes (l'album d'un dossier montre tout le dossier).
- Renommer l'album d'un dossier renomme le dossier (« 2024 › Bretagne » -> « 2024 › Bretagne Nord »). Changer
  la partie avant « › », viser un nom déjà pris ou renommer un album partagé avec des proches (Photos ›
  Albums partagés) : refusé, l'album reprend son nom.
- Un album nommé « À imprimer · Mamie » tient la sélection « Mamie » de Photos › À imprimer : ses photos y
  entrent, celles qui en sortent la quittent ; ce qui a été ajouté dans Jabba et les nombres de tirages restent.

Sommaire :
  PRINT_PREFIX, PULL_GRACE
  print_name(album)                : le nom de la sélection d'un album « À imprimer… », ou None
  pulled(state)                    : les photos retirées de l'album de leur dossier il y a moins de 10 minutes
  sync_prints(state, albums, base) : les albums « À imprimer » -> les sélections
  renames(state, albums, base)     : les albums de dossiers renommés -> les dossiers (vrai si un dossier a bougé)
  refile(state, changed, base, library) : les photos changées d'album -> leur fichier change de dossier
  interne : _members, _shared_folders, _revert, _rename_folder
"""

import os
import time

from services import activity_log, disk_browser, nextcloud_accounts, photos, photos_print, photos_sort

PRINT_PREFIX = "à imprimer"
PULL_GRACE = 600


def print_name(album):
    name = " ".join(str(album.get("albumName") or "").split())
    if not name.casefold().startswith(PRINT_PREFIX):
        return None
    return name[len(PRINT_PREFIX) :].strip(" ·:-–—›") or "Immich"


def pulled(state):
    now = time.time()
    fresh = {asset_id: t for asset_id, t in state.get("pulled", {}).items() if now - t < PULL_GRACE}
    state["pulled"] = fresh
    return set(fresh)


def _members(album_id, base):
    from services import photos_showcase

    inside = photos_showcase._assets({"albumIds": [album_id]})
    visible = [asset for asset in inside if not asset.get("isOffline") and not asset.get("isTrashed")]
    return {asset["id"]: photos_showcase._relative(asset, base) for asset in visible}


def sync_prints(state, albums, base):
    links = state.setdefault("prints", {})
    for album_id in [album_id for album_id in links if album_id not in albums]:
        links.pop(album_id)  # album supprimé dans Immich : la sélection reste dans Jabba
    for album_id, album in albums.items():
        name = print_name(album)
        if not name or state["seen"].get(album_id) == album.get("updatedAt") and album_id in links:
            continue
        links[album_id] = photos_print.find_or_create(links.get(album_id, ""), name)
        paths = [relative for relative in _members(album_id, base).values() if relative]
        photos_print.mirror(links[album_id], paths)


def _shared_folders():
    shares = nextcloud_accounts.read().get("shares", [])
    return {share["photos"]["album"] for share in shares if share.get("photos")}


def _revert(album_id, folder, why):
    from services import photos_showcase

    immich_api = photos_showcase.immich_api
    immich_api.call("PATCH", f"/albums/{album_id}", json={"albumName": photos_showcase._label(folder)})
    activity_log.record("file", f"Photos : album « {folder} » pas renommé ({why})", "Immich")


def _rename_folder(folder, new):
    base, real = photos.root_path(), photos.root_real()
    with photos_sort._lock:
        disk_browser.move(f"{base}/{folder}", f"{base}/{new}", *photos._disks())
        index = photos._index()
        old_prefix, new_prefix = folder.replace("/", os.sep) + os.sep, new.replace("/", os.sep) + os.sep
        for path in [path for path in index if path.startswith(old_prefix)]:
            index[new_prefix + path[len(old_prefix) :]] = index.pop(path)
        photos._save_index(index)
    assert real  # le dossier Photos est joignable : base et real viennent du même réglage


def renames(state, albums, base):
    from services import photos_showcase

    moved = False
    shared = None
    for album_id, folder in list(state["albums"].items()):
        album = albums.get(album_id)
        if not album or album.get("albumName") == photos_showcase._label(folder):
            continue
        parent, _, _ = folder.rpartition("/")
        wanted_parent, _, last = album["albumName"].rpartition(" › ")
        if wanted_parent.strip() != photos_showcase._label(parent):
            _revert(album_id, folder, "seul le dernier nom se change")
            continue
        try:
            new = photos_sort.clean_folder(f"{parent}/{last.strip()}" if parent else last.strip())
        except ValueError:
            _revert(album_id, folder, "nom refusé")
            continue
        shared = _shared_folders() if shared is None else shared
        if any(item == folder or item.startswith(folder + "/") for item in shared):
            _revert(album_id, folder, "il est partagé avec des proches")
            continue
        if os.path.exists(os.path.join(photos.root_real(), new)):
            _revert(album_id, folder, f"« {new} » existe déjà")
            continue
        try:
            _rename_folder(folder, new)
        except (OSError, disk_browser.Refusal):
            _revert(album_id, folder, "le dossier n'a pas pu changer de nom")
            continue
        state["albums"][album_id] = new
        activity_log.record("file", f"Photos : dossier « {folder} » renommé « {new} » depuis Immich", "Immich")
        moved = True
    return moved


def refile(state, changed, base, library):
    """`library` : les fiches de la bibliothèque. Vrai si des fichiers ont changé de dossier (Immich les relira)."""
    from services import photos_showcase

    managed = state["albums"]
    touched = [album_id for album_id in changed if album_id in managed]
    if not touched:
        return False
    members = {album_id: _members(album_id, base) for album_id in touched}
    now = time.time()
    visible = {
        asset["id"]: photos_showcase._relative(asset, base)
        for asset in library
        if not asset.get("isOffline") and not asset.get("isTrashed")
    }
    for album_id in touched:  # retirées de l'album de leur dossier : on attend de voir où elles vont
        before = set(state.get("members", {}).get(album_id, []))
        for asset_id in before - set(members[album_id]):
            relative = visible.get(asset_id)
            if relative and os.path.dirname(relative) == managed[album_id]:
                state.setdefault("pulled", {}).setdefault(asset_id, now)
    fresh = pulled(state)
    if fresh:  # elles ont pu être ajoutées ailleurs avant d'être retirées : on regarde tous les albums
        members.update({album_id: _members(album_id, base) for album_id in managed if album_id not in members})
    folders = set(managed.values())
    moved = 0
    for album_id, inside in members.items():
        target = managed[album_id]
        leaving = [
            relative
            for asset_id, relative in inside.items()
            if relative and asset_id in fresh and os.path.dirname(relative) in folders - {target}
        ]
        if leaving:
            moved += photos_sort.refile(leaving, target, "Immich")
            for asset_id in [asset_id for asset_id, relative in inside.items() if relative in leaving]:
                state["pulled"].pop(asset_id, None)
    return moved > 0
