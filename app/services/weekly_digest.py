"""Le résumé de la semaine (alerte « Résumé de la semaine », à cocher dans Réglages › Alertes).

Beaucoup de choses se font en silence : mises à jour des outils, vérifications, réveils des disques. Le lundi
matin, un seul message court dit que tout a tourné : ce que Jabba a fait tout seul, les alertes de la semaine
par type, la place libre sur le disque de données, et ce qui attend un geste. Rien d'autre à lire.

Sommaire :
  DAY, HOURS, DATA_ROOT, QUIET : le lundi, entre 9 h et midi ; le disque de données ; les alertes non comptées
  summary(now)       : le texte du résumé des 7 derniers jours
  watch(now)         : appelé par watchers.py ; envoie le résumé une fois par semaine, si l'alerte est cochée
  interne : STATE_FILE, _events, _updated, _alerts, _space, _waiting, _safely
"""

import collections
import datetime
import os
import re
import shutil
import time

import config
from services import activity_log, json_files, notifications

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "resume-semaine.json")
DAY = 0  # lundi
HOURS = range(9, 12)
DATA_ROOT = "/srv/data"
QUIET = {"weekly", "chores"}  # le résumé lui-même, et le rappel quotidien des tâches (déjà vu chaque matin)
UPDATED = re.compile(r"^(.+) mis à jour tout seul$")


def _events(now):
    return [event for event in activity_log.read(count=activity_log.MAX_EVENTS) if event["t"] >= now - 7 * 86400]


def _updated(events):
    names = [match.group(1) for event in events if (match := UPDATED.match(event["text"]))]
    if not names:
        return ""
    shown = ", ".join(sorted(set(names))[:4])
    if len(names) == 1:
        return f"1 mise à jour faite toute seule ({shown})."
    return f"{len(names)} mises à jour faites toutes seules ({shown})."


def _alerts(events):
    counts = collections.Counter(event["kind"] for event in events if event.get("kind") and event["kind"] not in QUIET)
    if not counts:
        return "Aucune alerte."
    parts = [f"{notifications.TYPES.get(kind, (kind,))[0]} ×{count}" for kind, count in counts.most_common(4)]
    total = sum(counts.values())
    return f"{total} alerte{'s' if total > 1 else ''} : {', '.join(parts)}."


def _space():
    if not os.path.isdir(DATA_ROOT):
        return ""
    usage = shutil.disk_usage(DATA_ROOT)
    return f"Disque de données : {round(100 * usage.free / usage.total)} % libre."


def _safely(check):
    """Une vérification qui échoue (serveur occupé, réseau coupé) n'empêche pas le résumé."""
    try:
        return check()
    except Exception:  # noqa: BLE001
        return None


def _waiting():
    """Ce qui attend un geste : mises à jour à installer à la main, Jabba, disque fermé, miroir abîmé."""
    from services import app_update, data_lock, raid, tool_auto_settings, tool_updates

    found = []
    for pid, entry in (_safely(tool_updates.summary) or {}).get("tools", {}).items():
        if entry.get("ready") and not tool_auto_settings.applies(pid):
            found.append(f"mise à jour de {entry.get('name', pid)}")
    latest = _safely(lambda: app_update.latest_release(config.REPOSITORY)) if config.REPOSITORY else None
    if latest and app_update.is_newer(app_update.VERSION, latest["version"]):
        found.append(f"Jabba {latest['version']}")
    if _safely(data_lock.locked):
        found.append("le disque de données à déverrouiller")
    if any(array["health"] != "ok" for array in _safely(raid.arrays) or []):
        found.append("le miroir de disques à regarder")
    return f"À faire : {', '.join(found)}." if found else ""


def summary(now=None):
    now = time.time() if now is None else now
    events = _events(now)
    parts = [_updated(events), _alerts(events), _safely(_space), _waiting()]
    text = " ".join(part for part in parts if part)
    return text if events or parts[3] else "Rien à signaler : tout a tourné tout seul. " + text


def watch(now=None):
    now = now or datetime.datetime.now()
    if config.DEMO or now.weekday() != DAY or now.hour not in HOURS or not notifications.enabled("weekly"):
        return None
    week = now.strftime("%G-S%V")
    if json_files.load(STATE_FILE, {}).get("week") == week:
        return None
    json_files.save(STATE_FILE, {"week": week})
    text = summary(now.timestamp())
    notifications.send("weekly", "Ta semaine avec Jabba", text, "/#/journal", family="system")
    return text
