"""Arrêter les disques USB quand ils ne servent pas, et savoir qui les réveille (écran Disques).

Comme hd-idle (la référence sous Linux) : Jabba voit qu'un disque ne sert pas à ses compteurs de lectures et
d'écritures (en mémoire, /sys/block : les lire ne le réveille pas) ; après MINUTES sans mouvement, il lui
envoie l'ordre d'arrêt ATA (hdparm -y), puis, si le boîtier l'ignore, l'ordre SCSI (sg_start, sdparm),
que beaucoup de boîtiers USB comprennent mieux. Le prochain accès le relance (3 à 5 secondes d'attente).

Activé de base pour chaque disque USB, sauf si tu l'as coupé. La première fois, c'est un essai : si aucun
des deux ordres ne marche, Jabba laisse ce disque allumé, le note et te prévient (rien ne casse).

« Qui réveille ce disque ? » : quand un disque arrêté (ou au repos depuis MINUTES) se remet à lire ou à
écrire, Jabba note l'heure et les programmes qui s'en servent à cet instant (et leur outil : Jellyfin,
Nextcloud, la sauvegarde…), lus dans /proc. Les 30 derniers réveils, par disque.

Sommaire :
  MINUTES, KEEP_WAKES
  device_of(path)       : le disque entier (/dev/sdb) qui porte ce dossier, ou None
  settings()            : {nom du disque: True} : les disques à arrêter (activés ou en essai)
  status(name)          : {sleeps, trial, refused, asleep, idle_since, wakes}
  try_sleep(name, who)  : l'essai tout de suite : arrêt ; s'il dort, le réglage est gardé
  stop(name, who)       : ne plus l'arrêter
  watch(now)            : chaque minute : arrête ceux qui ne servent plus, note qui réveille
  interne : _activity, _read, _write, _SEEN, SYS_DISKS, TOOLS, _usb_disks, _who, _record_wake, _standby,
            _sdparm_ready, _first_try_failed
"""

import os
import time

import config
from host import commands
from services import activity_log, disk_activity, files_source, json_files, notifications
from services.service_error import ServiceError

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "disques-arret.json")
WAKES_FILE = os.path.join(DATA_DIR, "disques-reveils.json")
MINUTES = 20
KEEP_WAKES = 30
SYS_DISKS = "/sys/block"
# Le nom d'un conteneur -> l'outil, pour une phrase lisible (« Jellyfin », pas « jellyfin-1 »).
TOOLS = {
    "jellyfin": "Jellyfin",
    "nextcloud": "Nextcloud",
    "immich": "Immich",
    "jabba": "Jabba",
    "qbittorrent": "Téléchargements",
    "transmission": "Téléchargements",
    "clamav": "Antivirus",
    "restic": "Sauvegarde",
}
_SEEN = {}  # disque -> {"counters": (lus, écrits), "since": dernier mouvement, "asleep": bool}
_STATE = {"sdparm": None}


def _read():
    return json_files.load(FILE)


def _write(data):
    json_files.save(FILE, data)


def _usb_disks():
    """{nom: /dev/sdX} des disques externes branchés et montés."""
    found = {}
    for name, path in files_source.known_disks().items():
        device = device_of(path)
        if device:
            found[name] = device
    return found


def settings():
    """Les disques à arrêter : activés (True), ou jamais réglés (l'essai se fera tout seul)."""
    data = _read()
    names = set(files_source.known_disks()) if not config.DEMO else set(data)
    return {name: True for name in names if data.get(name, "essai") in (True, "essai")}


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


def status(name):
    data = _read()
    value = data.get(name, "essai")
    device = None
    try:
        device = device_of(files_source.disk_path(name))
    except ServiceError:
        pass
    seen = _SEEN.get(device) or {}
    return {
        "sleeps": value in (True, "essai"),
        "trial": value == "essai",
        "refused": value.get("refused") if isinstance(value, dict) else None,
        "asleep": bool(seen.get("asleep")),
        "idle_since": seen.get("since"),
        "wakes": json_files.load(WAKES_FILE).get(name, [])[-KEEP_WAKES:][::-1],
    }


def _sdparm_ready():
    """L'outil de l'ordre SCSI est posé une fois, la première fois qu'on en a besoin."""
    if _STATE["sdparm"] is None:
        _STATE["sdparm"] = commands.run_action("install_sdparm")[0] == 0
    return _STATE["sdparm"]


def _standby(device):
    """L'ordre d'arrêt ; renvoie vrai s'il a été compris (ATA ou SCSI)."""
    if config.DEMO:
        return True
    _sdparm_ready()
    code, output, _ = commands.run_action("disk_standby", device=device)
    return code == 0 and "standby" in output


def try_sleep(name, who):
    device = device_of(files_source.disk_path(name))
    if config.DEMO:
        device = device or "/dev/sdb"
    if not device:
        raise ValueError("Ce disque n'est pas un disque USB que Jabba sait arrêter.")
    if not _standby(device):
        raise ValueError(
            "Ce disque n'a accepté aucun ordre d'arrêt (son boîtier ne le permet pas) : il reste allumé, comme avant."
        )
    data = _read()
    data[name] = True
    _write(data)
    activity_log.record("disk", f"{name} : s'arrête après {MINUTES} minutes sans servir", who)
    return {"asleep": True}


def stop(name, who):
    data = _read()
    data[name] = False  # coupé par toi : plus d'essai automatique
    _write(data)
    activity_log.record("disk", f"{name} : reste toujours allumé", who)


def _who(name):
    """Les outils (ou programmes) qui se servent du disque à cet instant."""
    try:
        code, output, _ = commands.run_action("disk_users", path=files_source.disk_path(name))
    except Exception:  # noqa: BLE001 — sans réponse, le réveil est noté quand même
        return []
    found = []
    for line in output.splitlines() if code == 0 else []:
        program, _, container = line.partition(" ")
        tool = next((label for key, label in TOOLS.items() if key in container.lower()), None)
        label = tool or (program if container in ("", "-") else f"{program} ({container})")
        if label not in found:
            found.append(label)
    return found


def _record_wake(name, now, slept):
    wakes = json_files.load(WAKES_FILE)
    entry = {"t": int(now), "slept": slept, "by": _who(name)}
    wakes[name] = (wakes.get(name, []) + [entry])[-KEEP_WAKES:]
    json_files.save(WAKES_FILE, wakes)


def _first_try_failed(name):
    data = _read()
    data[name] = {"refused": "Son boîtier n'accepte aucun ordre d'arrêt : il reste allumé."}
    _write(data)
    notifications.send(
        "disk_health",
        f"{name} ne sait pas se mettre en veille",
        "Son boîtier USB refuse les ordres d'arrêt : il reste allumé. Rien d'autre ne change.",
        "/#/disques",
        family="disk",
    )


def watch(now=None):
    now = time.time() if now is None else now
    if config.DEMO:
        return
    wanted, data = settings(), _read()
    for name, device in _usb_disks().items():
        counters = _activity(device)
        if not counters:
            continue
        seen = _SEEN.get(device)
        if not seen or seen["counters"] != counters:
            if seen and (seen["asleep"] or now - seen["since"] >= MINUTES * 60):
                _record_wake(name, now, seen["asleep"])  # il dormait (ou se reposait) : qui l'a réveillé ?
            _SEEN[device] = {"counters": counters, "since": now, "asleep": False}
        elif name in wanted and not seen["asleep"] and now - seen["since"] >= MINUTES * 60:
            seen["asleep"] = _standby(device)
            seen["counters"] = _activity(device) or counters  # l'ordre lui-même ne compte pas comme un réveil
            if data.get(name, "essai") == "essai":
                if seen["asleep"]:
                    data[name] = True
                    _write(data)
                    activity_log.record("disk", f"{name} : se met en veille tout seul après {MINUTES} minutes")
                else:
                    _first_try_failed(name)
