"""Créneaux des gros travaux : les heures où le serveur fait ses tâches gourmandes (tes heures creuses…).

Comme la charge programmée d'une voiture électrique (appli Tesla, « heures creuses ») : on dit une fois
quand l'électricité est la moins chère, et ce qui consomme attend ces heures-là. Plusieurs plages possibles
(« 12:00 → 14:00 » et « 22:30 → 06:30 », par exemple) ; une plage peut passer minuit.
Sans créneau choisi : la nuit, de 2 h à 6 h (ce que Jabba faisait avant).

Ce qui attend un créneau : l'analyse antivirus complète du mois, la sauvegarde (si son heure tombe hors
des créneaux, elle part au début du plus long), la mesure de fragmentation des disques, et les tâches
lourdes de Jellyfin (services/heavy_hours_jellyfin.py). Les nouveaux fichiers restent analysés chaque
heure : c'est la sécurité, et c'est léger.

Sommaire :
  DEFAULT, LIMIT          : le créneau de base (2 h → 6 h), 6 plages au plus
  read()                  : {"ranges": [...], "chosen": bool} : les créneaux en vigueur
  save(ranges, who)       : vérifie, garde, note au journal, puis recale Jellyfin (fil à part)
  clean(ranges)           : les plages vérifiées et triées (ValueError sinon)
  is_now(now)             : sommes-nous dans un créneau ?
  fit(hour)               : l'heure donnée si elle tombe dans un créneau, sinon le début du plus long
  minutes(hour), length(span) : minutes depuis minuit ; durée d'une plage en minutes
  interne : _inside
"""

import os
import re
import threading
import time

from services import activity_log, json_files

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "gros-travaux.json")
DEFAULT = [{"start": "02:00", "end": "06:00"}]
LIMIT = 6
HOUR = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def minutes(text):
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


def _inside(span, minute):
    start, end = minutes(span["start"]), minutes(span["end"])
    return start <= minute < end if start < end else minute >= start or minute < end


def length(span):
    return (minutes(span["end"]) - minutes(span["start"])) % 1440


def clean(ranges):
    if not isinstance(ranges, list) or len(ranges) > LIMIT:
        raise ValueError(f"De 0 à {LIMIT} créneaux.")
    kept = []
    for span in ranges:
        start, end = str((span or {}).get("start", "")), str((span or {}).get("end", ""))
        if not HOUR.fullmatch(start) or not HOUR.fullmatch(end):
            raise ValueError("Heure attendue au format 22:30.")
        if start == end:
            raise ValueError("Un créneau doit durer au moins une minute.")
        if {"start": start, "end": end} not in kept:
            kept.append({"start": start, "end": end})
    return sorted(kept, key=lambda span: span["start"])


def read():
    chosen = json_files.load(FILE).get("ranges") or []
    return {"ranges": chosen or DEFAULT, "chosen": bool(chosen)}


def save(ranges, who):
    ranges = clean(ranges)
    data = json_files.load(FILE)
    data["ranges"] = ranges
    json_files.save(FILE, data)
    text = ", ".join(f"{span['start']} → {span['end']}" for span in ranges) or "la nuit, de 2 h à 6 h"
    activity_log.record("system", f"Créneaux des gros travaux : {text}", who)
    from services import heavy_hours_jellyfin

    threading.Thread(target=heavy_hours_jellyfin.apply, daemon=True).start()
    return read()


def is_now(now=None):
    moment = time.localtime(time.time() if now is None else now)
    minute = moment.tm_hour * 60 + moment.tm_min
    return any(_inside(span, minute) for span in read()["ranges"])


def fit(hour):
    ranges = read()["ranges"]
    if any(_inside(span, minutes(hour)) for span in ranges):
        return hour
    return max(ranges, key=length)["start"]
