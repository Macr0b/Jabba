"""Les actions sur les miroirs de disques (RAID de Linux, mdadm) : lire leur état sans réveiller les disques,
ajouter un disque neuf, retirer un disque qui faiblit, et la vérification mensuelle (lancer, mettre en pause,
couper les minuteurs de Debian qui la lancent la nuit).

Chaque action : un nom, des paramètres vérifiés, une commande construite ici (host/actions.py les rassemble).
Sommaire : ACTIONS, le nom de chaque action et sa fonction.
  array_name(value)      : « md0 » à « md127 », sinon ActionError
  member_partition(value): une partition de disque (/dev/sdb1, /dev/nvme0n1p2), sinon ActionError
  interne : ARRAY, PARTITION, _raid_state, _raid_add, _raid_retire, _raid_check
"""

import re

from host.action_common import ActionError, device, script

ARRAY = re.compile(r"md\d{1,3}")
PARTITION = re.compile(r"/dev/(sd[a-z]{1,2}\d{1,2}|nvme\d{1,2}n\d{1,2}p\d{1,2})")


def array_name(value):
    name = str(value or "")
    if not ARRAY.fullmatch(name):
        raise ActionError(f"Miroir refusé : {name!r}")
    return name


def member_partition(value):
    part = str(value or "")
    if not PARTITION.fullmatch(part):
        raise ActionError(f"Partition refusée : {part!r}")
    return part


def _raid_state(args):
    return ["sh", "-c", script("raid_state"), "raid_state"], 20


def _raid_add(args):
    array = "/dev/" + array_name(args.get("array"))
    return ["sh", "-c", script("raid_add"), "raid_add", array, device(args.get("device"))], 300


def _raid_retire(args):
    array = "/dev/" + array_name(args.get("array"))
    return ["sh", "-c", script("raid_retire"), "raid_retire", array, member_partition(args.get("partition"))], 60


def _raid_check(args):
    mode = args.get("mode")
    if mode not in ("start", "pause", "timers"):
        raise ActionError("Vérification : start, pause ou timers")
    start = args.get("from", 0)
    if not isinstance(start, int) or start < 0:
        raise ActionError("Position refusée")
    return ["sh", "-c", script("raid_check"), "raid_check", array_name(args.get("array")), mode, str(start)], 30


ACTIONS = {
    "raid_state": _raid_state,
    "raid_add": _raid_add,
    "raid_retire": _raid_retire,
    "raid_check": _raid_check,
}
