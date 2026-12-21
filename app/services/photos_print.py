"""Photos › À imprimer : des sélections de photos à faire tirer, sans dossier de copies.

Une sélection garde seulement le chemin de chaque photo dans le dossier Photos, son empreinte et le nombre de
tirages. Rien n'est copié sur le serveur. Une photo rangée ailleurs entre-temps (Trier, Fichiers) est retrouvée
par son empreinte dans l'index de Photos ; une photo partie à la corbeille est signalée « introuvable ».
Le jour du tirage, la sélection part sur une clé USB (services/photos_key.py) : un dossier à son nom, les photos
en JPEG (ce que lisent les bornes), le nombre de tirages en tête du nom (« 3 ex - plage.jpg »).

La liste des photos vient de l'index de Photos : parcourir les dossiers ne réveille pas le disque.

Sommaire :
  STATE_FILE, MAX_LISTS, MAX_ITEMS, MAX_COPIES, NAME_MAX
  lists()                        : les sélections (nom, nombre de photos et de tirages, première photo)
  detail(list_id)                : une sélection, photo par photo
  create(name) / rename(list_id, name) / delete(list_id) : les sélections (supprimer ne touche à aucune photo)
  add(list_id, paths)            : ajoute des photos (déjà là : ignorées ; vidéo ou RAW : refusées)
  set_copies(list_id, path, n)   : le nombre de tirages d'une photo (1 à 99)
  remove(list_id, path)          : retire une photo de la sélection
  find_or_create(list_id, name)  : la sélection tenue par un album « À imprimer » d'Immich (refaite si supprimée)
  mirror(list_id, paths)         : suit cet album : ajoute ses photos, retire celles qu'il n'a plus (venues de lui)
  browse(folder)                 : les sous-dossiers et les photos d'un dossier de Photos (pour choisir)
  key_files(list_id)             : ce qui part sur la clé : [(chemin sur le serveur, nom sur la clé, à convertir)]
  interne : _read, _write, _clean_name, _find, _locate, _relocate, _summary, _item_path, _target_name
"""

import os
import secrets
import threading
import time

from services import json_files, photos, photos_media

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "photos-a-imprimer.json")
MAX_LISTS = 50
MAX_ITEMS = 500
MAX_COPIES = 99
NAME_MAX = 60
KIOSK_READS = {".jpg", ".jpeg"}  # ce que toutes les bornes de tirage lisent
_lock = threading.Lock()


def _read():
    return json_files.load(STATE_FILE, {"lists": []})


def _write(state):
    json_files.save(STATE_FILE, state)


def _clean_name(name):
    name = " ".join(str(name or "").split())[:NAME_MAX]
    if not name:
        raise ValueError("Donne un nom à la sélection.")
    return name


def _find(state, list_id):
    for entry in state["lists"]:
        if entry["id"] == list_id:
            return entry
    raise KeyError("sélection")


def _locate(item, index, by_hash):
    """Où est la photo aujourd'hui : son chemin, le chemin où son empreinte a été vue, ou None."""
    if item["path"] in index:
        return item["path"]
    return by_hash.get(item.get("hash"))


def _relocate(entries):
    """Retrouve les photos déplacées et met leur chemin à jour. Renvoie {(id, chemin): présent ?}."""
    index = photos._index()
    by_hash = {entry["hash"]: path for path, entry in index.items() if entry.get("hash")}
    present, changed = {}, False
    for entry in entries:
        for item in entry["items"]:
            found = _locate(item, index, by_hash)
            if found and found != item["path"]:
                item["path"] = found
                changed = True
            present[(entry["id"], item["path"])] = bool(found)
    return present, changed


def _summary(entry, present):
    shown = [item for item in entry["items"] if present[(entry["id"], item["path"])]]
    return {
        "id": entry["id"],
        "name": entry["name"],
        "created": entry["created"],
        "count": len(entry["items"]),
        "prints": sum(item["copies"] for item in shown),
        "missing": len(entry["items"]) - len(shown),
        "cover": shown[0]["path"] if shown else None,
    }


def lists():
    with _lock:
        state = _read()
        present, changed = _relocate(state["lists"])
        if changed:
            _write(state)
    return [_summary(entry, present) for entry in reversed(state["lists"])]


def detail(list_id):
    with _lock:
        state = _read()
        entry = _find(state, list_id)
        present, changed = _relocate([entry])
        if changed:
            _write(state)
    items = [
        {"path": item["path"], "copies": item["copies"], "missing": not present[(entry["id"], item["path"])]}
        for item in entry["items"]
    ]
    return _summary(entry, present) | {"items": items}


def create(name):
    name = _clean_name(name)
    with _lock:
        state = _read()
        if len(state["lists"]) >= MAX_LISTS:
            raise ValueError(f"{MAX_LISTS} sélections au plus : supprime celles déjà tirées.")
        entry = {"id": secrets.token_hex(4), "name": name, "created": int(time.time()), "items": []}
        state["lists"].append(entry)
        _write(state)
    return {"id": entry["id"], "name": name}


def rename(list_id, name):
    name = _clean_name(name)
    with _lock:
        state = _read()
        _find(state, list_id)["name"] = name
        _write(state)
    return {"id": list_id, "name": name}


def delete(list_id):
    with _lock:
        state = _read()
        state["lists"].remove(_find(state, list_id))
        _write(state)


def _item_path(path):
    """Un chemin du dossier Photos, propre (sans « .. » ni barre au début)."""
    parts = [part for part in str(path or "").split("/") if part and part not in (".", "..")]
    return "/".join(parts)


def add(list_id, paths):
    index = photos._index()
    added, refused = 0, []
    with _lock:
        state = _read()
        entry = _find(state, list_id)
        known = {item["path"] for item in entry["items"]}
        for path in map(_item_path, paths):
            if path in known:
                continue
            if path not in index or photos_media.kind(path) != "photo":
                refused.append(path)
                continue
            if len(entry["items"]) >= MAX_ITEMS:
                raise ValueError(f"{MAX_ITEMS} photos au plus par sélection.")
            entry["items"].append({"path": path, "hash": index[path].get("hash"), "copies": 1})
            known.add(path)
            added += 1
        _write(state)
    return {"added": added, "refused": refused}


def set_copies(list_id, path, copies):
    if not isinstance(copies, int) or isinstance(copies, bool) or not 1 <= copies <= MAX_COPIES:
        raise ValueError(f"De 1 à {MAX_COPIES} tirages.")
    with _lock:
        state = _read()
        for item in _find(state, list_id)["items"]:
            if item["path"] == path:
                item["copies"] = copies
                _write(state)
                return {"path": path, "copies": copies}
    raise KeyError("photo")


def remove(list_id, path):
    with _lock:
        state = _read()
        entry = _find(state, list_id)
        entry["items"] = [item for item in entry["items"] if item["path"] != path]
        _write(state)


def browse(folder=""):
    """Les sous-dossiers et les photos d'un dossier de Photos, d'après l'index (plus récentes d'abord)."""
    folder = _item_path(folder)
    prefix = folder + "/" if folder else ""
    folders, found = set(), []
    for path, entry in photos._index().items():
        if not path.startswith(prefix):
            continue
        rest = path[len(prefix) :]
        if "/" in rest:
            folders.add(rest.split("/", 1)[0])
        elif photos_media.kind(path) == "photo":
            found.append((entry.get("taken") or "", path))
    found.sort(reverse=True)
    return {
        "folder": folder,
        "folders": sorted(folders, key=str.casefold),
        "photos": [path for _, path in found],
    }


def _target_name(item, used):
    """« 3 ex - plage.jpg » : le nombre de tirages en tête, en JPEG si la borne ne lit pas le format d'origine."""
    base, extension = os.path.splitext(item["path"].rsplit("/", 1)[-1])
    convert = extension.lower() not in KIOSK_READS
    extension = ".jpg" if convert else extension
    name = base if item["copies"] == 1 else f"{item['copies']} ex - {base}"
    candidate, number = name, 2
    while (candidate + extension).casefold() in used:
        candidate = f"{name} ({number})"
        number += 1
    used.add((candidate + extension).casefold())
    return candidate + extension, convert


def key_files(list_id):
    entry = detail(list_id)
    real_root = photos.root_real()
    if not real_root:
        raise ValueError("Le dossier Photos n'est pas joignable.")
    files, used = [], set()
    for item in entry["items"]:
        if item["missing"]:
            continue
        target, convert = _target_name(item, used)
        files.append((os.path.join(real_root, item["path"]), target, convert))
    if not files:
        raise ValueError("Aucune photo à copier dans cette sélection.")
    return entry["name"], files


def find_or_create(list_id, name):
    with _lock:
        state = _read()
        if any(entry["id"] == list_id for entry in state["lists"]):
            return list_id
    return create(name)["id"]


def mirror(list_id, paths):
    """Les photos d'un album « À imprimer » d'Immich. Celles ajoutées ici, dans Jabba, ne sont jamais retirées ;
    le nombre de tirages réglé ici est gardé. Renvoie vrai si la sélection a changé."""
    index = photos._index()
    wanted = [path for path in dict.fromkeys(map(_item_path, paths)) if path in index]
    wanted = [path for path in wanted if photos_media.kind(path) == "photo"]
    with _lock:
        state = _read()
        entry = _find(state, list_id)
        kept = [item for item in entry["items"] if item.get("from") != "immich" or item["path"] in wanted]
        known = {item["path"] for item in kept}
        for path in wanted:
            if path not in known and len(kept) < MAX_ITEMS:
                kept.append({"path": path, "hash": index[path].get("hash"), "copies": 1, "from": "immich"})
                known.add(path)
        changed = kept != entry["items"]
        if changed:
            entry["items"] = kept
            _write(state)
    return changed
