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
  FORMATS, STATUSES
  update_item(list_id, path, fields) : tirages (1 à 99), format, point de cadrage d'une photo (rien n'est touché
                                   à l'original : le recadrage se fait à la copie sur la clé)
  set_copies(list_id, path, n)   : le nombre de tirages d'une photo
  set_format_all(list_id, f)     : le même format pour toute la sélection
  set_status(list_id, status)    : en préparation, copiée sur une clé, imprimée (avec la date)
  remove(list_id, path)          : retire une photo de la sélection
  find_or_create(list_id, name)  : la sélection tenue par un album « À imprimer » d'Immich (refaite si supprimée)
  mirror(list_id, paths)         : suit cet album : ajoute ses photos, retire celles qu'il n'a plus (venues de lui)
  browse(folder)                 : les sous-dossiers et les photos d'un dossier de Photos (pour choisir), avec
                                   la date du dernier tirage de celles déjà imprimées
  key_files(list_id)             : ce qui part sur la clé : [(chemin, nom sur la clé, à convertir, cadrage ou None)]
  interne : _read, _write, _clean_name, _find, _locate, _relocate, _summary, _item_path, _target_name, _clean_fields, _printed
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
# Les formats de tirage : leur nom et le rapport côté long / côté court.
FORMATS = {
    "10x15": ("10 × 15", 1.5),
    "13x18": ("13 × 18", 18 / 13),
    "15x20": ("15 × 20", 4 / 3),
    "20x30": ("20 × 30", 1.5),
    "carre": ("Carré", 1.0),
}
STATUSES = ("preparing", "copied", "printed")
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
        "status": entry.get("status", "preparing"),
        "status_at": entry.get("status_at"),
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
        {
            "path": item["path"],
            "copies": item["copies"],
            "format": item.get("format"),
            "focus": item.get("focus", [0.5, 0.5]),
            "missing": not present[(entry["id"], item["path"])],
        }
        for item in entry["items"]
    ]
    formats = {key: {"label": label, "ratio": ratio} for key, (label, ratio) in FORMATS.items()}
    return _summary(entry, present) | {"items": items, "formats": formats}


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


def _clean_fields(fields):
    """Ce qu'on peut régler sur une photo : tirages (1 à 99), format (ou None : tel quel), point de cadrage."""
    clean = {}
    if "copies" in fields:
        copies = fields["copies"]
        if not isinstance(copies, int) or isinstance(copies, bool) or not 1 <= copies <= MAX_COPIES:
            raise ValueError(f"De 1 à {MAX_COPIES} tirages.")
        clean["copies"] = copies
    if "format" in fields:
        if fields["format"] not in (None, *FORMATS):
            raise ValueError("Format de tirage inconnu.")
        clean["format"] = fields["format"]
    if "focus" in fields:
        focus = fields["focus"]
        if not (isinstance(focus, list) and len(focus) == 2 and all(isinstance(v, (int, float)) for v in focus)):
            raise ValueError("Cadrage refusé.")
        clean["focus"] = [min(max(float(value), 0.0), 1.0) for value in focus]
    return clean


def update_item(list_id, path, fields):
    clean = _clean_fields(fields)
    with _lock:
        state = _read()
        for item in _find(state, list_id)["items"]:
            if item["path"] == path:
                item.update(clean)
                _write(state)
                return {"path": path} | clean
    raise KeyError("photo")


def set_copies(list_id, path, copies):
    return update_item(list_id, path, {"copies": copies})


def set_format_all(list_id, value):
    """Le même format pour toutes les photos de la sélection (le cadrage repart du centre)."""
    _clean_fields({"format": value})
    with _lock:
        state = _read()
        entry = _find(state, list_id)
        for item in entry["items"]:
            item["format"] = value
            item.pop("focus", None)
        _write(state)


def set_status(list_id, status):
    """En préparation, copiée sur une clé, ou imprimée (avec la date, pour s'y retrouver et réimprimer)."""
    if status not in STATUSES:
        raise ValueError("État inconnu.")
    with _lock:
        state = _read()
        entry = _find(state, list_id)
        entry["status"] = status
        entry["status_at"] = int(time.time())
        _write(state)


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
    printed = _printed()
    index = photos._index()
    photos_found = [path for _, path in found]
    return {
        "folder": folder,
        "folders": sorted(folders, key=str.casefold),
        "photos": photos_found,
        "printed": {path: printed[index[path]["hash"]] for path in photos_found if index[path].get("hash") in printed},
    }


def _printed():
    """{empreinte : date du dernier tirage} des photos d'une sélection marquée « imprimée » (retrouvées même
    rangées ailleurs depuis)."""
    with _lock:
        state = _read()
    printed = {}
    for entry in state["lists"]:
        if entry.get("status") != "printed":
            continue
        for item in entry["items"]:
            if item.get("hash"):
                printed[item["hash"]] = max(printed.get(item["hash"], 0), entry.get("status_at") or 0)
    return printed


def _target_name(item, used):
    """« 10x15 - 3 ex - plage.jpg » : le format et le nombre de tirages en tête, en JPEG si la borne ne lit pas
    le format d'origine ou si la photo est recadrée."""
    base, extension = os.path.splitext(item["path"].rsplit("/", 1)[-1])
    convert = extension.lower() not in KIOSK_READS or bool(item.get("format"))
    extension = ".jpg" if convert else extension
    name = base if item["copies"] == 1 else f"{item['copies']} ex - {base}"
    if item.get("format"):
        name = f"{item['format']} - {name}"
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
        frame = None
        if item.get("format"):
            frame = (FORMATS[item["format"]][1], *item["focus"])  # rapport, point de cadrage
        files.append((os.path.join(real_root, item["path"]), target, convert, frame))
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
