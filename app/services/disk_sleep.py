"""Arrêter les disques USB quand ils ne servent pas, et savoir qui les réveille (écran Disques).

Comme hd-idle (la référence sous Linux) : Jabba voit qu'un disque ne sert pas à ses compteurs de lectures et
d'écritures (en mémoire, /sys/block : les lire ne le réveille pas) ; après MINUTES sans mouvement, il lui
envoie l'ordre d'arrêt ATA (hdparm -y), puis, si le boîtier l'ignore, l'ordre SCSI (sg_start, sdparm),
que beaucoup de boîtiers USB comprennent mieux. Après l'ordre, Jabba vérifie qu'il dort vraiment (certains
boîtiers disent « d'accord » et laissent tourner le disque), puis toutes les 10 minutes, sans le réveiller ; un
boîtier qui le relance tout seul 3 fois en un jour : Jabba le laisse allumé et te prévient. Si le boîtier ne sait
pas dire s'il dort, l'écran le dit au lieu d'afficher « En veille ». Le prochain accès le relance (3 à 5 secondes).

Activé de base pour chaque disque USB et chaque disque d'un miroir (services/raid.py), sauf si tu l'as coupé. La première fois, c'est un essai : si aucun
des deux ordres ne marche, Jabba laisse ce disque allumé, le note et te prévient (rien ne casse).

« Qui réveille ce disque ? » : quand un disque arrêté (ou au repos depuis MINUTES) se remet à lire ou à
écrire, Jabba note l'heure et les programmes qui s'en servent à cet instant (et leur outil : Jellyfin,
Nextcloud, la sauvegarde…), lus dans /proc. Les 30 derniers réveils, par disque. Juste après un réveil, et chaque heure s'il reste allumé
alors qu'il devrait dormir, une écoute de 60 secondes dit qui s'en sert vraiment (services/disk_trace.py).
Pendant qu'il dort, une écoute continue (services/disk_wake_watch.py) attrape aussi les lectures très courtes :
au réveil, Jabba sait qui l'a réveillé, à quelle heure et dans quel dossier, au lieu de noter « inconnu ».

Sommaire :
  MINUTES, KEEP_WAKES, STORE_WAKES
  device_of(path)       : le disque entier (/dev/sdb) qui porte ce dossier, ou None
  settings()            : {nom du disque: True} : les disques à arrêter (activés ou en essai)
  status(name)          : {sleeps, trial, refused, asleep, unverified, idle_since, wakes, awake_since, listens}
  try_sleep(name, who)  : l'essai tout de suite : arrêt ; s'il dort, le réglage est gardé
  stop(name, who)       : ne plus l'arrêter
  watch(now)            : chaque minute : arrête ceux qui ne servent plus, note qui réveille
  interne : _activity, _read, _write, _SEEN, SYS_DISKS, TOOLS, LISTEN_AGAIN, _usb_disks, _who, _record_wake,
            _listen, _kept_awake, _standby, _power, _give_up_after, _restarted_by_itself, CHECK_EVERY, RESTARTS_LIMIT,
            _sdparm_ready, _first_try_failed, _path, _device_for, _mirror_disks, MIRROR, MIRROR_MOUNT, _arm_watch,
            _plugged
"""

import os
import time

import config
from host import commands
from services import (
    activity_log,
    disk_activity,
    disk_report,
    disk_trace,
    disk_wake_watch,
    files_source,
    json_files,
    nextcloud_disk_scan,
    notifications,
    raid,
)
from services.service_error import ServiceError

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "disques-arret.json")
WAKES_FILE = os.path.join(DATA_DIR, "disques-reveils.json")
MINUTES = 20
MIRROR = "Miroir"  # « Miroir md0 · sdb » : un disque d'un miroir (services/raid.py)
MIRROR_MOUNT = "/srv/data"
KEEP_WAKES = 30  # affichés dans « Qui réveille ce disque ? »
STORE_WAKES = 600  # gardés pour le bilan sur 30 jours (services/disk_report.py)
SYS_DISKS = "/sys/block"
TOOLS = disk_trace.TOOLS  # le nom d'un conteneur -> l'outil
LISTEN_AGAIN = 3600  # resté allumé alors qu'il devrait dormir : une écoute par heure au plus
CHECK_EVERY = 600  # en veille : on vérifie toutes les 10 minutes qu'il dort vraiment (sans le réveiller)
RESTARTS_LIMIT = 3  # relancé tout seul 3 fois en 24 heures : Jabba arrête d'essayer
# disque -> {"counters": (lus, écrits), "since": dernier mouvement, "asleep": bool, "awake": réveillé depuis,
#            "listened": dernière écoute}
_SEEN = {}
_STATE = {"sdparm": None, "present": None}  # present : les disques vus au passage précédent


def _read():
    return json_files.load(FILE)


def _write(data):
    json_files.save(FILE, data)


def _mirror_disks():
    """{« Miroir md0 · sdb »: /dev/sdb} : les disques d'un miroir s'endorment aussi, chacun de son côté."""
    return {f"{MIRROR} {array} · {disk}": f"/dev/{disk}" for disk, array in raid.member_disks().items()}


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
    names = (set(files_source.known_disks()) if not config.DEMO else set(data)) | set(_mirror_disks())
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
    device = _device_for(name)
    seen = _SEEN.get(device) or {}
    wakes = json_files.load(WAKES_FILE).get(name, [])
    return {
        "sleeps": value in (True, "essai"),
        "trial": value == "essai",
        "refused": value.get("refused") if isinstance(value, dict) else None,
        "asleep": bool(seen.get("asleep")),
        "unverified": seen.get("asleep") == "unverified",
        "idle_since": seen.get("since"),
        "wakes": wakes[-KEEP_WAKES:][::-1],
        "report": disk_report.summary(name, wakes),
        "awake_since": None if seen.get("asleep") else seen.get("awake"),
        "listens": disk_trace.results(name),
    }


def _sdparm_ready():
    """L'outil de l'ordre SCSI est posé une fois, la première fois qu'on en a besoin."""
    if _STATE["sdparm"] is None:
        _STATE["sdparm"] = commands.run_action("install_sdparm")[0] == 0
    return _STATE["sdparm"]


def _standby(device):
    """L'ordre d'arrêt, puis la vérification : « checked » (il dort vraiment), « unverified » (ordre accepté,
    mais son boîtier ne sait pas dire s'il dort), ou None (refusé, ou il tourne encore)."""
    if config.DEMO:
        return "checked"
    _sdparm_ready()
    code, output, _ = commands.run_action("disk_standby", device=device)
    if code != 0:
        return None
    if "unverified" in output:
        return "unverified"
    return "checked" if "standby" in output else None


def _power(device):
    """« standby », « active » ou « unknown », demandé sans le réveiller."""
    code, output, _ = commands.run_action("disk_power", device=device)
    answer = output.strip() if code == 0 else "unknown"
    return answer if answer in ("standby", "active") else "unknown"


def _give_up_after(name, seen, now, reason):
    """Un arrêt qui ne tient pas : à la 3e fois en 24 heures, Jabba le laisse allumé et te prévient
    (s'arrêter et repartir en boucle userait le disque)."""
    seen["restarts"] = [moment for moment in seen.get("restarts", []) if now - moment < 86400] + [now]
    if len(seen["restarts"]) < RESTARTS_LIMIT:
        return
    data = _read()
    data[name] = {"refused": reason + " : il reste allumé."}
    _write(data)
    notifications.send(
        "disk_health",
        f"{name} ne reste pas en veille",
        reason + ". Pour ne pas l'user à force de s'arrêter et de repartir, Jabba le laisse allumé.",
        "/#/disques",
        family="disk",
    )


def _path(name):
    if name.startswith(MIRROR):
        return MIRROR_MOUNT  # ce que le miroir porte : le disque de données
    try:
        return files_source.disk_path(name)
    except ServiceError:
        return None  # débranché entre-temps


def _device_for(name):
    """Le disque entier (/dev/sdb) d'un nom de disque, ou None s'il n'est pas là."""
    if name.startswith(MIRROR):
        return _mirror_disks().get(name)
    path = _path(name)
    return device_of(path) if path else None


def _arm_watch(name, device, now):
    """Il vient de s'endormir : l'écoute continue attrapera celui qui le réveillera."""
    path = _path(name)
    if path:
        disk_wake_watch.arm(device, path, now)


def _restarted_by_itself(name, seen, now, device=None):
    """Il devait dormir, rien ne l'a lu, et il tourne : son boîtier l'a relancé. Noté comme un réveil."""
    if device and _path(name):
        disk_wake_watch.disarm(device, _path(name))
    seen.update(asleep=False, since=now, awake=now)
    wakes = json_files.load(WAKES_FILE)
    entry = {"t": int(now), "slept": True, "by": [], "itself": True}
    wakes[name] = (wakes.get(name, []) + [entry])[-STORE_WAKES:]
    disk_report.woke(name, now)
    json_files.save(WAKES_FILE, wakes)
    _give_up_after(name, seen, now, "Son boîtier relance le disque tout seul après l'arrêt")


def try_sleep(name, who):
    device = _device_for(name)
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
        code, output, _ = commands.run_action("disk_users", path=_path(name))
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


def _record_wake(name, now, slept, device=None):
    """Le premier venu d'après l'écoute de la veille (s'il y en avait une), sinon ceux qui s'en servent encore."""
    path = _path(name)
    first = disk_wake_watch.collect(device, path) if slept and device and path else []
    wakes = json_files.load(WAKES_FILE)
    entry = {"t": int(now), "slept": slept, "by": [item["who"] for item in first] or _who(name)}
    if first:
        entry["first"] = first
    wakes[name] = (wakes.get(name, []) + [entry])[-STORE_WAKES:]
    if slept:
        disk_report.woke(name, now)
        if path:  # réveillé de toute façon : Nextcloud en profite pour relire ce disque (il ne le réveille plus)
            nextcloud_disk_scan.rescan(os.path.basename(path), now)
    json_files.save(WAKES_FILE, wakes)
    _listen(name, now, "wake")  # ce qui continue de s'en servir, dans la minute qui suit


def _listen(name, now, kind):
    try:
        disk_trace.start(name, _path(name), kind, now)
    except ServiceError:
        pass  # disque débranché entre-temps


def _kept_awake(name, seen, now):
    """Il devrait dormir (20 minutes de repos) mais quelque chose s'en sert encore : on écoute qui, une fois par heure."""
    listened = seen.get("listened")
    if now - seen.get("awake", now) >= MINUTES * 60 and (listened is None or now - listened >= LISTEN_AGAIN):
        seen["listened"] = now
        _listen(name, now, "awake")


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


def _plugged(disks):
    """Un disque qui vient d'être (re)branché tourne : Nextcloud relit tout de suite ce qui a pu y être copié
    ailleurs. Rien au premier passage après un démarrage de Jabba (le disque peut dormir)."""
    previous = _STATE["present"]
    _STATE["present"] = set(disks)
    for name in set(disks) - (previous if previous is not None else set(disks)):
        path = _path(name)
        if path:
            nextcloud_disk_scan.rescan(os.path.basename(path), force=True)


def watch(now=None):
    now = time.time() if now is None else now
    if config.DEMO:
        return
    wanted, data = settings(), _read()
    disks = _usb_disks()
    _plugged(disks)
    for name, device in {**disks, **_mirror_disks()}.items():
        counters = _activity(device)
        if not counters:
            continue
        seen = _SEEN.get(device)
        if not seen or seen["counters"] != counters:
            woke = bool(seen) and (seen["asleep"] or now - seen["since"] >= MINUTES * 60)
            if woke:
                _record_wake(name, now, bool(seen["asleep"]), device)  # il dormait (ou se reposait) : qui ?
            awake = now if woke or not seen else seen.get("awake", now)
            _SEEN[device] = {**(seen or {}), "counters": counters, "since": now, "asleep": False, "awake": awake}
            if name in wanted and not woke and seen:
                _kept_awake(name, _SEEN[device], now)
        elif seen["asleep"] == "checked" and now - seen.get("checked_at", now) >= CHECK_EVERY:
            seen["checked_at"] = now  # il devait dormir : dort-il vraiment ?
            if _power(device) == "active":
                _restarted_by_itself(name, seen, now, device)
        elif name in wanted and not seen["asleep"] and now - seen["since"] >= MINUTES * 60:
            seen["asleep"] = _standby(device)
            seen["checked_at"] = now
            seen["counters"] = _activity(device) or counters  # l'ordre lui-même ne compte pas comme un réveil
            if seen["asleep"]:
                _arm_watch(name, device, now)
                disk_report.slept(name, now)
            if data.get(name, "essai") == "essai":
                if seen["asleep"]:
                    data[name] = True
                    _write(data)
                    activity_log.record("disk", f"{name} : se met en veille tout seul après {MINUTES} minutes")
                else:
                    _first_try_failed(name)
            elif not seen["asleep"]:
                seen["since"] = now  # ordre pas pris : nouvel essai dans 20 minutes, pas chaque minute
                _give_up_after(
                    name, seen, now, "Son boîtier accepte l'ordre d'arrêt mais le disque continue de tourner"
                )
