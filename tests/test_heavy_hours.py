"""Heures de travail : plages vérifiées (même à cheval sur minuit), ce qui les attend (antivirus,
sauvegarde, fragmentation, Jellyfin), et l'API (super admin pour changer)."""

import time
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import main
from services import antivirus_disks, backups, heavy_hours, heavy_hours_jellyfin

H = {"X-Jabba": "1"}


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(heavy_hours, "FILE", str(tmp_path / "heures-travail.json"))
    monkeypatch.setattr(heavy_hours_jellyfin, "FILE", str(tmp_path / "heures-travail-jellyfin.json"))
    idle = type("Fil", (), {"__init__": lambda self, **kwargs: None, "start": lambda self: None})
    monkeypatch.setattr(heavy_hours, "threading", SimpleNamespace(Thread=idle))  # Jellyfin : appelé à la main


def at(hour, minute=0):
    return time.mktime(datetime(2026, 12, 3, hour, minute).timetuple())


def test_ranges_checked_sorted_and_default_night():
    assert heavy_hours.read() == {"ranges": heavy_hours.DEFAULT, "chosen": False}
    assert heavy_hours.is_now(at(3)) and not heavy_hours.is_now(at(6)) and not heavy_hours.is_now(at(14))
    for wrong in ([{"start": "25:00", "end": "06:00"}], [{"start": "08:00", "end": "08:00"}], "22:00", [{}] * 7):
        with pytest.raises(ValueError):
            heavy_hours.clean(wrong)
    two = [{"start": "22:30", "end": "06:30"}, {"start": "12:00", "end": "14:00"}, {"start": "12:00", "end": "14:00"}]
    assert heavy_hours.save(two, "rob")["ranges"] == [two[1], two[0]]  # triées, doublon retiré


def test_a_range_across_midnight():
    heavy_hours.save([{"start": "22:30", "end": "06:30"}, {"start": "12:00", "end": "14:00"}], "rob")
    assert all(heavy_hours.is_now(at(h, m)) for h, m in ((22, 30), (23, 59), (0, 0), (6, 29), (13, 0)))
    assert not any(heavy_hours.is_now(at(h, m)) for h, m in ((6, 30), (10, 0), (14, 0), (22, 29)))
    assert heavy_hours.length({"start": "22:30", "end": "06:30"}) == 480


def test_backup_moves_into_the_longest_range():
    settings = {**backups.read(), "active": True, "path": "/srv/sauvegarde", "hour": "03:30"}
    assert backups.start_hour(settings) == "03:30"  # sans choix : la nuit, 3 h 30 y tombe
    heavy_hours.save([{"start": "12:00", "end": "14:00"}, {"start": "23:00", "end": "07:00"}], "rob")
    assert backups.start_hour(settings) == "03:30"  # dans une plage : l'heure choisie est gardée
    settings["hour"] = "19:00"
    settings["last_success"] = {"end": datetime(2026, 12, 2, 23, 30).timestamp()}  # celle d'hier soir
    assert backups.start_hour(settings) == "23:00"  # hors des plages : début de la plus longue
    assert not backups.is_due(settings, datetime(2026, 12, 3, 22, 0))
    assert backups.is_due(settings, datetime(2026, 12, 3, 23, 5))


def test_monthly_antivirus_waits_for_a_range(monkeypatch):
    monkeypatch.setattr(antivirus_disks, "available_disks", lambda: {"/srv/data": "Disque de données"})
    state = {"disks": {"/srv/data": {"monthly": True}}}
    assert antivirus_disks._monthly_due(state, at(3)) == "/srv/data"  # sans choix : la nuit
    heavy_hours.save([{"start": "12:00", "end": "14:00"}], "rob")
    assert antivirus_disks._monthly_due(state, at(3)) is None
    assert antivirus_disks._monthly_due(state, at(12, 30)) == "/srv/data"


class FakeJellyfin:
    def __init__(self):
        self.tasks = [
            {"Id": "t1", "Key": "RefreshTrickplayImages", "Triggers": [{"Type": "DailyTrigger", "TimeOfDayTicks": 1}]},
            {"Id": "t2", "Key": "RefreshLibrary", "Triggers": [{"Type": "IntervalTrigger"}]},
            {"Id": "t3", "Key": "CleanLogFiles", "Triggers": [{"Type": "IntervalTrigger"}]},
        ]
        self.posted = {}

    def post(self, url, json=None, headers=None, timeout=None):
        if url.endswith("/Users/AuthenticateByName"):
            return httpx.Response(200, json={"AccessToken": "jeton"}, request=httpx.Request("POST", url))
        self.posted[url.split("/")[-2]] = json
        return httpx.Response(204, request=httpx.Request("POST", url))

    def get(self, url, headers=None, timeout=None):
        assert 'Token="jeton"' in headers["Authorization"]
        return httpx.Response(200, json=self.tasks)


def test_jellyfin_heavy_tasks_follow_then_get_back_their_triggers(monkeypatch):
    fake = FakeJellyfin()
    monkeypatch.setattr(heavy_hours_jellyfin.config, "DEMO", False)
    monkeypatch.setattr(heavy_hours_jellyfin.httpx, "post", fake.post)
    monkeypatch.setattr(heavy_hours_jellyfin.httpx, "get", fake.get)
    monkeypatch.setattr(
        heavy_hours_jellyfin.tool_credentials, "read", lambda tool: {"username": "rob", "password": "x"}
    )
    heavy_hours.save([{"start": "22:30", "end": "06:30"}], "rob")
    heavy_hours_jellyfin.apply()
    minute = 60 * 10**7
    night = [{"Type": "DailyTrigger", "TimeOfDayTicks": 1350 * minute, "MaxRuntimeTicks": 480 * minute}]
    assert fake.posted == {"t1": night, "t2": night}  # le ménage des journaux (léger) n'est pas touché
    assert heavy_hours_jellyfin.status()["state"] == "done"
    fake.posted.clear()
    heavy_hours_jellyfin.watch()
    assert fake.posted == {}  # déjà calé
    heavy_hours.save([], "rob")
    heavy_hours_jellyfin.apply()
    assert fake.posted == {
        "t1": [{"Type": "DailyTrigger", "TimeOfDayTicks": 1}],
        "t2": [{"Type": "IntervalTrigger"}],
    }  # rendus tels quels


def test_jellyfin_without_login_says_so(monkeypatch):
    monkeypatch.setattr(heavy_hours_jellyfin.config, "DEMO", False)
    monkeypatch.setattr(heavy_hours_jellyfin.tool_credentials, "read", lambda tool: None)
    heavy_hours.save([{"start": "22:30", "end": "06:30"}], "rob")
    heavy_hours_jellyfin.apply()
    assert heavy_hours_jellyfin.status()["state"] == "no_login"


def test_api_reads_for_admins_and_changes_for_the_super_admin():
    with TestClient(main.app, base_url="https://testserver") as client:
        r = client.post(
            "/api/admin/login", json={"username": "serveur-demo", "password": "demo-mot-de-passe"}, headers=H
        )
        assert r.status_code == 200
        data = client.get("/api/heavy-hours", headers=H).json()
        assert data["chosen"] is False and "starts" in data["backup"] and "installed" in data["jellyfin"]
        r = client.post("/api/heavy-hours", json={"ranges": [{"start": "22:30", "end": "06:30"}]}, headers=H)
        assert r.status_code == 200 and r.json()["chosen"]
        assert (
            client.post("/api/heavy-hours", json={"ranges": [{"start": "9h", "end": "6h"}]}, headers=H).status_code
            == 400
        )
        client.cookies.clear()
        assert client.post("/api/heavy-hours", json={"ranges": []}, headers=H).status_code in (401, 403)
