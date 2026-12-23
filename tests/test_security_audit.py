"""Audit de sécurité de décembre 2026 : les trous bouchés, pour qu'ils ne rouvrent pas."""

import asyncio

import pytest
from fastapi import HTTPException

from routes import alerts as alerts_routes
from routes import tools as tools_routes
from security import guard
from services import guests


class Request:
    def __init__(self, rank="admin", username="lea", body=None):
        class State:
            pass

        self.state = State()
        self.state.session = {"username": username, "rank": rank}
        self.state.name = username
        self._body = body or {}

    async def json(self):
        return self._body


def test_public_paths_are_exact_unless_they_end_with_a_slash():
    assert guard.is_public("/api/me") and guard.is_public("/api/guest/files") and guard.is_public("/api/icon/12")
    for path in ("/api/media", "/api/memory", "/api/admin/login-as", "/api/invitations", "/api/me/secret"):
        assert not guard.is_public(path), path


def test_tool_gestures_need_access_to_that_tool(monkeypatch):
    monkeypatch.setattr(guard, "hostname", lambda: "serveur-test")
    monkeypatch.setattr(
        tools_routes.tool_access, "_read", lambda: {"vaultwarden": {"ranks": ["super"], "accounts": []}}
    )
    with pytest.raises(HTTPException) as refused:
        tools_routes._tool_task(Request(), "vaultwarden", "stop")
    assert refused.value.status_code == 403
    with pytest.raises(HTTPException) as refused:
        tools_routes.tool_logs_text("vaultwarden", Request())
    assert refused.value.status_code == 403


def test_only_a_super_admin_switches_alert_types(monkeypatch):
    changed = []
    monkeypatch.setattr(alerts_routes.notifications, "set_types", lambda kind, active: changed.append(kind))
    with pytest.raises(HTTPException) as refused:
        asyncio.run(alerts_routes.set_alert_types(Request(body={"type": "security", "active": False})))
    assert refused.value.status_code == 403 and changed == []
    asyncio.run(alerts_routes.set_alert_types(Request(rank="super", body={"type": "security", "active": False})))
    assert changed == ["security"]


def test_guest_codes_are_capped_across_addresses(monkeypatch, tmp_path):
    """30 codes faux de toutes adresses : la page se ferme à tous, 10 minutes, puis 1 heure, puis 24 heures ; à chaque
    fermeture, une alerte (la porte note, l'appli prévient). Les 10 000 codes prendraient des mois."""
    monkeypatch.setattr(guests, "_failures", {})
    monkeypatch.setattr(guests, "LOCKS_FILE", str(tmp_path / "fermetures.json"))
    monkeypatch.setattr(guests, "SEEN_FILE", str(tmp_path / "vues.json"))
    clock = [1_000_000.0]
    monkeypatch.setattr(guests.time, "time", lambda: clock[0])
    alerts = []

    def burst():
        for index in range(guests.GLOBAL_LIMIT):
            guests.record_failure(f"192.0.2.{index}")  # une adresse différente à chaque essai
        blocked = guests.is_blocked("192.0.2.250")  # même une adresse jamais vue attend
        guests.watch_locks(lambda *a, **k: alerts.append(a[2]))
        return blocked

    for minutes in (10, 60, 24 * 60):
        start = clock[0]
        assert burst()
        clock[0] = start + minutes * 60 - 1
        assert guests.is_blocked("192.0.2.1")
        clock[0] = start + minutes * 60 + 1
        if minutes < 24 * 60:
            assert not guests.is_blocked("192.0.2.1")
    assert len(alerts) == 3 and "10 minutes" in alerts[0] and "1 heure" in alerts[1] and "24 heures" in alerts[2]
    guests.watch_locks(lambda *a, **k: alerts.append(a[2]))
    assert len(alerts) == 3  # une seule alerte par fermeture
    clock[0] += 3 * 86400  # plus aucune fermeture récente : on repart de 10 minutes
    monkeypatch.setattr(guests, "_failures", {"192.0.2.1": [0.0] * 8})
    assert not guests.is_blocked("192.0.2.1")  # les vieux essais (plus de 10 minutes) ne comptent plus
