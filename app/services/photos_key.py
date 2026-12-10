"""Copier sur une clé : une clé USB (ou un disque) branchée sur le serveur reçoit une copie de dossiers choisis.

Comme Time Machine, en plus simple : un bouton, et la date de la dernière copie bien en vue.
- La première fois, tout est copié ; ensuite seulement ce qui manque ou a changé (même nom, même taille,
  même date à 2 secondes près : les clés en exFAT ou FAT arrondissent les dates).
- Rien n'est jamais effacé de la clé : une photo retirée du serveur y reste (c'est un filet).
- Avant de commencer, la place libre est vérifiée : pas de copie à moitié.
- Chaque fichier copié est relu et comparé à l'original (empreinte) : « vérifiée » veut dire relue.
- La clé, ajoutée toute seule en lecture seule, n'est ouverte en écriture que le temps de la copie.
Les copies vont dans « Jabba - Copies/<nom du dossier> » sur la clé ; les caractères refusés par les clés
(« : * ? " < > | \\ ») deviennent « _ ». La clé reste lisible sur n'importe quel ordinateur : jamais chiffrée.

Sommaire :
  TARGET                       : le dossier des copies sur la clé
  keys()                       : les clés branchées, leur place libre et leur dernière copie
  start(disk, folders, who)    : lance la copie (ValueError si impossible) ; renvoie l'état du travail
  job()                        : l'état de la copie en cours ou de la dernière
  interne : _read, _write, _demo_key, _sources, _safe, _plan, _same, _copy, _run, _open_for_writing
"""

import os
import re
import shutil
import threading
import time

import config
from host import commands
from services import activity_log, disk_browser, files_source, json_files, photos_media

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "copies-sur-cle.json")
TARGET = "Jabba - Copies"
REFUSED = re.compile(r'[:*?"<>|\\\x00-\x1f]')
_job = {}
_lock = threading.Lock()


def _read():
    return json_files.load(STATE_FILE, {})


def _write(state):
    json_files.save(STATE_FILE, state)


def _demo_key():
    """En démo : une « clé » dans le dossier des données, pour essayer sans rien brancher."""
    path = os.path.join(DATA_DIR, "cle-demo")
    os.makedirs(path, exist_ok=True)
    return {"Clé de démo": path}


def keys():
    plugged = _demo_key() if config.DEMO else {}
    if not config.DEMO:
        known = files_source.known_disks()
        plugged = {name: known[name] for name in files_source.plugged_disks() if name in known}
    last = _read()
    found = []
    for name, path in sorted(plugged.items()):
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        found.append({"name": name, "free": usage.free, "total": usage.total, "last": last.get(name)})
    return found


def _sources(folders):
    """Les dossiers choisis (chemins de Fichiers) -> chemins sur le serveur ; jamais une clé vers elle-même."""
    disks = ({**disk_browser.roots(), **files_source.known_disks()}, set())
    found = []
    for folder in folders:
        path = "/".join(part for part in str(folder or "").split("/") if part and part not in (".", ".."))
        try:
            real, _ = disk_browser.resolve(path, *disks)
        except disk_browser.Refusal:
            real = None
        if not real or not os.path.isdir(real):
            raise ValueError(
                f"Dossier introuvable : « {path} ». Jabba copie les dossiers de « Mes dossiers » et des disques "
                "(pas ceux rangés à l'intérieur de Nextcloud)."
            )
        found.append((path, real))
    if not found:
        raise ValueError("Choisis au moins un dossier à copier.")
    return found


def _safe(part):
    return REFUSED.sub("_", part).rstrip(" .") or "_"


def _plan(sources, key):
    """Ce qu'il faut copier : [(origine, copie, taille)], et la taille totale."""
    todo, names = [], set()
    for path, real in sources:
        name = _safe(path.rsplit("/", 1)[-1])
        while name in names:
            name += " (2)"
        names.add(name)
        for folder, folders, files in os.walk(real):
            folders[:] = [item for item in folders if not item.startswith(".")]
            relative = os.path.relpath(folder, real)
            parts = [] if relative == "." else [_safe(part) for part in relative.split(os.sep)]
            for file_name in files:
                origin = os.path.join(folder, file_name)
                if file_name.startswith(".") or os.path.islink(origin) or not os.path.isfile(origin):
                    continue
                copy = os.path.join(key, TARGET, name, *parts, _safe(file_name))
                info = os.stat(origin)
                if not _same(info, copy):
                    todo.append((origin, copy, info.st_size))
    return todo, sum(size for _, _, size in todo)


def _same(info, copy):
    try:
        other = os.stat(copy)
    except OSError:
        return False
    return other.st_size == info.st_size and abs(other.st_mtime - info.st_mtime) <= 2


def _copy(origin, copy):
    """Copie le contenu et la date (pas les droits : une clé exFAT ou FAT n'en a pas)."""
    os.makedirs(os.path.dirname(copy), exist_ok=True)
    temporary = copy + ".jabba-en-cours"
    shutil.copyfile(origin, temporary)
    info = os.stat(origin)
    os.utime(temporary, (info.st_atime, info.st_mtime))
    os.replace(temporary, copy)


def _open_for_writing(path, writable):
    if config.DEMO:
        return 0
    return commands.run_action("key_write", path=path, writable=writable)[0]


def _run(name, key, todo, who):
    opened = False
    try:
        if _open_for_writing(key, True) != 0:
            raise OSError("La clé n'a pas pu être ouverte en écriture.")
        opened = True
        for origin, copy, size in todo:
            _job["current"] = os.path.basename(origin)
            _copy(origin, copy)
            _job["done"] += size
            _job["files"] += 1
        _job["state"] = "verifying"
        for index, (origin, copy, _) in enumerate(todo):
            _job["verified"] = index
            if photos_media.fingerprint(origin) != photos_media.fingerprint(copy):
                raise OSError(f"La copie de « {os.path.basename(origin)} » ne correspond pas à l'original.")
        _job["verified"] = len(todo)
        os.sync()
        with _lock:
            state = _read()
            state[name] = {"t": int(time.time()), "folders": _job["folders"], "files": _job["files"]}
            _write(state)
        _job["state"] = "done"
        activity_log.record("disk", f"Copie sur « {name} » : {_job['files']} fichier(s) copiés et vérifiés", who)
    except OSError as error:
        _job.update(state="failed", error=str(error)[:300])
        activity_log.record("disk", f"Copie sur « {name} » arrêtée : {error}"[:300], who)
    finally:
        if opened:
            _open_for_writing(key, False)
        _job["ended"] = int(time.time())


def start(disk, folders, who=None):
    with _lock:
        if _job.get("state") in ("copying", "verifying"):
            raise ValueError("Une copie est déjà en cours.")
        available = {item["name"]: item for item in keys()}
        if disk not in available:
            raise ValueError("Cette clé n'est plus branchée.")
        key = _demo_key()[disk] if config.DEMO else files_source.disk_path(disk)
        sources = _sources(folders)
        inside = os.path.realpath(key) + os.sep
        if any((os.path.realpath(real) + os.sep).startswith(inside) for _, real in sources):
            raise ValueError("Ce dossier est déjà sur la clé : choisis-en un du serveur.")
        todo, total = _plan(sources, key)
        if total > available[disk]["free"] - 50 * 1024**2:
            raise ValueError(
                f"Pas assez de place sur la clé : il faut {total / 1024**3:.1f} Go, "
                f"elle a {available[disk]['free'] / 1024**3:.1f} Go de libre."
            )
        _job.clear()
        _job.update(
            state="copying",
            disk=disk,
            folders=[path for path, _ in sources],
            total=total,
            done=0,
            files=0,
            count=len(todo),
            verified=0,
            started=int(time.time()),
        )
    threading.Thread(target=_run, args=(disk, key, todo, who), daemon=True).start()
    return job()


def job():
    return dict(_job)
