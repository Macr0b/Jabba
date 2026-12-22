"""Copier sur une clé : une clé USB (ou un disque) branchée sur le serveur reçoit une copie de dossiers choisis.

Comme Time Machine, en plus simple : un bouton, et la date de la dernière copie bien en vue.
- La première fois, tout est copié ; ensuite seulement ce qui manque ou a changé (même nom, même taille,
  même date à 2 secondes près : les clés en exFAT ou FAT arrondissent les dates).
- Rien n'est jamais effacé des copies : une photo retirée du serveur y reste (c'est un filet).
- Une sélection « À imprimer » (services/photos_print.py) va à part, dans « Jabba - À imprimer/<nom> » : ce
  dossier-là est refait à chaque fois (une photo retirée de la sélection ne doit pas partir au tirage), et les
  photos que les bornes ne lisent pas (HEIC, PNG…) y deviennent des JPEG.
- Avant de commencer, la place libre est vérifiée : pas de copie à moitié.
- Chaque fichier copié est relu et comparé à l'original (empreinte) : « vérifiée » veut dire relue.
- La clé, ajoutée toute seule en lecture seule, n'est ouverte en écriture que le temps de la copie.
Les copies vont dans « Jabba - Copies/<nom du dossier> » sur la clé ; les caractères refusés par les clés
(« : * ? " < > | \\ ») deviennent « _ ». La clé reste lisible sur n'importe quel ordinateur : jamais chiffrée.

Sommaire :
  TARGET, PRINT_TARGET         : le dossier des copies, celui des sélections à imprimer, sur la clé
  keys()                       : les clés branchées, leur place libre et leur dernière copie
  start(disk, folders, who)    : lance la copie (ValueError si impossible) ; renvoie l'état du travail
  start_print(disk, name, files, who) : copie une sélection à imprimer ([(chemin, nom sur la clé, à convertir)])
  job()                        : l'état de la copie en cours ou de la dernière
  interne : _read, _write, _demo_key, _sources, _safe, _plan, _same, _copy, _ffmpeg_jpeg, _convert, _run,
            _open_for_writing,
            _key_path, _check_room, _launch
"""

import os
import re
import shutil
import subprocess
import threading
import time

import config
from host import commands
from services import activity_log, disk_browser, files_source, json_files, photos_media, sandbox

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "copies-sur-cle.json")
TARGET = "Jabba - Copies"
PRINT_TARGET = "Jabba - À imprimer"
PILLOW_READS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}
CONVERTED_GROWTH = 3  # un HEIC devenu JPEG pèse jusqu'à trois fois plus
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
                    todo.append({"origin": origin, "copy": copy, "size": info.st_size, "convert": False})
    return todo, sum(item["size"] for item in todo)


def _same(info, copy):
    try:
        other = os.stat(copy)
    except OSError:
        return False
    return other.st_size == info.st_size and abs(other.st_mtime - info.st_mtime) <= 2


def _copy(item):
    """Copie le contenu et la date (pas les droits : une clé exFAT ou FAT n'en a pas). Renvoie l'empreinte
    attendue de la copie : celle de l'original, ou celle du JPEG fabriqué."""
    origin, copy = item["origin"], item["copy"]
    os.makedirs(os.path.dirname(copy), exist_ok=True)
    temporary = copy + ".jabba-en-cours"
    if item["convert"]:
        with open(temporary, "wb") as file:
            file.write(_convert(origin, item.get("frame")))
    else:
        shutil.copyfile(origin, temporary)
    expected = photos_media.fingerprint(temporary if item["convert"] else origin)
    info = os.stat(origin)
    os.utime(temporary, (info.st_atime, info.st_mtime))
    os.replace(temporary, copy)
    return expected


def _ffmpeg_jpeg(origin):
    """Un JPEG de pleine définition, par ffmpeg sans droits (HEIC, PNG, WebP…), remis droit."""
    try:
        with sandbox.open_input({"entry": origin}) as (arguments, descriptors):
            done = sandbox.run(
                ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", *arguments, "-frames:v", "1"]
                + ["-f", "mjpeg", "-q:v", "2", "-"],
                descriptors,
                capture_output=True,
                timeout=300,
            )
    except (RuntimeError, subprocess.SubprocessError) as error:
        raise OSError(f"« {os.path.basename(origin)} » n'a pas pu devenir un JPEG.") from error
    if done.returncode != 0 or not done.stdout:
        raise OSError(f"« {os.path.basename(origin)} » n'a pas pu devenir un JPEG.")
    return done.stdout


def _convert(origin, frame=None):
    """Les octets du JPEG pour la borne : `frame` = (rapport, x, y) recadre au format du tirage."""
    if not frame:
        return _ffmpeg_jpeg(origin)
    if os.path.splitext(origin)[1].lower() in PILLOW_READS:
        with open(origin, "rb") as file:
            data = file.read()
    else:
        data = _ffmpeg_jpeg(origin)  # HEIC… : d'abord un JPEG droit
    try:
        return sandbox.print_frame(data, *frame)
    except (RuntimeError, subprocess.SubprocessError) as error:
        raise OSError(f"« {os.path.basename(origin)} » n'a pas pu être recadrée.") from error


def _open_for_writing(path, writable):
    if config.DEMO:
        return 0
    return commands.run_action("key_write", path=path, writable=writable)[0]


def _run(name, key, todo, who, fresh=None, on_done=None):
    """La copie, en fond. `fresh` : un dossier de la clé à vider d'abord (celui d'une sélection à imprimer)."""
    opened = False
    try:
        if _open_for_writing(key, True) != 0:
            raise OSError("La clé n'a pas pu être ouverte en écriture.")
        opened = True
        if fresh:
            shutil.rmtree(fresh, ignore_errors=True)
        expected = []
        for item in todo:
            _job["current"] = os.path.basename(item["origin"])
            expected.append(_copy(item))
            _job["done"] += item["size"]
            _job["files"] += 1
        _job["state"] = "verifying"
        for index, item in enumerate(todo):
            _job["verified"] = index
            if photos_media.fingerprint(item["copy"]) != expected[index]:
                raise OSError(f"La copie de « {os.path.basename(item['origin'])} » ne correspond pas à l'original.")
        _job["verified"] = len(todo)
        os.sync()
        if not fresh:  # « Dernière copie » parle de la copie de sécurité, pas d'une sélection à imprimer
            with _lock:
                state = _read()
                state[name] = {"t": int(time.time()), "folders": _job["folders"], "files": _job["files"]}
                _write(state)
        _job["state"] = "done"
        if on_done:
            on_done()
        activity_log.record("disk", f"Copie sur « {name} » : {_job['files']} fichier(s) copiés et vérifiés", who)
    except OSError as error:
        _job.update(state="failed", error=str(error)[:300])
        activity_log.record("disk", f"Copie sur « {name} » arrêtée : {error}"[:300], who)
    finally:
        if opened:
            _open_for_writing(key, False)
        _job["ended"] = int(time.time())


def _key_path(disk):
    """Le chemin de la clé branchée, et sa place libre (ValueError si elle n'est plus là)."""
    available = {item["name"]: item for item in keys()}
    if disk not in available:
        raise ValueError("Cette clé n'est plus branchée.")
    key = _demo_key()[disk] if config.DEMO else files_source.disk_path(disk)
    return key, available[disk]["free"]


def _check_room(total, free):
    if total > free - 50 * 1024**2:
        raise ValueError(
            f"Pas assez de place sur la clé : il faut {total / 1024**3:.1f} Go, elle a {free / 1024**3:.1f} Go de libre."
        )


def _launch(disk, key, todo, total, folders, who, fresh=None, on_done=None):
    _job.clear()
    _job.update(
        state="copying",
        disk=disk,
        folders=folders,
        total=total,
        done=0,
        files=0,
        count=len(todo),
        verified=0,
        started=int(time.time()),
    )
    threading.Thread(target=_run, args=(disk, key, todo, who, fresh, on_done), daemon=True).start()


def start(disk, folders, who=None):
    with _lock:
        if _job.get("state") in ("copying", "verifying"):
            raise ValueError("Une copie est déjà en cours.")
        key, free = _key_path(disk)
        sources = _sources(folders)
        inside = os.path.realpath(key) + os.sep
        if any((os.path.realpath(real) + os.sep).startswith(inside) for _, real in sources):
            raise ValueError("Ce dossier est déjà sur la clé : choisis-en un du serveur.")
        todo, total = _plan(sources, key)
        _check_room(total, free)
        _launch(disk, key, todo, total, [path for path, _ in sources], who)
    return job()


def start_print(disk, name, files, who=None, on_done=None):
    """Une sélection à imprimer : `files` = [(chemin sur le serveur, nom sur la clé, à convertir en JPEG,
    cadrage (rapport, x, y) ou None)]. `on_done()` : appelé quand la copie est vérifiée."""
    with _lock:
        if _job.get("state") in ("copying", "verifying"):
            raise ValueError("Une copie est déjà en cours.")
        key, free = _key_path(disk)
        folder = os.path.join(key, PRINT_TARGET, _safe(name))
        todo = [
            {
                "origin": origin,
                "copy": os.path.join(folder, _safe(target)),
                "size": os.path.getsize(origin),
                "convert": convert,
                "frame": frame,
            }
            for origin, target, convert, frame in files
        ]
        total = sum(item["size"] * (CONVERTED_GROWTH if item["convert"] else 1) for item in todo)
        _check_room(total, free)
        _launch(disk, key, todo, total, [f"{PRINT_TARGET}/{name}"], who, fresh=folder, on_done=on_done)
    return job()


def job():
    return dict(_job)
