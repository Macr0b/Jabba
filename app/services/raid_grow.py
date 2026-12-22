"""Passer un miroir de deux disques en RAID 6 sur quatre disques (Disques › Miroir), sur place, sans rien effacer.

Quand Jabba voit deux disques internes libres, au moins aussi grands que ceux du miroir, il propose le RAID 6 :
deux fois plus de place utile, et deux pannes supportées en même temps au lieu d'une. Pas de RAID 5 : sur de gros
disques, sa reconstruction est longue, et une seconde panne pendant ce temps perd tout. La transformation dure
des heures ; le serveur reste utilisable, et une coupure en route la fait reprendre au démarrage suivant.
À la fin (raid_watch voit « reshaping » devenir « ok »), le disque de données prend la place en plus : tout de
suite en clair, au prochain déverrouillage s'il est chiffré et que le chiffrement redemande la phrase.
Ce n'est pas une sauvegarde : une sauvegarde de moins de 24 heures est demandée avant de commencer.

Sommaire :
  SPEED                       : la vitesse prudente d'une transformation (octets par seconde), pour la durée
  offer(found, candidates)    : la proposition pour un miroir, ou None
  start(name, who)            : lance la transformation, après les vérifications
  finish(array)               : à la fin, le disque de données prend la place en plus
  interne : _fits, _hours
"""

import config
from host import commands
from services import activity_log, data_lock, raid
from services.service_error import ServiceError

SPEED = 60 * 10**6


def _fits(array):
    return (
        array["level"] == "raid1"
        and array["devices"] == 2
        and array["health"] == "ok"
        and array["sync"]["action"] in ("idle", "check")
        and array.get("metadata") == "1.2"
        and len(array["members"]) == 2
    )


def _hours(array):
    """Le noyau relit et réécrit chaque disque en entier : compter large, en heures entières."""
    return max(1, round(array["size"] / SPEED / 3600 + 0.5))


def offer(found, candidates):
    """Le premier miroir qui peut passer en RAID 6, avec les deux disques libres les plus petits qui conviennent.
    Un seul disque libre : la proposition dit qu'il en manque un (« missing »)."""
    for array in found:
        if not _fits(array):
            continue
        usable = sorted(
            (disk for disk in candidates if disk["size"] >= array.get("disk_size", 0)), key=lambda d: d["size"]
        )
        if not usable:
            return None
        return {
            "array": array["name"],
            "devices": [disk["device"] for disk in usable[:2]],
            "missing": max(0, 2 - len(usable)),
            "space_now": array["size"],
            "space_after": array["size"] * 2,
            "hours": _hours(array),
        }
    return None


def start(name, who):
    found = raid.arrays(fresh=True)
    proposal = offer(found, raid.replacement_candidates())
    if not proposal or proposal["array"] != name or proposal["missing"]:
        raise ServiceError(409, "Ce miroir ne peut pas passer en RAID 6 maintenant (il faut deux disques libres).")
    if not config.DEMO and not data_lock.backup_is_fresh():
        raise ServiceError(
            409, "Il faut une sauvegarde réussie de moins de 24 heures : le RAID 6 ne remplace pas la sauvegarde."
        )
    if not config.DEMO:
        code, output, error = commands.run_action("raid_raid6", array=name, devices=proposal["devices"])
        if code != 0:
            raise ServiceError(409, (error or output).strip()[:300] or "Le passage en RAID 6 a été refusé.")
    disks = " et ".join(proposal["devices"])
    activity_log.record("disk", f"Miroir {name} : passage en RAID 6 lancé avec {disks}", who)
    raid.forget_state()
    return {"ok": True, "hours": proposal["hours"]}


def finish(array):
    """Quand la transformation est finie : « grown » (place prise), « later » (chiffré : au prochain déverrouillage)
    ou « failed » (raid_watch réessaie)."""
    code, output, _ = commands.run_action("raid_grow", array=array["name"])
    result = output.strip() if code == 0 else "failed"
    name = array["name"]
    if result == "grown":
        activity_log.record("disk", f"Miroir {name} : RAID 6 prêt, le disque de données a pris la place en plus")
    elif result == "later":
        activity_log.record("disk", f"Miroir {name} : RAID 6 prêt, la place en plus arrive au prochain déverrouillage")
    return result
