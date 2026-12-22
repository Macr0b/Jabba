"""Photos : un seul dossier, de vrais dossiers, et Jabba qui veille dessus (étape 1 : le socle).

Le dossier Photos (« Mes dossiers › Photos » de base, déménageable comme celui des papiers) est la source de
vérité : on le voit dans le Finder, dans Nextcloud, sur un disque branché ailleurs. Les nouvelles photos
arrivent dans « À ranger » (l'appli Nextcloud du téléphone y envoie la pellicule, par année et par mois).
À l'arrivée, Jabba :
- attend que le fichier soit complet (pas touché depuis 2 minutes) ;
- prend son empreinte et sa date de prise de vue (photos_media) ;
- écarte les doublons exacts d'une photo déjà là (corbeille de 30 jours, jamais effacé), mais jamais une
  moitié de Live Photo ou de RAW + JPEG : un déclic part entier ou reste entier ;
- note les photos sans date (reçues par messagerie, captures d'écran…) pour les corriger plus tard.
Aux heures de travail : l'index de tout le dossier se met à jour (fichiers ajoutés à la main), et une fois
par mois chaque fichier est relu et comparé à son empreinte. Un fichier qui a changé sans que sa taille ni
sa date bougent est abîmé : alerte.

Sommaire :
  INBOX, VERIFY_EVERY        : « À ranger », la relecture complète (tous les 30 jours)
  is_enabled() / set_enabled(on) : l'outil activé dans l'Établi (le dossier est créé à l'activation)
  root_path() / root_real()  : le dossier Photos (chemin de Fichiers, chemin sur le serveur)
  set_root(path)             : choisir le dossier Photos (tant qu'il est vide)
  rebase_root(new)           : après un déménagement (tool_folders)
  arrivals()                 : traite ce qui vient d'arriver dans « À ranger » (toutes les 2 minutes)
  watch()                    : index, empreintes d'image (Ménage) et relecture aux heures de travail (chaque heure)
  preparing()                : vrai pendant l'index en tâche de fond
  prepare_now()              : la même chose tout de suite, à la demande (sans la relecture complète)
  overview()                 : ce que montre l'écran Photos (bilan par année, place, sans date, écartés…)
  interne : _read, _write, _create_root, _index, _save_index, _disks, _walk, _stable, _record, _duplicate_group,
            _discard, _scan, _verify, _background
"""

import collections
import os
import shutil
import threading
import time

import config
from services import (
    activity_log,
    disk_activity,
    disk_browser,
    files_source,
    heavy_hours,
    json_files,
    notifications,
    photos_deposits,
    photos_media,
    tool_switch,
)

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "photos.json")
INDEX_FILE = os.path.join(DATA_DIR, "photos-index.json")
DEFAULT_ROOT = "Mes dossiers/Photos"
INBOX = "À ranger"
# un fichier pas touché depuis 2 minutes est arrivé en entier (réglable pour les tests de l'interface)
SETTLE = int(os.environ.get("JABBA_PHOTOS_ATTENTE", "120"))
VERIFY_EVERY = 30 * 86400
SCAN_EVERY = 86400
KEEP_DISCARDED = 200
_lock = threading.Lock()
_job = {"running": False, "now": False}


def _read():
    state = json_files.load(STATE_FILE, {})
    state.setdefault("root", "")
    state.setdefault("discarded", [])
    state.setdefault("damaged", [])
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


_is_switched_on, _switch = tool_switch.switch(_read, _write, _lock)


def is_enabled():
    from services import data_lock  # disque de données fermé : rien ne s'écrit à côté

    return not data_lock.locked() and _is_switched_on()


def set_enabled(enabled):
    if enabled:
        try:
            _create_root()
        except ValueError:
            pass  # pas de « Mes dossiers » ici : l'écran Photos demande où le mettre
    _switch(enabled)


def _disks():
    return {**disk_browser.roots(), **files_source.known_disks()}, set()


def _create_root(path=None):
    """Crée le dossier Photos et son « À ranger » (de base « Mes dossiers › Photos »)."""
    path = "/".join(part for part in str(path or _read()["root"] or DEFAULT_ROOT).split("/") if part)
    try:
        real, writable = disk_browser.resolve(path, *_disks())
    except disk_browser.Refusal:
        real, writable = None, False
    if real is None or "/" not in path or not writable:
        raise ValueError("Choisis un dossier à l'intérieur de « Mes dossiers » ou d'un disque, en écriture.")
    from services import papers_access

    if papers_access.in_guest_folder(real):
        raise ValueError("Ce dossier est lu par les invités du Wi-Fi : choisis-en un autre pour tes photos.")
    os.makedirs(os.path.join(real, INBOX), exist_ok=True)
    disk_browser.finish_upload(real)
    disk_browser.finish_upload(os.path.join(real, INBOX))
    with _lock:
        state = _read()
        state["root"] = path
        _write(state)
    return path


def set_root(path):
    """Choisir où est le dossier Photos (sinon : Fichiers › menu du dossier › Déplacer, qui emmène tout)."""
    if _read()["root"] and root_real() and _walk(root_real()):
        raise ValueError("Le dossier Photos a déjà des photos : déplace-le plutôt (Réglages › Dossiers des outils).")
    return _create_root(path)


def root_path():
    return _read()["root"]


def root_real():
    path = root_path()
    if not path:
        return None
    try:
        real, _ = disk_browser.resolve(path, *_disks())
    except disk_browser.Refusal:
        return None
    return real if real and os.path.isdir(real) else None


def rebase_root(new):
    new = "/".join(part for part in str(new).split("/") if part)
    with _lock:
        state = _read()
        state["root"] = new
        _write(state)


# ---------------------------------------------------------------- l'index : chemin -> ce qu'on sait du fichier
_cache = {"mtime": None, "index": {}}


def _index():
    """L'index, relu seulement s'il a changé sur le disque (il peut peser quelques Mo)."""
    try:
        mtime = os.stat(INDEX_FILE).st_mtime_ns
    except OSError:
        return {}
    if _cache["mtime"] != mtime:
        _cache.update(mtime=mtime, index=json_files.load(INDEX_FILE, {}))
    return dict(_cache["index"])


def _save_index(index):
    json_files.save(INDEX_FILE, index, private=True)
    _cache.update(mtime=os.stat(INDEX_FILE).st_mtime_ns, index=dict(index))


def _walk(real):
    """Les fichiers de photos et vidéos d'un dossier (chemin relatif -> stat), sans les cachés ni les liens."""
    found = {}
    for folder, folders, names in os.walk(real):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for name in names:
            if name.startswith(".") or not photos_media.kind(name):
                continue
            path = os.path.join(folder, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if os.path.isfile(path) and not os.path.islink(path):
                found[os.path.relpath(path, real)] = info
    return found


def _stable(info, now):
    return now - info.st_mtime >= SETTLE


def _record(real, relative, info):
    path = os.path.join(real, relative)
    when = photos_media.taken(path)
    return {
        "size": info.st_size,
        "mtime": int(info.st_mtime),
        "hash": photos_media.fingerprint(path),
        "taken": when.isoformat(timespec="seconds") if when else None,
        "checked": int(time.time()),
    }


# ---------------------------------------------------------------- l'arrivée : « À ranger »
def _duplicate_group(by_hash, members):
    """Vrai si chaque fichier du déclic a déjà une copie identique ailleurs dans le dossier Photos."""
    return all(by_hash[entry["hash"]] - set(members) for entry in members.values())


def _discard(relatives, index, by_hash, who="Photos"):
    """Le déclic part dans la corbeille (30 jours) : rien n'est effacé, « Restaurer » le remet."""
    base = root_path()
    for relative in relatives:
        copies = by_hash[index[relative]["hash"]]
        copies.discard(relative)
        twin = sorted(copies)[0] if copies else ""
        disk_browser.delete(base + "/" + relative.replace(os.sep, "/"), *_disks())
        with _lock:
            state = _read()
            state["discarded"] = [
                {"t": int(time.time()), "path": relative, "twin": twin, "size": index[relative]["size"]}
            ] + state["discarded"][: KEEP_DISCARDED - 1]
            _write(state)
        index.pop(relative, None)
    activity_log.record("file", f"Photos : {len(relatives)} doublon(s) exact(s) écarté(s) à l'arrivée", who)


def arrivals(now=None):
    if not is_enabled():
        return 0
    real = root_real()
    if real is None or not os.path.isdir(os.path.join(real, INBOX)):
        return 0
    # Rien d'écrit sur ce disque depuis la dernière fois : rien n'a pu arriver, on ne le relit pas (et on ne
    # le réveille pas). Compteurs en mémoire (services/disk_activity.py).
    if not disk_activity.changed("photos:inbox", os.path.join(real, INBOX)):
        return 0
    now = now or time.time()
    index = _index()
    arrived, waiting = {}, set()
    for relative, info in _walk(os.path.join(real, INBOX)).items():
        relative = os.path.join(INBOX, relative)
        known = index.get(relative)
        if known and known["size"] == info.st_size and known["mtime"] == int(info.st_mtime):
            continue
        if _stable(info, now):
            arrived[relative] = info
        else:
            waiting.add(photos_media.group_key(relative))
    # une Live Photo dont la vidéo arrive encore : le déclic attend d'être entier
    arrived = {key: info for key, info in arrived.items() if photos_media.group_key(key) not in waiting}
    if waiting:
        disk_activity.forget("photos:inbox")  # des photos encore en train d'arriver : on repasse quand même
    if not arrived:
        return 0
    groups = collections.defaultdict(dict)
    for relative, info in arrived.items():
        index[relative] = _record(real, relative, info)
        groups[photos_media.group_key(relative)][relative] = index[relative]
    by_hash = collections.defaultdict(set)
    for relative, entry in index.items():
        by_hash[entry["hash"]].add(relative)
    restored = {item["path"] for item in _read()["discarded"]}  # remis de la corbeille : on le garde
    discarded = 0
    for members in groups.values():
        if not restored & set(members) and _duplicate_group(by_hash, members):
            _discard(list(members), index, by_hash)
            discarded += len(members)
    _save_index(index)
    photos_deposits.notify([relative for relative in arrived if relative in index])  # proposées par des proches
    return discarded


# ---------------------------------------------------------------- aux heures de travail : index et relecture
def _scan(real, index, deadline):
    """Met l'index à jour pour tout le dossier : fichiers ajoutés ou changés à la main, fichiers partis."""
    present = _walk(real)
    for relative in [relative for relative in index if relative not in present]:
        index.pop(relative)
    for relative, info in present.items():
        if time.time() > deadline:
            return False
        known = index.get(relative)
        if known and known["size"] == info.st_size and known["mtime"] == int(info.st_mtime):
            continue
        if _stable(info, time.time()):
            index[relative] = _record(real, relative, info)
    return True


def _verify(real, index, deadline):
    """Relit chaque fichier inchangé (même taille, même date) : une empreinte différente = fichier abîmé."""
    damaged = []
    oldest_first = sorted(index.items(), key=lambda item: item[1].get("checked", 0))
    for relative, entry in oldest_first:
        if time.time() > deadline:
            return damaged, False
        if time.time() - entry.get("checked", 0) < VERIFY_EVERY:
            continue
        path = os.path.join(real, relative)
        try:
            info = os.stat(path)
            if info.st_size == entry["size"] and int(info.st_mtime) == entry["mtime"]:
                if photos_media.fingerprint(path) != entry["hash"]:
                    damaged.append(relative)
        except OSError:
            continue
        entry["checked"] = int(time.time())
    return damaged, True


def _background(real):
    try:
        deadline = time.time() + 50 * 60  # au plus 50 minutes d'affilée : la suite au tour d'après
        index = _index()
        from services import photos_cleanup  # le Ménage lit ce module : import à la demande

        scanned = _scan(real, index, deadline)
        prepared = photos_cleanup.prepare(real, index, deadline) if scanned else False
        damaged, verified = _verify(real, index, deadline) if prepared and not _job.get("now") else ([], False)
        _save_index(index)
        with _lock:
            state = _read()
            if scanned:
                state["scanned"] = int(time.time())
            if verified:
                state["verified"] = int(time.time())
            if damaged:
                state["damaged"] = sorted(set(state["damaged"]) | set(damaged))
            _write(state)
        if damaged:
            notifications.send(
                "backups",
                "Photos abîmées",
                f"{len(damaged)} fichier(s) ont changé sans que personne n'y touche : à reprendre de la sauvegarde.",
                "/#/photos",
                force=True,
                family="backups",
            )
    finally:
        _job.update(running=False, now=False)


def watch():
    if config.DEMO or not is_enabled() or _job["running"] or not heavy_hours.is_now():
        return
    state = _read()
    if time.time() - state.get("scanned", 0) < SCAN_EVERY and time.time() - state.get("verified", 0) < SCAN_EVERY:
        return
    real = root_real()
    if real is None:
        return
    _job["running"] = True
    threading.Thread(target=_background, args=(real,), daemon=True).start()


def preparing():
    return _job["running"]


def prepare_now():
    """« Préparer le ménage maintenant » : l'index et les empreintes d'image tout de suite, sans attendre les heures
    de travail (c'est toi qui le demandes) ; la relecture complète, elle, attend toujours ses heures."""
    real = root_real()
    if real is None or _job["running"]:
        return {"running": _job["running"]}
    _job.update(running=True, now=True)
    threading.Thread(target=_background, args=(real,), daemon=True).start()
    return {"running": True}


# ---------------------------------------------------------------- l'écran
def overview():
    state = _read()
    real = root_real()
    index = _index()
    years = collections.Counter()
    sizes = collections.Counter()
    undated = []
    inbox = 0
    for relative, entry in index.items():
        year = (entry.get("taken") or "")[:4] or "Sans date"
        years[year] += 1
        sizes[year] += entry["size"]
        if relative.startswith(INBOX + os.sep) and photos_deposits.is_waiting(relative):
            inbox += 1
            if not entry.get("taken") and photos_media.kind(relative) != "video":
                undated.append(relative.replace(os.sep, "/"))
    space = shutil.disk_usage(real) if real else None
    return {
        "enabled": is_enabled(),
        "root": state["root"],
        "inbox": inbox,
        "files": len(index),
        "size": sum(entry["size"] for entry in index.values()),
        "years": [
            {"year": year, "count": years[year], "size": sizes[year]}
            for year in sorted(years, key=lambda year: (year == "Sans date", year), reverse=False)
        ],
        "undated": sorted(undated)[:100],
        "undated_count": len(undated),
        "discarded": state["discarded"][:30],
        "damaged": state["damaged"],
        "free": space.free if space else None,
        "scanned": state.get("scanned"),
        "verified": state.get("verified"),
        "running": _job["running"],
    }
