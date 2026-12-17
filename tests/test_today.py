"""Ce qui attend aujourd'hui, en haut de l'Accueil (services/today.py) : seulement les outils ajoutés et ouverts
à ce compte ; plus d'alerte « résumé du matin »."""

from services import notifications, today


def _world(monkeypatch, rules=None):
    monkeypatch.setattr(today.chores, "is_enabled", lambda: True)
    monkeypatch.setattr(
        today.chores,
        "overview",
        lambda today: {"tasks": [{"name": n, "status": s} for n, s in (("Arroser", "late"), ("Vitres", "later"))]},
    )
    monkeypatch.setattr(today.workshop, "is_enabled", lambda: True)
    monkeypatch.setattr(today.workshop_loans, "loans", lambda day: {"current": [{"thing": "Perceuse", "late": True}]})
    monkeypatch.setattr(today.workshop, "due_reminders", lambda day: [1, 2])
    monkeypatch.setattr(today.tool_access, "_read", lambda: rules or {})
    monkeypatch.setattr(today.tool_access.guard, "hostname", lambda: "serveur-test")


def test_today_lists_what_waits_with_links(monkeypatch):
    _world(monkeypatch)
    found = today.lines("2026-12-17", {"username": "camille", "rank": "admin"})
    assert found == [
        {"text": "1 tâche : Arroser", "url": "#/taches"},
        {"text": "1 prêt à récupérer : Perceuse", "url": "#/atelier"},
        {"text": "2 entretiens de machine à faire", "url": "#/atelier"},
    ]


def test_today_hides_tools_this_account_cannot_open(monkeypatch):
    _world(monkeypatch, {"atelier": {"ranks": ["super"], "accounts": []}})
    found = today.lines("2026-12-17", {"username": "camille", "rank": "admin"})
    assert [line["url"] for line in found] == ["#/taches"]
    assert today.lines("2026-12-17", None) == []


def test_no_more_morning_alert():
    assert "morning" not in notifications.TYPES
