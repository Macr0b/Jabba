"""Les miroirs de disques (RAID de Linux, mdadm) : leur état, et les gestes pour remplacer un disque.

Un miroir écrit chaque fichier sur deux disques : si l'un lâche, le serveur continue sur l'autre. Jabba lit l'état
dans le noyau, sans jamais réveiller les disques ; la surveillance et la vérification mensuelle sont dans
services/raid_watch.py. Universel : tout serveur avec un miroir (créé par le script d'installation, ou déjà là).

États d'un miroir (« health ») :
  ok          : tous les disques sont là ;
  checking    : vérification mensuelle en cours (tout va bien, elle relit les deux disques) ;
  rebuilding  : un disque neuf se remplit (le miroir est fragile jusqu'à la fin) ;
  reshaping   : passage en RAID 6 en cours (services/raid_grow.py) : le serveur reste utilisable ;
  degraded    : il manque un disque, ou un disque est en panne : à remplacer ;
  failed      : plus aucun disque sain (ne devrait jamais arriver sans alerte avant).

Sommaire :
  parse(output)              : la sortie de l'action raid_state → [miroir, …]
  arrays()                   : les miroirs du serveur (lus au plus toutes les 30 s), [] en démonstration si aucun
  member_disks()             : {disque entier: miroir} des disques qui font partie d'un miroir (« sdb »: « md0 »)
  replacement_candidates()   : les disques internes libres, assez grands pour remplacer un membre
  add_disk(array, dev, who)  : ajoute le disque neuf (reconstruction en fond)
  retire(array, part, who)   : retire un disque qui faiblit, avant de le remplacer
  forget_state()             : l'état sera relu à la prochaine demande (après un geste)
  interne : CACHE_SECONDS, _STATE, _member_role, _sync, _health, _array, _demo, _find
"""

import json
import time

import config
from host import commands
from services import activity_log
from services.service_error import ServiceError

CACHE_SECONDS = 30
_STATE = {"at": 0.0, "arrays": []}


def _member_role(value):
    if value == "faulty":
        return "faulty"
    if value == "spare":
        return "spare"
    return "active" if value.isdigit() else "unknown"


def _sync(values):
    """Ce que fait le miroir en fond : rien, vérification, reconstruction ; et où il en est (0 à 1)."""
    action = values.get("SYS_sync_action", "idle")
    done = values.get("SYS_sync_completed", "none")
    progress = None
    if "/" in done:
        current, total = (int(part) for part in done.split("/"))
        progress = round(current / total, 4) if total else None
    return {"action": action, "progress": progress}


def _health(array):
    active = sum(member["role"] == "active" for member in array["members"])
    if active == 0:
        return "failed"
    if array["sync"]["action"] in ("recover", "resync") and array["degraded"]:
        return "rebuilding"
    if array["degraded"] or active < array["devices"]:
        return "degraded"
    if array["sync"]["action"] == "reshape":
        return "reshaping"
    if array["sync"]["action"] == "check":
        return "checking"
    return "ok"


def _array(name, values):
    members, sizes = [], []
    for key, value in values.items():
        if key.startswith("MD_DEVICE_") and key.endswith("_ROLE"):
            partition = values.get(key.replace("_ROLE", "_DEV"), "")
            short = partition.removeprefix("/dev/")
            sizes.append(int(values.get(f"MEMBER_SIZE_{short}", "0") or 0))
            members.append(
                {
                    "partition": partition,
                    "disk": values.get(f"MEMBER_DISK_{short}", short),
                    "role": _member_role(value),
                }
            )
    array = {
        "name": name,
        "level": values.get("MD_LEVEL", ""),
        "devices": int(values.get("MD_DEVICES", "0") or 0),
        "uuid": values.get("MD_UUID", ""),
        "metadata": values.get("MD_METADATA", ""),
        "size": int(values.get("SYS_size", "0") or 0),
        "disk_size": min((size for size in sizes if size), default=0),
        "members": sorted(members, key=lambda member: member["partition"]),
        "degraded": values.get("SYS_degraded", "0") not in ("0", ""),
        "mismatch": int(values.get("SYS_mismatch_cnt", "0") or 0),
        "sync": _sync(values),
    }
    array["missing"] = max(0, array["devices"] - sum(m["role"] in ("active",) for m in array["members"]))
    array["health"] = _health(array)
    return array


def parse(output):
    arrays, name, values = [], None, {}
    for line in output.splitlines() + ["ARRAY="]:
        key, _, value = line.strip().partition("=")
        if key == "ARRAY":
            if name and values.get("MD_LEVEL", "").startswith("raid"):
                arrays.append(_array(name, values))
            name, values = value, {}
        elif name and key:
            values[key] = value
    return arrays


def _demo():
    from services.demo_data import RAID

    return [dict(array) for array in RAID]


def arrays(fresh=False):
    if config.DEMO:
        return _demo()
    if fresh or time.time() - _STATE["at"] > CACHE_SECONDS:
        code, output, _ = commands.run_action("raid_state")
        _STATE.update(at=time.time(), arrays=parse(output) if code == 0 else [])
    return _STATE["arrays"]


def member_disks():
    return {member["disk"]: array["name"] for array in arrays() for member in array["members"]}


def replacement_candidates():
    """Disques internes (pas USB) sans partition montée ni miroir, hors système : ceux qu'on peut ajouter."""
    if config.DEMO:
        return [
            {"device": "/dev/sdd", "size": 4000787030016, "model": "Disque neuf"},
            {"device": "/dev/sde", "size": 4000787030016, "model": "Disque neuf"},
        ]
    code, output, _ = commands.run_action("disk_tree")
    if code != 0:
        return []
    members = member_disks()
    found = []
    for disk in json.loads(output).get("blockdevices", []):
        children = disk.get("children") or []
        busy = any(child.get("mountpoint") or child.get("fstype") == "linux_raid_member" for child in children)
        if disk.get("type") != "disk" or disk.get("tran") == "usb" or disk["name"] in members or busy:
            continue
        if disk.get("mountpoint") or disk["name"].startswith(("loop", "zram", "nvme", "mmcblk")):
            continue
        found.append({"device": "/dev/" + disk["name"], "size": int(disk.get("size") or 0), "model": disk.get("model")})
    return found


def _find(name):
    for array in arrays(fresh=True):
        if array["name"] == name:
            return array
    raise ServiceError(404, "Miroir introuvable.")


def add_disk(name, device, who):
    array = _find(name)
    if device not in [candidate["device"] for candidate in replacement_candidates()]:
        raise ServiceError(400, "Ce disque ne peut pas rejoindre le miroir (déjà utilisé, ou externe).")
    code, output, error = commands.run_action("raid_add", array=array["name"], device=device)
    if code != 0:
        raise ServiceError(409, (error or output).strip()[:200] or "Le miroir a refusé ce disque.")
    activity_log.record("disk", f"Miroir {name} : disque neuf {device} ajouté, reconstruction lancée", who)
    forget_state()
    return {"ok": True, "partition": output.strip()}


def retire(name, partition, who):
    array = _find(name)
    if partition not in [member["partition"] for member in array["members"]]:
        raise ServiceError(404, "Ce disque ne fait pas partie du miroir.")
    code, output, error = commands.run_action("raid_retire", array=array["name"], partition=partition)
    if code != 0:
        raise ServiceError(409, (error or output).strip()[:200] or "Retrait impossible.")
    activity_log.record("disk", f"Miroir {name} : {partition} retiré (à remplacer)", who)
    forget_state()
    return {"ok": True}


def forget_state():
    _STATE["at"] = 0.0
