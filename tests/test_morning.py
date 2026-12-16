"""Le résumé du matin : la nuit du serveur et la journée, une seule alerte par jour, après 8 h ; il remplace
l'alerte du matin des Tâches."""

import datetime

import pytest

from services import chores, morning


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(morning, "FILE", str(tmp_path / "matin.json"))
    sent = []
    types = {"morning": True}
    monkeypatch.setattr(morning.notifications, "enabled", lambda kind: types.get(kind, True))
    monkeypatch.setattr(morning.notifications, "send", lambda *args, **kwargs: sent.append(args))
    checks = [
        {"label": "Sauvegarde", "level": "ok", "text": "cette nuit."},
        {"label": "Disques", "level": "warn", "text": "R2-D2 : à surveiller."},
    ]
    monkeypatch.setattr(morning.server_health, "checks", lambda: checks)
    monkeypatch.setattr(morning.chores, "is_enabled", lambda: True)
    monkeypatch.setattr(
        morning.chores,
        "overview",
        lambda today: {"tasks": [{"name": "Arroser", "status": "today"}, {"name": "Vitres", "status": "soon"}]},
    )
    monkeypatch.setattr(morning.workshop, "is_enabled", lambda: True)
    monkeypatch.setattr(
        morning.workshop_loans, "loans", lambda today: {"current": [{"thing": "Perceuse", "late": True}]}
    )
    monkeypatch.setattr(morning.workshop, "due_reminders", lambda today: [])
    return {"sent": sent, "types": types, "checks": checks}


def test_summary_night_then_day(world):
    report = morning.summary("2026-12-16")
    assert report["title"] == "Bonjour : 1 point à voir sur le serveur"
    assert report["lines"] == ["Disques : R2-D2 : à surveiller.", "1 tâche : Arroser", "1 prêt à récupérer : Perceuse"]
    world["checks"][1]["level"] = "ok"
    assert morning.summary("2026-12-16")["title"] == "Bonjour : la nuit s'est bien passée"


def test_once_a_day_after_eight(world):
    assert morning.watch(datetime.datetime(2026, 12, 16, 7, 59)) is None
    assert morning.watch(datetime.datetime(2026, 12, 16, 8, 1)).startswith("Bonjour")
    assert morning.watch(datetime.datetime(2026, 12, 16, 12, 0)) is None  # déjà dit aujourd'hui
    assert morning.watch(datetime.datetime(2026, 12, 17, 9, 0)) is not None
    assert len(world["sent"]) == 2 and world["sent"][0][0] == "morning"
    assert "Arroser" in world["sent"][0][2]


def test_silent_when_switched_off(world):
    world["types"]["morning"] = False
    assert morning.watch(datetime.datetime(2026, 12, 16, 9, 0)) is None
    assert world["sent"] == []


def test_chores_morning_alert_folds_into_the_summary(monkeypatch, tmp_path):
    monkeypatch.setattr(chores, "is_enabled", lambda: True)
    monkeypatch.setattr(chores, "_read", lambda: {"tasks": [], "told": ""})
    monkeypatch.setattr(chores, "_write", lambda state: None)
    monkeypatch.setattr(chores.notifications, "enabled", lambda kind: kind == "morning")
    assert chores.watch(datetime.datetime(2026, 12, 16, 9, 0)) is None
