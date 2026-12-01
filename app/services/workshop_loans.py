"""Prêts de l'atelier (dans la mémoire d'atelier) : qui a quoi, depuis quand, et un rappel si ça traîne.

Un prêt : la chose prêtée (texte libre, ou un article du stock), à qui, la date, et au bout de
combien de jours le rappeler. « Rendu » le garde dans l'historique, avec la date du retour.

Sommaire :
  loans()                   : en cours (le plus ancien d'abord), puis rendus (le plus récent d'abord)
  add_loan(fields, who)     : noter un prêt
  returned(id)              : c'est rendu
  delete_loan(id)           : effacer (erreur de saisie)
  watch_loans(today)        : une alerte par prêt qui dépasse son délai
  interne : _read, _write, _due, _view
"""

import datetime
import os
import threading

from services import json_files, notifications, workshop, workshop_stock

STATE_FILE = os.path.join(workshop.DATA_DIR, "atelier-prets.json")
_lock = threading.Lock()


def _read():
    return json_files.load(STATE_FILE, {"loans": []})


def _write(state):
    json_files.save(STATE_FILE, state)


def _due(loan):
    start = datetime.date.fromisoformat(loan["date"])
    return (start + datetime.timedelta(days=loan["remind_days"])).isoformat()


def _view(loan, today):
    due = _due(loan)
    return {**loan, "due_date": due, "late": not loan.get("returned") and due <= today}


def loans(today=None):
    today = today or workshop._today()
    items = [_view(loan, today) for loan in _read()["loans"]]
    current = sorted((loan for loan in items if not loan.get("returned")), key=lambda loan: loan["date"])
    done = sorted((loan for loan in items if loan.get("returned")), key=lambda loan: loan["returned"], reverse=True)
    return {"current": current, "returned": done}


def add_loan(fields, who=None):
    item_id = fields.get("item") or None
    thing = workshop._text(fields.get("thing"), "title")
    if item_id:
        thing = thing or workshop_stock.item(item_id)["name"]  # KeyError si l'article n'existe pas
    if not thing:
        raise ValueError("Le champ « Quoi » est obligatoire.")
    try:
        days = int(fields.get("remind_days") or 30)
    except (TypeError, ValueError):
        days = 0
    if not 1 <= days <= 3650:
        raise ValueError("Rappel : de 1 à 3650 jours.")
    loan = {
        "id": workshop._new_id(),
        "thing": thing,
        "item": item_id,
        "who": workshop._text(fields.get("who"), "name", required=True),
        "date": workshop._date(fields.get("date")),
        "remind_days": days,
        "note": workshop._text(fields.get("note"), "parts"),
        "returned": None,
        "alerted": False,
        "by": who,
    }
    with _lock:
        state = _read()
        state["loans"].append(loan)
        _write(state)
    return loan


def returned(loan_id, today=None):
    with _lock:
        state = _read()
        loan = workshop._find(state["loans"], loan_id, "prêt")
        loan["returned"] = today or workshop._today()
        _write(state)
    return loan


def delete_loan(loan_id):
    with _lock:
        state = _read()
        workshop._find(state["loans"], loan_id, "prêt")
        state["loans"] = [loan for loan in state["loans"] if loan["id"] != loan_id]
        _write(state)


def watch_loans(today=None):
    """Une seule alerte par prêt en retard."""
    if not workshop.is_enabled():
        return []
    today = today or workshop._today()
    with _lock:
        state = _read()
        sent = [
            loan
            for loan in state["loans"]
            if not loan.get("returned") and not loan.get("alerted") and _due(loan) <= today
        ]
        for loan in sent:
            loan["alerted"] = True
        if sent:
            _write(state)
    for loan in sent:
        notifications.send(
            "workshop",
            f"Prêt à récupérer : {loan['thing']}",
            f"Prêté à {loan['who']} depuis le {loan['date']}.",
            "/#/atelier?vue=prets",
            family="workshop",
        )
    return sent
