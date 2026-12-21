"""L'écran Disques : chaque disque du serveur et ses partitions, avec leur rôle (système, données,
disque externe de Jabba…), leur place et leurs réglages.

Sommaire :
  list_disks()  : la liste des disques (lsblk), prête pour l'écran
  interne : _mounts, _context, _role, _mirror_mount, _partition, _device
"""

import json

import config
from host import commands
from services import auto_disks, disk_names, disk_sleep, files_source, measurements
from services.service_error import ServiceError

ROLES = {"/": "Système", "/boot/efi": "Démarrage", "/srv/data": "Données"}


def _mounts(nodes):
    """Tous les points de montage, à toutes les profondeurs (un miroir, chiffré ou non, est sous ses disques)."""
    found = []
    for node in nodes or []:
        if node.get("mountpoint"):
            found.append(node["mountpoint"])
        found += _mounts(node.get("children"))
    return found


def _context(tree):
    """Ce qu'il faut savoir pour chaque partition : leur place, les disques de Jabba, les disques oubliés."""
    mounted = sorted(set(_mounts(tree)))
    known = {path: name for name, path in files_source.known_disks().items()}
    # Un disque de Jabba garde ses réglages même pendant qu'il se rouvre (juste après « Écriture autorisée »).
    by_uuid = {(files_source.disk_uuid(path) or "").lower(): path for path in known}
    by_uuid.pop("", None)
    saved = auto_disks.read()
    return {
        "usage": measurements.disk_space([mount for mount in mounted if mount.startswith("/")]) if mounted else {},
        "known": known,
        "by_uuid": by_uuid,
        "auto": {disk["path"] for disk in saved["disks"]},
        "forgotten": set(saved["forgotten_items"]),
    }


def _role(mountpoint, jabba_path, context):
    if mountpoint in context["known"]:
        return "Disque externe"
    if jabba_path:
        return "Disque externe (en cours d'ouverture)"
    return ROLES.get(mountpoint, "Non utilisé" if not mountpoint else mountpoint)


def _mirror_mount(partition):
    """Pour un disque d'un miroir : le miroir (« md0 ») et là où il est ouvert (« /srv/data »), même chiffré."""
    array = next((child for child in partition.get("children") or [] if child.get("type", "").startswith("raid")), {})
    mounts = _mounts([array])
    return array.get("name"), mounts[0] if mounts else None


def _partition(partition, context):
    """Une partition à montrer, ou None (vide, mémoire d'échange, morceau de /boot)."""
    if partition.get("fstype") == "linux_raid_member":
        array, mount = _mirror_mount(partition)
        return {
            "name": partition["name"],
            "size": partition["size"],
            "type": "miroir",
            "label": array,
            "mount": mount,
            "role": f"Miroir {array or ''} · {ROLES.get(mount, mount or 'pas ouvert')}".replace("  ", " "),
            "usage": context["usage"].get(mount),
            "mirror": array,
            "jabba_disk": None,
            "forgotten": None,
            "unreadable": None,
            "technical": False,
        }
    mountpoint = partition.get("mountpoint")
    if partition.get("fstype") in (None, "swap") and not mountpoint:
        return None
    if mountpoint and mountpoint.startswith("/boot/") and mountpoint != "/boot/efi":
        return None
    uuid = (partition.get("uuid") or "").lower()
    jabba_path = mountpoint if mountpoint in context["known"] else context["by_uuid"].get(uuid)
    jabba_disk = None
    if jabba_path:
        jabba_disk = {
            "name": context["known"][jabba_path],
            "writable": files_source.is_writable(jabba_path),
            "auto": jabba_path in context["auto"],
            "sleeps": context["known"][jabba_path] in disk_sleep.settings(),
            "sleep": disk_sleep.status(context["known"][jabba_path]),
        }
    return {
        "name": partition["name"],
        "size": partition["size"],
        "type": partition.get("fstype"),
        "label": partition.get("label"),
        "mount": mountpoint,
        "role": _role(mountpoint, jabba_path, context),
        "usage": context["usage"].get(mountpoint),
        "jabba_disk": jabba_disk,
        "forgotten": uuid if uuid in context["forgotten"] and not mountpoint else None,
        "unreadable": auto_disks.UNREADABLE.get((partition.get("fstype") or "").lower()),
        "technical": disk_names.is_technical(partition),
    }


def _device(device, context):
    partitions = [_partition(partition, context) for partition in device.get("children") or []]
    return {
        "name": device["name"],
        "title": disk_names.title(device),
        "genre": disk_names.kind(device),
        "model": (device.get("model") or "").strip(),
        "size": device["size"],
        "external": disk_names.is_external(device),
        "partitions": [partition for partition in partitions if partition],
    }


def list_disks():
    if config.DEMO:
        from services.demo_data import DISKS

        return DISKS
    # Pas de réveil des disques ici : lsblk et la place se lisent sans les faire tourner.
    code, output, error_output = commands.run_action("disk_tree")
    if code != 0:
        raise ServiceError(500, error_output[:200])
    tree = json.loads(output)["blockdevices"]
    context = _context(tree)
    return [
        _device(device, context)
        for device in tree
        if device.get("type") == "disk" and not device["name"].startswith(("loop", "zram", "sr"))
    ]
