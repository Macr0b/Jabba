"""Le résumé du matin : une seule alerte, chaque jour après 8 h, qui dit comment s'est passée la nuit du serveur
(sauvegarde, disques, mises à jour, place, outils : les points de la santé du serveur qui demandent quelque chose)
et ce qui attend aujourd'hui (tâches de la maison, prêts en retard, entretiens des machines).

Quand ce résumé est activé, l'alerte du matin des Tâches ne part plus à part : elle est dedans.

Sommaire :
  MORNING_HOUR
  summary(today)        : {title, lines: [texte], worries: n, url}
  watch(now)            : l'alerte, une fois par jour après MORNING_HOUR
  interne : FILE, _lock, _night, _day
"""

import datetime
import os
import threading

from services import chores, json_files, notifications, server_health, workshop, workshop_loans

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "resume-matin.json")
MORNING_HOUR = 8
_lock = threading.Lock()


def _night():
    """Les points de la santé du serveur qui demandent quelque chose (orange ou rouge), en une ligne chacun."""
    return [
        f"{check['label']} : {check['text']}" for check in server_health.checks() if check["level"] in ("warn", "bad")
    ]


def _day(today):
    """Ce qui attend aujourd'hui, seulement pour les outils ajoutés."""
    lines = []
    if chores.is_enabled():
        due = [task for task in chores.overview(today=today)["tasks"] if task["status"] in ("late", "today")]
        if due:
            lines.append(
                f"{len(due)} tâche{'s' if len(due) > 1 else ''} : " + ", ".join(task["name"] for task in due[:3])
            )
    if workshop.is_enabled():
        late = [loan for loan in workshop_loans.loans(today)["current"] if loan["late"]]
        if late:
            lines.append(f"{len(late)} prêt{'s' if len(late) > 1 else ''} à récupérer : " + late[0]["thing"])
        reminders = workshop.due_reminders(today)
        if reminders:
            lines.append(f"{len(reminders)} entretien{'s' if len(reminders) > 1 else ''} de machine à faire")
    return lines


def summary(today=None):
    today = today or datetime.date.today().isoformat()
    night = _night()
    day = _day(today)
    title = (
        "Bonjour : la nuit s'est bien passée"
        if not night
        else f"Bonjour : {len(night)} point{'s' if len(night) > 1 else ''} à voir sur le serveur"
    )
    return {"title": title, "lines": night + day, "worries": len(night), "url": "/#/accueil"}


def watch(now=None):
    """Une seule fois par jour, après MORNING_HOUR ; rien si ce type d'alerte est coupé."""
    now = now or datetime.datetime.now()
    today = now.date().isoformat()
    if now.hour < MORNING_HOUR or not notifications.enabled("morning"):
        return None
    with _lock:
        state = json_files.load(FILE)
        if state.get("told") == today:
            return None
        json_files.save(FILE, {"told": today})
    report = summary(today)
    text = " · ".join(report["lines"]) or "Rien à faire aujourd'hui."
    notifications.send("morning", report["title"], text, report["url"], family="system")
    return report["title"]
