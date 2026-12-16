"""Tâches : jauge, « après la dernière fois » ou date fixe, tour de rôle, annuler, pause, alerte du matin."""

import datetime

import pytest

from services import chores


@pytest.fixture
def taches(tmp_path, monkeypatch):
    monkeypatch.setattr(chores, "STATE_FILE", str(tmp_path / "taches.json"))
    chores.set_enabled(True)
    sent = []
    monkeypatch.setattr(chores.notifications, "send", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(chores.notifications, "enabled", lambda kind: kind != "morning")  # alerte à part
    return sent


def _view(name, today, people=None):
    return next(task for task in chores.overview(people, today)["tasks"] if task["name"] == name)


def test_gauge_and_after_last_time(taches):
    chores.add({"name": "Arroser", "zone": "Extérieur", "every_days": 4, "due": "2026-12-05"})
    assert _view("Arroser", "2026-12-01")["need"] == 0 and _view("Arroser", "2026-12-01")["status"] == "ok"
    assert _view("Arroser", "2026-12-04")["status"] == "soon"  # 3/4 de la jauge
    assert _view("Arroser", "2026-12-05")["status"] == "today"
    late = _view("Arroser", "2026-12-07")
    assert late["status"] == "late" and late["late_days"] == 2 and late["need"] == 1.5
    task = chores.done(late["id"], "rob", "2026-12-07")
    assert task["due"] == "2026-12-11"  # 4 jours après la dernière fois
    assert _view("Arroser", "2026-12-07")["last"]["by"] == "rob"


def test_fixed_date_keeps_its_rhythm(taches):
    task = chores.add({"name": "Poubelles", "every_days": 7, "mode": "fixed", "due": "2026-12-01"})
    assert chores.done(task["id"], "rob", "2026-12-03")["due"] == "2026-12-08"  # le même jour de la semaine


def test_rotation_and_undo(taches):
    task = chores.add({"name": "Vaisselle", "every_days": 1, "people": ["rob", "Lea"]})
    people = {"rob": "Rob", "lea": "Léa"}
    today = datetime.date.today().isoformat()
    assert _view("Vaisselle", today, people)["turn_name"] == "Rob"
    chores.done(task["id"], "rob", today)
    assert _view("Vaisselle", today, people)["turn_name"] == "Léa"
    before = chores.undo(task["id"])
    assert before["turn"] == 0 and before["due"] == today
    with pytest.raises(ValueError):
        chores.undo(task["id"])
    chores.done(task["id"], "lea", today)
    assert chores.overview(people, today)["stats"] == [{"who": "lea", "name": "Léa", "count": 1}]


def test_paused_last_and_never_alerted(taches):
    chores.add({"name": "Tondre", "every_days": 7, "due": "2026-01-01", "paused": True})
    chores.add({"name": "Balayer", "every_days": 7, "due": "2026-12-02"})
    tasks = chores.overview(today="2026-12-02")["tasks"]
    assert [task["name"] for task in tasks] == ["Balayer", "Tondre"] and tasks[1]["status"] == "paused"
    assert chores.watch(datetime.datetime(2026, 12, 2, 7, 0)) is None  # avant 8 h : rien
    assert chores.watch(datetime.datetime(2026, 12, 2, 8, 5)) == "1 tâche à faire aujourd'hui"
    assert chores.watch(datetime.datetime(2026, 12, 2, 18, 0)) is None  # une fois par jour
    assert taches[0][2] == "Balayer"


def test_starter_once_and_checks(taches):
    assert len(chores.add_starter("rob")) == len(chores.STARTER)
    with pytest.raises(ValueError):
        chores.add_starter("rob")
    with pytest.raises(ValueError):
        chores.add({"name": "x", "every_days": 0})
    with pytest.raises(ValueError):
        chores.add({"name": "x", "mode": "parfois"})
    with pytest.raises(ValueError):
        chores.add({"name": ""})
