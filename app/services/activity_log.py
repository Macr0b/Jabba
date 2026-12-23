"""Journal d'activité : ce qui s'est passé sur le serveur, gardé dans /data/journal.jsonl.

Une ligne JSON par événement. On ne garde que les 2000 derniers.

Sommaire :
  record : ajoute un événement au Journal (famille, texte, qui, type d'alerte), en raccourcissant le fichier s'il
           grossit trop
  read : les derniers événements du Journal, d'une famille ou de toutes
"""

import json
import os
import threading
import time

LOG_FILE = os.environ.get("JABBA_JOURNAL", "/data/journal.jsonl")
# La porte du Wi-Fi (conteneur à part, sans accès aux données de l'appli) note dans son propre fichier.
OTHER_LOGS = [f for f in os.environ.get("JABBA_JOURNAUX_AUTRES", "/data/porte-wifi/journal.jsonl").split(",") if f]
MAX_EVENTS = 2000
_LOCK = threading.Lock()

# Familles d'événements (pour l'icône et le filtre dans l'appli).
FAMILIES = {
    "tool",
    "admin",
    "disk",
    "power",
    "file",
    "app",
    "alert",
    "system",
    "guest",
    "backups",
    "cloud",
}


def record(family, text, who=None, kind=None):
    """`kind` : le type d'alerte (notifications.TYPES) quand l'événement en est une ; le résumé de la semaine les
    compte."""
    event = {"t": int(time.time()), "family": family if family in FAMILIES else "system", "text": text}
    if who:
        event["who"] = who
    if kind:
        event["kind"] = kind
    with _LOCK:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a") as file:
            file.write(json.dumps(event, ensure_ascii=False) + "\n")
        try:
            if os.path.getsize(LOG_FILE) > 600_000:
                with open(LOG_FILE) as file:
                    lines = file.readlines()[-MAX_EVENTS:]
                with open(LOG_FILE + ".tmp", "w") as file:
                    file.writelines(lines)
                os.replace(LOG_FILE + ".tmp", LOG_FILE)
        except OSError:
            pass
    return event


def read(count=100, family=None):
    events = []
    for path in [LOG_FILE] + [other_log for other_log in OTHER_LOGS if other_log != LOG_FILE]:
        try:
            with open(path) as file:
                lines = file.readlines()[-MAX_EVENTS:]
        except OSError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and isinstance(entry.get("t"), int) and isinstance(entry.get("text"), str):
                if path != LOG_FILE:
                    # Écrit par la porte du Wi-Fi : on ne la croit que pour des événements d'invités.
                    entry = {"t": entry["t"], "family": "guest", "text": entry["text"][:300]}
                events.append(entry)
    events.sort(key=lambda event: event["t"])
    result = []
    for entry in reversed(events):
        if family and entry.get("family") != family:
            continue
        result.append(entry)
        if len(result) >= count:
            break
    return result
