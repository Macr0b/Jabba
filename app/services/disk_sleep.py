"""Arrêter un disque USB quand il ne sert pas : au choix, disque par disque (écran Disques).

Le disque interne à plateaux s'arrête déjà seul après 20 minutes (règle posée par l'installeur). Les
disques USB, eux, ne reçoivent rien de base : certains boîtiers se figent quand on leur envoie un ordre
d'arrêt. Ici, on choisit pour chaque disque, après un essai : Jabba lui envoie l'ordre d'arrêt
(« hdparm -y »), puis lui demande s'il dort (« hdparm -C », qui ne le réveille pas).
Pas de programme de plus : Jabba voit qu'un disque ne sert pas à ses compteurs de lectures et
d'écritures (en mémoire, /sys/dev/block), et l'arrête après le délai. Le prochain accès le relance
(3 à 5 secondes d'attente).

Sommaire :
  MINUTES               : délai sans lecture ni écriture avant l'arrêt
  device_of(path)       : le disque entier (/dev/sdb) qui porte ce dossier, ou None
  settings()            : {nom du disque: True} : les disques à arrêter
  try_sleep(name, who)  : l'essai : arrêt puis « dors-tu ? » ; s'il dort, le réglage est gardé
  stop(name, who)       : ne plus l'arrêter
  watch(now)            : chaque minute : arrête les disques choisis qui ne servent plus depuis MINUTES
  interne : _activity, _read, _write, _SEEN, SYS_DISKS
"""

import os
import time

import config
from host import commands
from services import activity_log, disk_activity, files_source, json_files
from services.service_error import ServiceError

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "disques-arret.json")
MINUTES = 20
SYS_DISKS = "/sys/block"
_SEEN = {}  # disque -> {"counters": (lus, écrits), "since": date du dernier mouvement, "asleep": bool}


def _read():
    return json_files.load(FILE)


def _write(data):
    json_files.save(FILE, data)


def settings():
    return {name: True for name, on in _read().items() if on}


def device_of(path):
    """/dev/sdb pour /srv/r2d2 : le montage donne la partition (8:17), /sys donne le disque qui la porte."""
    found = disk_activity.mount_of(os.path.abspath(path))
    if not found or found[1].startswith("0:"):
        return None
    real = os.path.realpath(os.path.join(disk_activity.SYS_BLOCK, found[1]))
    partition = os.path.exists(os.path.join(real, "partition"))
    disk = os.path.basename(os.path.dirname(real) if partition else real)
    return f"/dev/{disk}" if disk.startswith("sd") else None


def _activity(device):
    """(secteurs lus, secteurs écrits) du disque entier, lus en mémoire."""
    try:
        with open(os.path.join(SYS_DISKS, os.path.basename(device), "stat")) as file:
            fields = file.read().split()
        return int(fields[2]), int(fields[6])
    except (OSError, IndexError, ValueError):
        return None


def try_sleep(name, who):
    device = device_of(files_source.disk_path(name))
    if config.DEMO:
        device = device or "/dev/sdb"
    if not device:
        raise ValueError("Ce disque n'est pas un disque USB que Jabba sait arrêter.")
    code, output, _ = (0, "standby", "") if config.DEMO else commands.run_action("disk_standby", device=device)
    if code != 0 or "standby" not in output:
        raise ValueError(
            "Ce disque n'a pas accepté de s'arrêter (son boîtier ne le permet pas) : il reste allumé, comme avant."
        )
    data = _read()
    data[name] = True
    _write(data)
    activity_log.record("disk", f"{name} : s'arrête après {MINUTES} minutes sans servir", who)
    return {"asleep": True}


def stop(name, who):
    data = _read()
    data.pop(name, None)
    _write(data)
    activity_log.record("disk", f"{name} : reste toujours allumé", who)


def watch(now=None):
    now = time.time() if now is None else now
    if config.DEMO:
        return
    for name in settings():
        try:
            device = device_of(files_source.disk_path(name))
        except ServiceError:  # disque oublié : on passe
            continue
        counters = device and _activity(device)
        if not counters:
            continue
        seen = _SEEN.get(device)
        if not seen or seen["counters"] != counters:
            _SEEN[device] = {"counters": counters, "since": now, "asleep": False}
        elif not seen["asleep"] and now - seen["since"] >= MINUTES * 60:
            seen["asleep"] = True
            commands.run_action("disk_standby", device=device)
