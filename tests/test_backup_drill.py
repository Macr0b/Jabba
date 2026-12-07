"""L'exercice de restauration : une part relue, des fichiers comparés à l'original, alerte si raté ;
et la lecture des copies (parcourir, restaurer) passe bien ses paramètres."""

import hashlib
import os
import time

import pytest

from services import backup_drill, backups


@pytest.fixture
def drill(tmp_path, monkeypatch):
    folder = tmp_path / "dossiers"
    (folder / "Papiers").mkdir(parents=True)
    (folder / "Restaurations").mkdir()
    old = time.time() - 3 * 86400
    for name in ("Papiers/bail.pdf", "Papiers/facture.pdf", "Restaurations/ignoré.pdf"):
        (folder / name).write_bytes(name.encode())
        os.utime(folder / name, (old, old))
    (folder / "Papiers" / "récent.pdf").write_bytes(b"tout neuf")  # changé après la copie : pas comparable
    monkeypatch.setattr(backup_drill, "SAMPLE_ROOT", str(folder))
    monkeypatch.setattr(backup_drill, "RESULT_FILE", str(tmp_path / "exercice.json"))
    settings = {"path": "/srv/disques/Gros", "disk": "Gros", "unit": None, "active": True, "sources": {"files": True}}
    monkeypatch.setattr(backups, "read", lambda: settings)
    monkeypatch.setattr(backups, "require_readable", lambda s: None)
    monkeypatch.setattr(backups, "host_data_dir", lambda: "/opt/stacks/jabba/donnees")
    monkeypatch.setattr(
        backups, "snapshots", lambda s, h: [{"id": "abcd1234", "date": time.strftime("%Y-%m-%dT%H:%M:%S")}]
    )
    alerts = []
    monkeypatch.setattr(backup_drill.notifications, "send", lambda *a, **k: alerts.append(a))
    calls = []

    def restic(settings, host_dir, gesture, timeout, **args):
        calls.append((gesture, args))
        if gesture == "verifier":
            return 0, "", ""
        with open(args["path"], "rb") as file:
            return 0, hashlib.sha256(file.read()).hexdigest() + "\n", ""

    monkeypatch.setattr(backups, "run_restic", restic)
    return folder, calls, alerts


def test_a_good_backup_passes(drill):
    folder, calls, alerts = drill
    result = backup_drill.run("serveur-test")
    assert result["ok"] and result["checked"] == 2 and alerts == []  # récent.pdf et Restaurations écartés
    assert calls[0] == ("verifier", {"part": str(time.localtime().tm_mon)})
    assert {os.path.basename(args["path"]) for gesture, args in calls[1:]} == {"bail.pdf", "facture.pdf"}
    assert backup_drill.read_result()["ok"]


def test_a_file_that_comes_back_different_raises_an_alert(drill, monkeypatch):
    folder, calls, alerts = drill
    monkeypatch.setattr(backups, "run_restic", lambda *a, **k: (0, "0" * 64, ""))
    result = backup_drill.run()
    assert not result["ok"] and "différent" in result["error"] and alerts[0][1] == "Exercice de restauration raté"


def test_unreadable_data_raises_an_alert(drill, monkeypatch):
    folder, calls, alerts = drill
    monkeypatch.setattr(backups, "run_restic", lambda *a, **k: (1, "", "pack 3f2a: ciphertext verification failed"))
    result = backup_drill.run()
    assert not result["ok"] and "ne se relisent pas" in result["error"] and alerts


def test_monthly_during_working_hours_only(drill, monkeypatch):
    started = []
    monkeypatch.setattr(backup_drill, "start", lambda who=None: started.append(who))
    monkeypatch.setattr(backups, "passphrase", lambda: "x")
    monkeypatch.setattr(backups, "disk_is_present", lambda s: True)
    monkeypatch.setattr(backup_drill.heavy_hours, "is_now", lambda: False)
    backup_drill.watch()
    assert started == []  # hors des heures de travail
    monkeypatch.setattr(backup_drill.heavy_hours, "is_now", lambda: True)
    backup_drill.watch()
    assert len(started) == 1
    backup_drill.json_files.save(backup_drill.RESULT_FILE, {"date": time.time(), "ok": True})
    backup_drill.watch()
    assert len(started) == 1  # fait ce mois-ci


def test_browse_and_restore_pass_their_parameters(monkeypatch):
    """Parcourir et restaurer une copie envoyaient des noms de paramètres que le serveur ne lisait pas."""
    seen = []
    monkeypatch.setattr(backups.config, "DEMO", False)
    monkeypatch.setattr(backups.commands, "run_action", lambda name, **args: seen.append(args) or (0, "", ""))
    settings = {"path": "/srv/disques/Gros"}
    backups.browse(settings, "/opt/stacks/jabba/donnees", "abcd1234", "/srv/data")
    backups.restore(settings, "/opt/stacks/jabba/donnees", "abcd1234", "/srv/data/a.pdf")
    from host import actions

    for args in seen:
        actions.build("restic", args)  # le serveur accepte ce qu'on lui envoie
    assert seen[0]["copy"] == "abcd1234" and seen[1]["path"] == "/srv/data/a.pdf" and seen[1]["timestamp"]
