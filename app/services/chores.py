"""Tâches (outil de l'appli, à activer dans l'Établi) : ce qui revient à la maison et à l'atelier.

Inspirées de Tody (les tâches rangées par pièce, une jauge qui se remplit du vert au rouge selon le besoin
réel plutôt qu'une date couperet, une pause pour les tâches de saison, chacun coche ce qu'il a fait) et de
Grocy (« après la dernière fois » : la tâche revient N jours après qu'on l'a faite ; ou à date fixe ; et
le tour de rôle entre plusieurs personnes).

Une tâche : nom, pièce (zone), tous les combien de jours, mode (after : après la dernière fois ; fixed : à
date fixe), pour qui (personne en particulier, quelqu'un, ou à tour de rôle entre plusieurs comptes),
en pause ou non, une note. « Fait » note qui et quand, recale la prochaine fois, et passe au suivant du
tour ; « Annuler » défait le dernier « Fait ». Chaque matin, une alerte dit ce qui est à faire.

Fichier : taches.json → active, tasks, told (le dernier jour où l'alerte du matin est partie).

Sommaire :
  STARTER                               : une liste de départ (maison et atelier), à modifier ensuite
  is_enabled() / set_enabled(on)        : l'outil est-il activé dans l'Établi
  overview(people, today)               : les tâches (jauge, statut, à qui le tour), les pièces, qui a fait quoi
  add(fields, who) / update(id, fields) / delete(id)
  done(id, who, today) / undo(id)       : c'est fait / annuler le dernier « fait »
  add_starter(who)                      : la liste de départ, si rien n'existe encore
  watch(now)                            : l'alerte du matin (une fois par jour, après 8 h), sauf si le
                                          résumé du matin (services/morning.py) est activé : il la contient
  interne : _read, _write, _fields, _people, _next_due, _view, _stats, _date, _days
"""

import datetime
import os
import threading

from services import json_files, notifications, tool_switch, workshop

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "taches.json")
MODES = ("after", "fixed")
MAX_TASKS = 300
HISTORY = 50
MORNING_HOUR = 8
STARTER = (
    ("Cuisine", "Nettoyer le plan de travail", 2),
    ("Cuisine", "Sortir les poubelles", 3),
    ("Cuisine", "Nettoyer le frigo", 30),
    ("Salle de bain", "Lavabo et miroir", 7),
    ("Salle de bain", "Douche", 14),
    ("Salle de bain", "Toilettes", 7),
    ("Salon", "Aspirateur", 7),
    ("Salon", "Poussière", 14),
    ("Chambre", "Changer les draps", 14),
    ("Extérieur", "Arroser les plantes", 4),
    ("Atelier", "Balayer l'atelier", 7),
    ("Atelier", "Vider le bac de l'aspiration", 30),
)
_lock = threading.Lock()


def _read():
    state = json_files.load(STATE_FILE, {}) or {}
    state.setdefault("tasks", [])
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


# Activé ou non dans l'Établi (services/tool_switch.py).
is_enabled, set_enabled = tool_switch.switch(lambda: _read(), lambda state: _write(state), _lock)


def _date(text):
    return datetime.date.fromisoformat(text)


def _days(value):
    try:
        days = int(value)
    except (TypeError, ValueError):
        days = 0
    if not 1 <= days <= 3650:
        raise ValueError("Tous les 1 à 3650 jours.")
    return days


def _people(value):
    """Pour qui : [] = quelqu'un (n'importe qui) ; un compte ; plusieurs = à tour de rôle."""
    if not isinstance(value, list) or len(value) > 20:
        raise ValueError("Pour qui : une liste de comptes.")
    return list(dict.fromkeys(workshop._text(name, "name").lower() for name in value if str(name).strip()))


def _fields(fields, current=None):
    result = {}
    if current is None or "name" in fields:
        result["name"] = workshop._text(fields.get("name"), "title", required=True)
    if current is None or "zone" in fields:
        result["zone"] = workshop._text(fields.get("zone"), "name")
    if current is None or "every_days" in fields:
        every = fields.get("every_days")
        result["every_days"] = _days(7 if every in (None, "") else every)
    if current is None or "mode" in fields:
        mode = fields.get("mode") or "after"
        if mode not in MODES:
            raise ValueError("Mode inconnu.")
        result["mode"] = mode
    if current is None or "people" in fields:
        result["people"] = _people(fields.get("people") or [])
    if current is None or "paused" in fields:
        result["paused"] = fields.get("paused") is True
    if current is None or "note" in fields:
        result["note"] = workshop._text(fields.get("note"), "parts")
    if current is None or "due" in fields:
        result["due"] = workshop._date(fields.get("due"))  # vide : aujourd'hui
    return result


def add(fields, who=None):
    task = {"id": workshop._new_id(), **_fields(fields), "turn": 0, "history": [], "by": who}
    with _lock:
        state = _read()
        if len(state["tasks"]) >= MAX_TASKS:
            raise ValueError(f"{MAX_TASKS} tâches au plus.")
        state["tasks"].append(task)
        _write(state)
    return task


def update(task_id, fields):
    with _lock:
        state = _read()
        task = workshop._find(state["tasks"], task_id, "tâche")
        task.update(_fields(fields, task))
        task["turn"] %= max(1, len(task["people"]))
        _write(state)
    return task


def delete(task_id):
    with _lock:
        state = _read()
        workshop._find(state["tasks"], task_id, "tâche")
        state["tasks"] = [task for task in state["tasks"] if task["id"] != task_id]
        _write(state)


def _next_due(task, today):
    """Après la dernière fois : aujourd'hui + N jours. À date fixe : la prochaine échéance après aujourd'hui."""
    step = datetime.timedelta(days=task["every_days"])
    if task["mode"] == "after":
        return (_date(today) + step).isoformat()
    due = _date(task["due"])
    while due <= _date(today):
        due += step
    return due.isoformat()


def done(task_id, who, today=None):
    today = today or workshop._today()
    with _lock:
        state = _read()
        task = workshop._find(state["tasks"], task_id, "tâche")
        task["history"] = (task["history"] + [{"date": today, "by": who, "due_before": task["due"]}])[-HISTORY:]
        task["due"] = _next_due(task, today)
        task["turn"] = (task["turn"] + 1) % max(1, len(task["people"]))
        _write(state)
    return task


def undo(task_id):
    with _lock:
        state = _read()
        task = workshop._find(state["tasks"], task_id, "tâche")
        if not task["history"]:
            raise ValueError("Rien à annuler.")
        last = task["history"].pop()
        task["due"] = last["due_before"]
        task["turn"] = (task["turn"] - 1) % max(1, len(task["people"]))
        _write(state)
    return task


def add_starter(who=None):
    if _read()["tasks"]:
        raise ValueError("Tu as déjà des tâches.")
    return [add({"zone": zone, "name": name, "every_days": days}, who) for zone, name, days in STARTER]


def _view(task, people, today):
    """La jauge de Tody : 0 juste après « fait », 1 le jour prévu, au-delà en retard."""
    due = _date(task["due"])
    start = due - datetime.timedelta(days=task["every_days"])
    need = round((_date(today) - start).days / task["every_days"], 2)
    late = (_date(today) - due).days
    status = (
        "paused"
        if task["paused"]
        else "late"
        if late > 0
        else "today"
        if late == 0
        else "soon"
        if need >= 0.75
        else "ok"
    )
    turn = task["people"][task["turn"]] if task["people"] else None
    last = task["history"][-1] if task["history"] else None
    return {
        **{key: task[key] for key in ("id", "name", "zone", "every_days", "mode", "people", "paused", "note", "due")},
        "need": max(0, need),
        "late_days": max(0, late),
        "status": status,
        "turn": turn,
        "turn_name": people.get(turn, turn) if turn else "",
        "last": last and {**last, "name": people.get(last["by"], last["by"])},
        "can_undo": bool(last),
    }


def _stats(tasks, people, today):
    """Qui a fait quoi ces 30 derniers jours (ce que les avis de Tody réclament)."""
    since = (_date(today) - datetime.timedelta(days=30)).isoformat()
    counts = {}
    for task in tasks:
        for entry in task["history"]:
            if entry["date"] >= since and entry.get("by"):
                counts[entry["by"]] = counts.get(entry["by"], 0) + 1
    return sorted(
        ({"who": who, "name": people.get(who, who), "count": count} for who, count in counts.items()),
        key=lambda row: -row["count"],
    )


def overview(people=None, today=None):
    """`people` : {identifiant: nom affiché} des comptes, pour les noms et le choix « pour qui »."""
    people = people or {}
    today = today or workshop._today()
    tasks = _read()["tasks"]
    views = sorted((_view(task, people, today) for task in tasks), key=lambda view: (view["paused"], -view["need"]))
    zones = sorted({task["zone"] for task in tasks if task["zone"]} | {zone for zone, _, _ in STARTER}, key=str.lower)
    counts = {status: sum(1 for view in views if view["status"] == status) for status in ("late", "today", "soon")}
    return {"tasks": views, "zones": zones, "counts": counts, "stats": _stats(tasks, people, today), "people": people}


def watch(now=None):
    """Chaque matin après 8 h, une seule alerte : ce qui est à faire aujourd'hui ou en retard."""
    now = now or datetime.datetime.now()
    today = now.date().isoformat()
    if now.hour < MORNING_HOUR or not is_enabled():
        return None
    with _lock:
        state = _read()
        if state.get("told") == today:
            return None
        state["told"] = today
        _write(state)
    if notifications.enabled("morning"):
        return None  # le résumé du matin (services/morning.py) le dit déjà
    due = [view for view in overview(today=today)["tasks"] if view["status"] in ("late", "today")]
    if not due:
        return None
    names = ", ".join(view["name"] for view in due[:4]) + ("…" if len(due) > 4 else "")
    title = f"{len(due)} tâche{'s' if len(due) > 1 else ''} à faire aujourd'hui"
    notifications.send("chores", title, names, "/#/taches", family="workshop")
    return title
