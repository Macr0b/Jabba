"""Le résumé de la semaine (services/weekly_digest.py) : à cocher, le lundi matin une seule fois, court, et il dit
ce que Jabba a fait seul, les alertes par type, la place libre et ce qui attend un geste."""

import datetime
import json

import pytest

from services import activity_log, notifications, weekly_digest

MONDAY = datetime.datetime(2026, 12, 28, 9, 30)  # un lundi


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(weekly_digest, "STATE_FILE", str(tmp_path / "resume.json"))
    monkeypatch.setattr(weekly_digest.config, "DEMO", False)
    monkeypatch.setattr(notifications, "SUBSCRIPTIONS_FILE", str(tmp_path / "notifs.json"))
    monkeypatch.setattr(activity_log, "LOG_FILE", str(tmp_path / "journal.jsonl"))
    monkeypatch.setattr(activity_log, "OTHER_LOGS", [])
    monkeypatch.setattr(weekly_digest, "_waiting", lambda: "")
    monkeypatch.setattr(weekly_digest, "_space", lambda: "Disque de données : 62 % libre.")
    sent = []
    monkeypatch.setattr(notifications, "_push", lambda targets, title, text, url: sent.append((title, text)))
    monkeypatch.setattr(notifications.threading, "Thread", _Now)
    data = {"subscriptions": [{"endpoint": "https://push.exemple", "keys": {"p256dh": "a", "auth": "b"}}]}
    (tmp_path / "notifs.json").write_text(json.dumps(data))
    return tmp_path, sent


class _Now:
    """Le fil d'envoi des alertes, joué tout de suite pour le test."""

    def __init__(self, target, args, daemon):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def _write(tmp_path, events):
    with open(tmp_path / "journal.jsonl", "w") as file:
        for event in events:
            file.write(json.dumps(event, ensure_ascii=False) + "\n")


def test_off_until_ticked_then_once_a_week_on_monday_morning(server):
    _, sent = server
    assert not notifications.enabled("weekly") and notifications.enabled("security")  # à cocher, pas les autres
    weekly_digest.watch(MONDAY)
    assert sent == []
    notifications.set_types("weekly", True)
    weekly_digest.watch(MONDAY.replace(hour=8))  # trop tôt
    weekly_digest.watch(MONDAY + datetime.timedelta(days=1))  # pas lundi
    assert sent == []
    weekly_digest.watch(MONDAY)
    weekly_digest.watch(MONDAY.replace(hour=11))
    assert len(sent) == 1 and sent[0][0] == "Ta semaine avec Jabba"
    weekly_digest.watch(MONDAY + datetime.timedelta(days=7))  # la semaine suivante
    assert len(sent) == 2


def test_says_what_happened_in_a_few_words(server):
    tmp_path, _ = server
    now = MONDAY.timestamp()
    old = now - 9 * 86400
    _write(
        tmp_path,
        [
            {"t": int(old), "family": "tool", "text": "Immich mis à jour tout seul"},  # plus d'une semaine
            {"t": int(now - 3600), "family": "tool", "text": "Nextcloud mis à jour tout seul"},
            {"t": int(now - 7200), "family": "tool", "text": "Vaultwarden mis à jour tout seul"},
            {"t": int(now - 60), "family": "tool", "text": "Outil en panne", "kind": "tool_down"},
            {"t": int(now - 50), "family": "tool", "text": "Outil reparti", "kind": "tool_down"},
            {"t": int(now - 40), "family": "admin", "text": "Accès refusé", "kind": "security"},
            {"t": int(now - 30), "family": "workshop", "text": "2 tâches", "kind": "chores"},  # pas comptées
        ],
    )
    text = weekly_digest.summary(now)
    assert text.startswith("2 mises à jour faites toutes seules (Nextcloud, Vaultwarden).")
    assert "3 alertes : Outil en panne ×2, Sécurité ×1." in text
    assert "Immich" not in text and "Tâches" not in text and "62 % libre" in text


def test_a_quiet_week(server):
    assert weekly_digest.summary(MONDAY.timestamp()).startswith("Rien à signaler : tout a tourné tout seul.")


def test_what_waits_for_a_gesture(server, monkeypatch):
    from services import data_lock, raid, tool_auto_settings, tool_updates

    monkeypatch.undo()
    monkeypatch.setattr(weekly_digest.config, "REPOSITORY", "")
    monkeypatch.setattr(tool_updates, "summary", lambda: {"tools": {"nextcloud": {"name": "Nextcloud", "ready": True}}})
    monkeypatch.setattr(tool_auto_settings, "applies", lambda pid: False)  # exclu des mises à jour automatiques
    monkeypatch.setattr(data_lock, "locked", lambda: True)
    monkeypatch.setattr(raid, "arrays", lambda: [{"health": "degraded"}])
    assert weekly_digest._waiting() == (
        "À faire : mise à jour de Nextcloud, le disque de données à déverrouiller, le miroir de disques à regarder."
    )
    monkeypatch.setattr(raid, "arrays", lambda: 1 / 0)  # une vérification qui plante n'empêche pas le résumé
    assert "miroir" not in weekly_digest._waiting()
