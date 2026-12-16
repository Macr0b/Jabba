"""La santé du serveur (Accueil) : chaque sujet vert, orange ou rouge selon ce que savent les autres pages."""

import time

from services import server_health as health


def _setup(monkeypatch, **changes):
    values = {
        "disks": {"installed": True, "disks": [{"name": "Gros", "state": "good", "label_text": "En bonne santé"}]},
        "backup": {"active": True, "last_success": {"end": time.time() - 3600}},
        "drill": {"date": time.time(), "ok": True},
        "restart": 1,
        "latest": None,
        "space": {"/": {"total": 100, "used": 40}, "/srv/data": {"total": 100, "used": 50}},
        "tools": [{"id": "nextcloud", "name": "Nextcloud", "state": "active"}],
        "linked": "mot-de-passe-d-appli",
        "lock": {"locked": False, "encrypted": True},
        "sleep": {"R2-D2": {"report": {"wakes_per_day": 2.0, "top": [{"who": "Sauvegarde", "count": 30}]}}},
    } | changes
    monkeypatch.setattr(health.disk_health, "summary", lambda: values["disks"])
    monkeypatch.setattr(health.backups, "read", lambda: values["backup"])
    monkeypatch.setattr(health.backup_drill, "read_result", lambda: values["drill"])
    monkeypatch.setattr(health.commands, "run_action", lambda name, **a: (values["restart"], "", ""))
    monkeypatch.setattr(health, "latest_release", lambda repository: values["latest"])
    monkeypatch.setattr(health.config, "REPOSITORY", "exemple/jabba")
    monkeypatch.setattr(health.measurements, "disk_space", lambda paths: values["space"])
    monkeypatch.setattr(health.tools, "list_tools", lambda: values["tools"])
    monkeypatch.setattr(health.config, "NC_APP_PASSWORD", values["linked"])
    monkeypatch.setattr(health.data_lock, "locked", lambda: values["lock"]["locked"])
    monkeypatch.setattr(health.data_lock, "_mark", lambda: {"encrypted": values["lock"]["encrypted"]})
    monkeypatch.setattr(health.disk_sleep, "settings", lambda: {name: True for name in values["sleep"]})
    monkeypatch.setattr(health.disk_sleep, "status", lambda name: values["sleep"][name])
    health._cache.update(t=0, v=None)
    return {check["id"]: check for check in health.checks()}


def test_all_green(monkeypatch):
    found = _setup(monkeypatch)
    assert {check["level"] for check in found.values()} == {"ok"}
    assert "Restauration vérifiée" in found["sauvegarde"]["text"]
    assert found["sauvegarde"]["link"] == "#/sauvegardes"


def test_what_turns_orange_or_red(monkeypatch):
    found = _setup(
        monkeypatch,
        disks={"installed": True, "disks": [{"name": "Gros", "state": "critical", "label_text": "Critique"}]},
        backup={"active": True, "last_success": {"end": time.time() - 3 * 86400}},
        latest={"version": "99.0.0"},
        space={"/": {"total": 100, "used": 96}},
        tools=[{"id": "nextcloud", "name": "Nextcloud", "state": "down"}],
    )
    assert found["disques"]["level"] == "bad" and "Gros" in found["disques"]["text"]
    assert found["sauvegarde"]["level"] == "warn"
    assert found["mises-a-jour"]["level"] == "warn" and "99.0.0" in found["mises-a-jour"]["text"]
    assert found["place"]["level"] == "bad" and found["outils"]["level"] == "bad"
    assert found["nextcloud"]["level"] == "bad"


def test_a_failed_drill_and_missing_pieces(monkeypatch):
    found = _setup(monkeypatch, drill={"date": time.time(), "ok": False}, tools=[], backup={"active": False})
    assert found["sauvegarde"]["level"] == "off" and found["nextcloud"]["level"] == "off"
    found = _setup(monkeypatch, drill={"date": time.time(), "ok": False})
    assert found["sauvegarde"]["level"] == "bad"


def test_one_broken_line_does_not_hide_the_others(monkeypatch):
    def broken():
        raise RuntimeError("illisible")

    monkeypatch.setattr(health, "_disks", broken)
    found = _setup(monkeypatch)
    assert found["disques"]["level"] == "warn" and found["sauvegarde"]["level"] == "ok"


def test_data_disk_line(monkeypatch):
    """Disque de données : vert chiffré et ouvert, rouge verrouillé, neutre pas chiffré."""
    locked = _setup(monkeypatch, lock={"locked": True, "encrypted": True})["donnees"]
    assert locked["level"] == "bad" and "phrase" in locked["text"]
    assert _setup(monkeypatch, lock={"locked": False, "encrypted": False})["donnees"]["level"] == "off"


def test_a_disk_woken_too_often(monkeypatch):
    """Au-delà de 6 réveils par jour en moyenne, la santé le dit (et donc l'Accueil et le résumé du matin)."""
    report = {"wakes_per_day": 9.5, "top": [{"who": "Jellyfin", "count": 200}]}
    found = _setup(monkeypatch, sleep={"R2-D2": {"report": report}})
    assert found["veille"] == {
        "id": "veille",
        "label": "Veille des disques",
        "link": "#/disques",
        "level": "warn",
        "text": "R2-D2 se réveille 9,5 fois par jour, surtout Jellyfin.",
    }
    assert _setup(monkeypatch, sleep={})["veille"]["level"] == "off"
