"""Le disque de données chiffré : l'état lu sur le serveur, les gardes avant de chiffrer, la phrase qui va
droit au serveur, cinq essais au plus, et les données de Papiers qui passent sur le disque chiffré."""

import os
import time

import pytest

from host import actions
from services import data_lock
from services.service_error import ServiceError

STATE = "encrypted=0\nmounted=1\ndevice=/dev/sdb1\nfstype=ext4\nseparate=1\nsize=1000204886016\n"


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(data_lock.config, "DEMO", False)
    monkeypatch.setattr(data_lock, "MARK_FILE", str(tmp_path / "marque.json"))
    monkeypatch.setattr(data_lock, "_tries", [])
    monkeypatch.setattr(data_lock, "_adopt_checked", False)
    answers = {"data_state": (0, STATE, ""), "data_unlock": (0, "ouvert", ""), "data_encrypt": (0, "", "")}
    calls = []

    def run_action(name, input_text=None, **args):
        calls.append((name, input_text, args))
        return answers[name]

    monkeypatch.setattr(data_lock.commands, "run_action", run_action)
    monkeypatch.setattr(
        data_lock.backups, "read", lambda: {"active": True, "last_success": {"end": time.time() - 3600}}
    )
    monkeypatch.setattr(data_lock.backup_drill, "read_result", lambda: {"date": time.time(), "ok": True})
    return answers, calls


def test_state_and_what_can_be_encrypted(server):
    answers, _ = server
    found = data_lock.state()
    assert found["can_encrypt"] and not found["encrypted"] and found["backup_fresh"]
    answers["data_state"] = (0, STATE.replace("separate=1", "separate=0"), "")
    assert "disque du système" in data_lock.state()["reason"] and not data_lock.state()["can_encrypt"]
    answers["data_state"] = (0, STATE.replace("fstype=ext4", "fstype=xfs"), "")
    assert not data_lock.state()["can_encrypt"]
    answers["data_state"] = (0, STATE.replace("encrypted=0", "encrypted=1").replace("mounted=1", "mounted=0"), "")
    assert data_lock.state()["locked"]


def test_encrypt_needs_a_fresh_backup_and_sends_the_phrase_only_to_the_server(server, monkeypatch):
    _, calls = server
    monkeypatch.setattr(
        data_lock.backups, "read", lambda: {"active": True, "last_success": {"end": time.time() - 3 * 86400}}
    )
    with pytest.raises(ValueError, match="24 heures"):
        data_lock.encrypt("une phrase assez longue")
    monkeypatch.setattr(data_lock.backups, "read", lambda: {"active": True, "last_success": {"end": time.time() - 60}})
    data_lock.encrypt("une phrase assez longue", "serveur-test")
    name, text, args = calls[-1]
    assert (name, text, args) == ("data_encrypt", "une phrase assez longue", {"device": "/dev/sdb1"})
    assert "phrase" not in open(data_lock.MARK_FILE).read()  # jamais gardée
    assert data_lock._mark()["pending"] and not data_lock._mark().get("encrypted")  # confirmé plus tard


def test_unlock_wrong_phrase_and_pause(server):
    answers, _ = server
    answers["data_unlock"] = (3, "", "")
    for _ in range(data_lock.MAX_TRIES):
        with pytest.raises(ValueError, match="incorrecte"):
            data_lock.unlock("mauvaise phrase")
    with pytest.raises(ServiceError):
        data_lock.unlock("la bonne phrase")  # cinq ratés : pause de 15 minutes


def test_papers_data_moves_to_the_encrypted_disk(server, tmp_path, monkeypatch):
    data, mount = tmp_path / "donnees", tmp_path / "data"
    data.mkdir()
    mount.mkdir()
    (data / "papiers.json").write_text('{"documents": []}')
    (data / "papiers-textes").mkdir()
    (data / "papiers-textes" / "a.txt").write_text("texte lu")
    (data / "comptes.json").write_text("{}")  # pas sensible ici : il faut se connecter pour déverrouiller
    monkeypatch.setattr(data_lock, "DATA_DIR", str(data))
    monkeypatch.setattr(data_lock, "MOUNT", str(mount))
    monkeypatch.setattr(data_lock, "PRIVATE", str(mount / ".jabba-prive"))
    mounted = {"yes": False}
    monkeypatch.setattr(data_lock.os.path, "ismount", lambda path: mounted["yes"])
    data_lock._save_mark(encrypted=True)
    assert data_lock.locked() and data_lock.move_sensitive() is False  # fermé : rien ne bouge
    mounted["yes"] = True
    assert data_lock.move_sensitive() is True
    assert os.path.islink(data / "papiers.json") and (data / "papiers.json").read_text() == '{"documents": []}'
    assert (mount / ".jabba-prive" / "papiers-textes" / "a.txt").read_text() == "texte lu"
    assert not os.path.islink(data / "comptes.json")
    assert oct((mount / ".jabba-prive").stat().st_mode)[-3:] == "700"
    assert data_lock.move_sensitive() is False  # une fois


def test_one_alert_per_reboot_and_confirmation(server, monkeypatch):
    answers, _ = server
    sent = []
    monkeypatch.setattr(data_lock.notifications, "send", lambda *a, **k: sent.append(a[1]))
    monkeypatch.setattr(data_lock, "_boot_id", lambda: "demarrage-1")
    monkeypatch.setattr(data_lock.os.path, "ismount", lambda path: False)
    data_lock._save_mark(pending=True)
    answers["data_state"] = (0, STATE.replace("encrypted=0", "encrypted=1") + "step=done\n", "")
    data_lock.watch()
    assert data_lock._mark()["encrypted"] and sent == ["Disque de données verrouillé"]
    data_lock.watch()
    assert len(sent) == 1  # une fois par démarrage


def test_host_actions_check_everything():
    command, _ = actions.build("data_encrypt", {"device": "/dev/sdb1"})
    assert "DEV=/dev/sdb1" in " ".join(command) and "/run/jabba-cle-donnees" in command[2]
    for wrong in ("/dev/sdb", "/dev/sdb1; reboot", "/dev/mapper/x", ""):
        with pytest.raises(actions.ActionError):
            actions.build("data_encrypt", {"device": wrong})
    assert actions.host_input("data_unlock", {}, "une phrase") == "une phrase"
    for wrong in ("court", "deux\nlignes", "x" * 600, ""):
        with pytest.raises(actions.ActionError):
            actions.host_input("data_unlock", {}, wrong)
    assert actions.check_input("data_unlock", "une phrase") == "une phrase"


def test_encrypted_even_if_opening_failed_after(server, monkeypatch):
    """Le chiffrement a fini mais l'ouverture a raté : Jabba le sait chiffré, et propose la phrase."""
    answers, _ = server
    sent = []
    monkeypatch.setattr(data_lock.notifications, "send", lambda *args, **kw: sent.append(args))
    data_lock._save_mark(pending=True)
    failed = "step=failed\nerror=Chiffré, mais l'ouverture a échoué\n"
    answers["data_state"] = (
        0,
        STATE.replace("encrypted=0", "encrypted=1").replace("mounted=1", "mounted=0") + failed,
        "",
    )
    data_lock._confirm()
    assert data_lock._mark()["encrypted"] and not data_lock._mark()["pending"]
    assert sent and "arrêté" in sent[0][1]
    assert data_lock.locked() or not data_lock.os.path.ismount(data_lock.MOUNT)
    # raté avant de chiffrer : rien ne change
    data_lock._save_mark(encrypted=False, pending=True)
    answers["data_state"] = (0, STATE + "step=failed\nerror=Vérification ratée\n", "")
    data_lock._confirm()
    assert not data_lock._mark().get("encrypted") and not data_lock._mark()["pending"]


def test_reinstalled_server_finds_its_encrypted_disk(server, monkeypatch):
    """Serveur réinstallé qui a gardé son disque chiffré : Jabba n'a plus sa marque, mais le serveur dit
    « chiffré » ; Jabba le reprend, le dit verrouillé et demande la phrase. Le serveur n'est lu qu'une fois."""
    answers, calls = server
    sent = []
    monkeypatch.setattr(data_lock.notifications, "send", lambda *a, **k: sent.append(a[1]))
    monkeypatch.setattr(data_lock, "_boot_id", lambda: "demarrage-1")
    monkeypatch.setattr(data_lock.os.path, "ismount", lambda path: False)
    data_lock.watch()  # en clair : rien ne change, et on ne relit plus le serveur pour ça
    data_lock.watch()
    assert not data_lock._mark().get("encrypted") and [c[0] for c in calls] == ["data_state"]
    monkeypatch.setattr(data_lock, "_adopt_checked", False)  # Jabba redémarre après la réinstallation
    locked = STATE.replace("encrypted=0", "encrypted=1").replace("mounted=1", "mounted=0")
    answers["data_state"] = (0, locked, "")
    data_lock.watch()
    assert data_lock._mark()["encrypted"] and data_lock.locked()
    assert sent == ["Disque de données verrouillé"]


def test_adoption_waits_for_an_answer_and_ignores_an_unfinished_encryption(server):
    answers, _ = server
    answers["data_state"] = (1, "", "pas de réponse")
    data_lock.watch()
    assert not data_lock._mark().get("encrypted") and not data_lock._adopt_checked  # on réessaiera
    answers["data_state"] = (0, STATE.replace("encrypted=0", "encrypted=1") + "step=encrypting\n", "")
    data_lock.watch()
    assert not data_lock._mark().get("encrypted")  # le chiffrement lancé par Jabba se confirme ailleurs


def test_only_a_super_admin_is_offered_encryption():
    """Chiffrer touche tout le serveur : un admin voit l'état, mais le bouton n'est proposé qu'au super admin."""
    from fastapi.testclient import TestClient

    import main
    from security import sessions

    client = TestClient(main.app, base_url="https://testserver")
    seen = {}
    for rank in ("admin", "super"):
        cookie = f"{sessions.COOKIE}={sessions.create('serveur-test-' + rank, rank)}"
        seen[rank] = client.get("/api/data-lock", headers={"cookie": cookie}).json()
    assert seen["super"]["can_encrypt"] and not seen["super"]["reason"]
    assert not seen["admin"]["can_encrypt"] and "super admin" in seen["admin"]["reason"]
