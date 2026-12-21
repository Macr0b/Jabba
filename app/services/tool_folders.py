"""Les dossiers des outils, qu'on déménage d'un geste (comme on déplace le dossier d'un service de fichiers en ligne) : tu choisis où
il doit être, Jabba y emmène tout ce qu'il contient, puis l'outil suit (chemins des papiers, dossiers des
articles…). Rien n'est perdu : l'ancien dossier part à la corbeille (30 jours) après vérification.

Chaque outil qui range des fichiers s'inscrit dans FOLDERS (un nouvel outil : une entrée de plus, et
test_every_tool_with_a_folder le rappelle). Le déménagement :
- les deux endroits sur les disques du serveur (« Mes dossiers », un disque) : renommage instantané sur un
  même disque ; sinon copie fichier par fichier (avancement visible), vérifiée, puis l'ancien à la corbeille ;
- un des deux dans les fichiers de Nextcloud : Nextcloud déplace lui-même (WebDAV), si l'outil l'accepte.
Pendant ce temps l'outil se met en pause (busy) : rien ne s'écrit à l'ancien endroit.

Sommaire :
  FOLDERS                        : les dossiers déménageables, outil par outil
  listing()                      : [{id, name, tool, path, job}] (ceux des outils activés)
  busy(folder_id)                : vrai pendant son déménagement
  start(folder_id, parent, who)  : lance le déménagement dans `parent` (ValueError si impossible)
  interne : _papers, _photos, _photo_shares, _stock, _jobs, _clean, _real, _plan, _copy_tree, _sizes, _disk_move, _cloud_move, _run, _finish
"""

import os
import shutil
import threading
import time

import httpx

import config
from services import activity_log, disk_browser, files_source, nextcloud_files, notifications


def _papers():
    from services import papers  # papers utilise ce module : import à la demande

    return papers


def _photos():
    from services import photos

    return photos


def _photo_shares():
    from services import photos_shares

    return photos_shares


def _stock():
    from services import workshop_stock

    return workshop_stock


FOLDERS = {
    "papiers": {
        "name": "Papiers",
        "tool": "papiers",
        "page": "#/papiers",
        "cloud": False,  # Papiers lit ses fichiers sur le disque : pas dans les fichiers internes de Nextcloud
        "enabled": lambda: _papers().is_enabled(),
        "get": lambda: _papers()._read().get("root", ""),
        "set": lambda new: _papers().rebase_root(new),
    },
    "photos": {
        "name": "Photos",
        "tool": "photos",
        "page": "#/photos",
        "cloud": False,  # Jabba lit les photos sur le disque (doublons, dates, copie sur une clé)
        "enabled": lambda: _photos().is_enabled(),
        "get": lambda: _photos().root_path(),
        "set": lambda new: _photo_shares().move_root(new),  # les albums partagés suivent
    },
    "atelier": {
        "name": "Atelier : photos et documents",
        "tool": "atelier",
        "page": "#/atelier",
        "cloud": True,
        "enabled": lambda: True,
        "get": lambda: _stock()._read().get("attachments_root", ""),
        "set": lambda new: _stock().rebase_attachments(new),
    },
}

_jobs = {}  # id -> {state: copying|done|failed, done, total, error, to, started}
_lock = threading.Lock()


def _clean(path):
    return "/" + "/".join(part for part in str(path or "").split("/") if part and part not in (".", ".."))


def _real(path):
    """Le chemin sur le disque d'un dossier de Fichiers (None s'il est dans les fichiers internes de Nextcloud)."""
    try:
        real, _ = disk_browser.resolve(path.strip("/"), *_papers()._disks())
    except disk_browser.Refusal:
        return None
    return real


def listing():
    found = []
    for folder_id, entry in FOLDERS.items():
        try:
            if not entry["enabled"]():
                continue
            path = entry["get"]()
        except (OSError, ValueError, KeyError):
            continue
        job = _jobs.get(folder_id)
        found.append(
            {"id": folder_id, "name": entry["name"], "tool": entry["tool"], "page": entry["page"]}
            | {"path": _clean(path) if path else "", "job": dict(job) if job else None}
        )
    return found


def busy(folder_id):
    job = _jobs.get(folder_id)
    return bool(job and job["state"] == "copying")


def _plan(folder_id, parent):
    entry = FOLDERS.get(folder_id)
    if entry is None:
        raise KeyError("dossier")
    old = _clean(entry["get"]())
    if old == "/":
        raise ValueError("Ce dossier n'est pas encore choisi : choisis-le d'abord dans l'outil.")
    new = _clean(_clean(parent) + "/" + old.rsplit("/", 1)[1])
    if new == old:
        raise ValueError("Il est déjà là.")
    if new.startswith(old + "/"):
        raise ValueError("On ne range pas un dossier à l'intérieur de lui-même.")
    old_real, parent_real = _real(old), _real(_clean(parent))
    if parent_real is not None and not os.path.isdir(parent_real):
        raise ValueError("Ce dossier de destination n'existe pas.")
    if parent_real is not None:
        from services import papers_access

        if papers_access.in_guest_folder(parent_real):
            raise ValueError("Ce dossier est lu par les invités du Wi-Fi : choisis-en un autre.")
    disk = old_real is not None and parent_real is not None
    if not disk and (not entry["cloud"] or files_source.files_source() != "nextcloud"):
        raise ValueError("Choisis un dossier dans « Mes dossiers » ou sur un disque.")
    if disk and os.path.exists(os.path.join(parent_real, os.path.basename(old_real))):
        raise ValueError(f"Un dossier « {os.path.basename(old_real)} » existe déjà là.")
    return entry, old, new, (old_real, os.path.join(parent_real, os.path.basename(old_real))) if disk else None


def _sizes(real):
    files, total = [], 0
    for folder, _, names in os.walk(real):
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isfile(path) and not os.path.islink(path):
                files.append(path)
                total += os.path.getsize(path)
    return files, total


def _copy_tree(source, target, job):
    """Copie fichier par fichier (dates et droits gardés), l'avancement dans `job`, puis vérifie les tailles."""
    for folder, folders, names in os.walk(source):
        here = os.path.join(target, os.path.relpath(folder, source))
        os.makedirs(here, exist_ok=True)
        disk_browser.finish_upload(here)
        for name in names:
            origin = os.path.join(folder, name)
            if os.path.islink(origin) or not os.path.isfile(origin):
                continue  # les liens ne déménagent pas : rien hors du dossier n'est copié
            copy = os.path.join(here, name)
            shutil.copy2(origin, copy)
            disk_browser.finish_upload(copy)
            job["done"] += os.path.getsize(origin)
    copied, total = _sizes(target)
    if len(copied) != len(_sizes(source)[0]) or total != job["total"]:
        raise OSError("La copie ne correspond pas à l'original : rien n'a été retiré de l'ancien endroit.")


def _disk_move(old, old_real, new_real, job):
    if os.stat(old_real).st_dev == os.stat(os.path.dirname(new_real)).st_dev:
        os.rename(old_real, new_real)  # même disque : instantané
        job["done"] = job["total"]
        return
    if shutil.disk_usage(os.path.dirname(new_real)).free < job["total"] * 1.05:
        raise OSError("Pas assez de place à destination.")
    try:
        _copy_tree(old_real, new_real, job)
    except OSError:
        shutil.rmtree(new_real, ignore_errors=True)  # la copie ratée s'en va ; l'original n'a pas bougé
        raise
    disk_browser.delete(old.strip("/"), *_papers()._disks())  # l'ancien à la corbeille, 30 jours


def _cloud_move(old, new):
    """Nextcloud déplace lui-même (y compris entre ses fichiers et « Mes dossiers »)."""
    nextcloud_files.require_nextcloud()
    headers = {"Host": config.NC_HOST} if config.NC_HOST else {}
    with httpx.Client(auth=(config.NC_USER, config.NC_APP_PASSWORD), headers=headers, timeout=6 * 3600) as client:
        response = client.request(
            "MOVE",
            nextcloud_files.dav_url(old),
            headers={"Destination": nextcloud_files.dav_url(new), "Overwrite": "F"},
        )
    if response.status_code >= 400:
        raise OSError(f"Nextcloud a refusé le déplacement ({response.status_code}).")


def _finish(folder_id, entry, new, job, who, error=None):
    if not error:
        entry["set"](new)  # l'outil suit d'abord : « terminé » veut dire qu'il est déjà au nouvel endroit
    job.update(state="failed" if error else "done", error=str(error or "")[:300], ended=time.time())
    if error:
        notifications.send(
            "files", f"Déménagement de « {entry['name']} » raté", job["error"], "/#/reglages", family="file"
        )
        return
    activity_log.record("file", f"Dossier de « {entry['name']} » déménagé vers {new}", who)


def _run(folder_id, entry, old, new, disk, job, who):
    try:
        if disk:
            _disk_move(old, *disk, job)
        else:
            _cloud_move(old, new)
    except (OSError, disk_browser.Refusal, httpx.HTTPError, ValueError) as error:
        return _finish(folder_id, entry, new, job, who, getattr(error, "message", None) or error)
    _finish(folder_id, entry, new, job, who)


def start(folder_id, parent, who=None):
    with _lock:
        if busy(folder_id):
            raise ValueError("Un déménagement est déjà en cours.")
        entry, old, new, disk = _plan(folder_id, parent)
        total = _sizes(disk[0])[1] if disk else 0
        job = {"state": "copying", "done": 0, "total": total, "error": "", "to": new, "started": time.time()}
        _jobs[folder_id] = job
    threading.Thread(target=_run, args=(folder_id, entry, old, new, disk, job, who), daemon=True).start()
    return dict(job)
