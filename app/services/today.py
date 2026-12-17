"""Ce qui attend aujourd'hui, en haut de l'Accueil : tâches de la maison à faire, prêts en retard, entretiens des
machines. Seulement pour les outils ajoutés et ouverts à ce compte ; rien n'est envoyé en alerte (la nuit du
serveur est déjà dans la santé, juste en dessous).

Sommaire :
  lines(today, session) : [{text, url}]
  interne : _plural, _chores, _workshop
"""

import datetime

from security import tool_access
from services import chores, workshop, workshop_loans


def _plural(count, word):
    return f"{count} {word}{'s' if count > 1 else ''}"


def _chores(today):
    due = [task for task in chores.overview(today=today)["tasks"] if task["status"] in ("late", "today")]
    if not due:
        return []
    names = ", ".join(task["name"] for task in due[:3]) + ("…" if len(due) > 3 else "")
    return [{"text": f"{_plural(len(due), 'tâche')} : {names}", "url": "#/taches"}]


def _workshop(today):
    found = []
    late = [loan for loan in workshop_loans.loans(today)["current"] if loan["late"]]
    if late:
        found.append({"text": f"{_plural(len(late), 'prêt')} à récupérer : {late[0]['thing']}", "url": "#/atelier"})
    reminders = workshop.due_reminders(today)
    if reminders:
        found.append({"text": f"{_plural(len(reminders), 'entretien')} de machine à faire", "url": "#/atelier"})
    return found


def lines(today=None, session=None):
    today = today or datetime.date.today().isoformat()
    found = []
    if chores.is_enabled() and tool_access.can_use(session, "taches"):
        found += _chores(today)
    if workshop.is_enabled() and tool_access.can_use(session, "atelier"):
        found += _workshop(today)
    return found
