"""Nextcloud laisse dormir les disques USB. De base, chaque ouverture d'un dossier d'un disque (un appareil qui se
synchronise, l'écran Fichiers) fait relire ce dossier sur le disque par Nextcloud, et le réveille. Ici, les dossiers
de Nextcloud qui sont sur un disque USB (/mnt/disques/…) ne vérifient plus rien d'eux-mêmes
(filesystem_check_changes = 0) : Nextcloud se fie à ce qu'il sait déjà.

Pour que ce qu'il sait reste juste, Jabba lui fait relire le disque quand celui-ci est réveillé de toute façon
(services/disk_sleep.py), au plus une fois toutes les RESCAN_EVERY secondes, et à chaque fois qu'il est rebranché. Un fichier
ajouté au disque ailleurs (sur un autre ordinateur) apparaît donc au plus tard au réveil suivant.

Sommaire :
  RESCAN_EVERY, CHECK_EVERY
  mounts()                 : les dossiers de Nextcloud (files_external:list), [] si Nextcloud ne répond pas
  quiet_mounts(now)        : passe les dossiers sur un disque USB en « ne jamais vérifier » (une fois par heure)
  rescan(folder, now, force) : relit en tâche de fond les dossiers de Nextcloud sur ce disque (/srv/disques/<folder>)
  interne : DISKS, _last_quiet, _last_scan, _lock, _on_disk, _scan_path, _scan
"""

import json
import threading
import time

import config
from host import commands

DISKS = "/mnt/disques/"
RESCAN_EVERY = 6 * 3600
CHECK_EVERY = 3600
_last_quiet = {"t": 0.0}
_last_scan = {}
_lock = threading.Lock()


def mounts():
    code, output, _ = commands.occ(["files_external:list", "--output=json"])
    if code != 0:
        return []
    try:
        return json.loads(output or "[]")
    except ValueError:
        return []


def _on_disk(mount, folder=None):
    datadir = str((mount.get("configuration") or {}).get("datadir") or "")
    if not datadir.startswith(DISKS):
        return False
    return folder is None or datadir == DISKS + folder or datadir.startswith(DISKS + folder + "/")


def quiet_mounts(now=None):
    now = time.time() if now is None else now
    if now - _last_quiet["t"] < CHECK_EVERY:
        return []
    _last_quiet["t"] = now
    changed = []
    for mount in mounts():
        if _on_disk(mount) and str((mount.get("options") or {}).get("filesystem_check_changes")) != "0":
            commands.occ(["files_external:option", str(mount["mount_id"]), "filesystem_check_changes", "0"])
            changed.append(mount["mount_id"])
    return changed


def _scan_path(mount):
    """Le chemin à relire, vu par un compte qui voit ce dossier (le compte relié à Jabba s'il est admin)."""
    users = mount.get("applicable_users") or []
    groups = mount.get("applicable_groups") or []
    user = config.NC_USER if (not users or "admin" in groups) and config.NC_USER else (users[0] if users else "")
    if not user:
        return None
    return f"/{user}/files/{str(mount.get('mount_point', '')).strip('/')}"


def _scan(paths):
    for path in paths:
        commands.occ(["files:scan", f"--path={path}"], timeout=3600)


def rescan(folder, now=None, force=False):
    """En fond, sans attendre ; rien si ce disque a été relu il y a moins de RESCAN_EVERY secondes (sauf `force` :
    il vient d'être rebranché, des fichiers ont pu y être copiés sur un autre ordinateur)."""
    now = time.time() if now is None else now
    with _lock:
        if not force and now - _last_scan.get(folder, 0) < RESCAN_EVERY:
            return False
        _last_scan[folder] = now
    paths = [path for path in (_scan_path(mount) for mount in mounts() if _on_disk(mount, folder)) if path]
    if paths:
        threading.Thread(target=_scan, args=(paths,), daemon=True).start()
    return bool(paths)
