"""La surveillance des miroirs (services/raid.py) et leur vérification mensuelle.

Surveillance, chaque minute, sans réveiller les disques : une alerte quand un miroir perd un disque, quand la
reconstruction se termine (le miroir est de nouveau entier), quand la vérification trouve des écarts, et quand le
passage en RAID 6 est fini (le disque de données prend alors la place en plus : services/raid_grow.py).

Vérification mensuelle : relire les deux disques pour trouver tôt un secteur illisible. Debian 13 la lance la nuit
(1er dimanche, heure au hasard) : Jabba coupe ses minuteurs et la lance lui-même dans les heures de travail
(services/heavy_hours.py). Hors de ces heures, elle est mise en pause et reprend où elle en était, jusqu'à la fin.
Jamais pendant une reconstruction, ni sur un miroir déjà abîmé.

Sommaire :
  watch(now)            : appelé par watchers.py chaque minute
  check_state(name)     : {month, position, done, mismatch} : où en est la vérification de ce mois
  interne : FILE, TEXTS, GROW_TRIES, _read, _write, _alert, _follow_health, _grow, _timers_off, _plan_check
"""

import os
import time

import config
from host import commands
from services import activity_log, heavy_hours, json_files, notifications, raid, raid_grow

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "miroirs.json")
TEXTS = {
    "degraded": (
        "Miroir : un disque manque",
        "Le serveur continue sur l'autre disque, mais il n'a plus de secours. Remplace le disque : Disques › Miroir.",
    ),
    "rebuilt": ("Miroir réparé", "Le disque neuf est rempli : chaque fichier est de nouveau sur deux disques."),
    "failed": ("Miroir hors service", "Plus aucun disque sain : les données ne sont plus lisibles. Disques › Miroir."),
    "raid6": (
        "RAID 6 prêt",
        "Les quatre disques sont en service : deux pannes supportées en même temps, et deux fois plus de place.",
    ),
    "raid6_later": (
        "RAID 6 prêt",
        "Les quatre disques sont en service. La place en plus arrivera au prochain déverrouillage du disque chiffré.",
    ),
    "grow_failed": (
        "RAID 6 prêt, place pas encore prise",
        "Le disque de données n'a pas pu s'agrandir : il garde sa taille, rien n'est perdu. Regarde le journal.",
    ),
}
GROW_TRIES = 5  # agrandir le disque de données : essais, une minute d'écart, avant de prévenir


def _read():
    data = json_files.load(FILE, {}) or {}
    return {"health": {}, "checks": {}, "timers_off": False, "grow": {}, **data}


def _write(data):
    json_files.save(FILE, data)


def _alert(kind, name):
    title, text = TEXTS[kind]
    notifications.send("disk_health", f"{title} ({name})", text, url="/#/disques")


def _follow_health(data, array):
    """Une alerte seulement quand l'état change (pas à chaque minute)."""
    before = data["health"].get(array["name"])
    now = array["health"]
    data["health"][array["name"]] = now
    if before == now:
        return
    if now in ("degraded", "failed") and before not in ("degraded", "failed"):
        _alert("failed" if now == "failed" else "degraded", array["name"])
    elif now == "ok" and before == "rebuilding":
        _alert("rebuilt", array["name"])
        activity_log.record("disk", f"Miroir {array['name']} : reconstruction terminée")
    elif now == "ok" and before == "reshaping":
        data["grow"][array["name"]] = 0  # le RAID 6 est prêt : le disque de données prend la place en plus


def _grow(data, array):
    """Après le passage en RAID 6 : agrandir le disque de données, réessayé quelques fois s'il refuse."""
    name = array["name"]
    if name not in data["grow"] or array["health"] != "ok":
        return
    result = raid_grow.finish(array)
    if result == "failed" and data["grow"][name] + 1 < GROW_TRIES:
        data["grow"][name] += 1
        return
    del data["grow"][name]
    _alert({"grown": "raid6", "later": "raid6_later"}.get(result, "grow_failed"), name)


def _timers_off(data, name):
    """Une fois : les minuteurs de Debian ne lancent plus la vérification la nuit."""
    if data["timers_off"]:
        return
    code, _, _ = commands.run_action("raid_check", array=name, mode="timers")
    data["timers_off"] = code == 0


def check_state(name, now=None):
    month = time.strftime("%Y-%m", time.localtime(now or time.time()))
    saved = _read()["checks"].get(name) or {}
    if saved.get("month") != month:
        return {"month": month, "position": 0, "done": False, "running": False, "mismatch": None}
    return {"month": month, "position": 0, "done": False, "running": False, "mismatch": None, **saved}


def _plan_check(data, array, now):
    """Lance, met en pause ou termine la vérification du mois, selon les heures de travail."""
    state = check_state(array["name"], now)
    working = heavy_hours.is_now(now)
    checking = array["sync"]["action"] == "check"
    if state["running"] and not checking:  # le noyau l'a finie
        state.update(running=False, done=True, mismatch=array["mismatch"])
        activity_log.record(
            "disk", f"Miroir {array['name']} : vérification du mois terminée ({array['mismatch']} écart)"
        )
        if array["mismatch"]:
            notifications.send(
                "disk_health",
                f"Vérification du miroir {array['name']}",
                f"{array['mismatch']} écart(s) entre les deux disques : regarde la santé des disques (Disques).",
                url="/#/disques",
            )
    elif checking and not working:
        code, output, _ = commands.run_action("raid_check", array=array["name"], mode="pause")
        position = output.strip()
        state.update(running=False, position=int(position) if code == 0 and position.isdigit() else 0)
    elif working and not checking and not state["done"] and array["health"] == "ok":
        code, _, _ = commands.run_action("raid_check", array=array["name"], mode="start", **{"from": state["position"]})
        state["running"] = code == 0
    data["checks"][array["name"]] = state


def watch(now=None):
    if config.DEMO:
        return
    found = raid.arrays(fresh=True)
    if not found:
        return
    now = now or time.time()
    data = _read()
    _timers_off(data, found[0]["name"])
    for array in found:
        _follow_health(data, array)
        _grow(data, array)
        _plan_check(data, array, now)
    _write(data)
