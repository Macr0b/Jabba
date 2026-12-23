"""Les outils se mettent à jour tout seuls (services/tool_auto_update.py, tool_auto_settings.py,
host/scripts/tool_update.sh) : activé d'office, un outil peut être exclu, un à la fois aux heures de travail,
retour en arrière si la nouvelle version ne repart pas, une version ratée n'est pas retentée."""

import os
import subprocess

import pytest
from conftest import ROOT

from host import actions
from services import tool_auto_settings, tool_auto_update

TOOL = {"id": "vaultwarden", "name": "Vaultwarden", "editable": True, "folder": "/opt/stacks/vaultwarden"}
NEW = {"up_to_date": False, "ready": True, "images": ["vaultwarden/server:latest"], "published": ["sha256:v2"]}


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(tool_auto_settings, "FILE", str(tmp_path / "maj-auto.json"))
    monkeypatch.setitem(tool_auto_update.RUNNING, "pid", None)
    monkeypatch.setattr(tool_auto_update.config, "DEMO", False)
    found = {"tools": {"vaultwarden": dict(NEW), "nextcloud": {"up_to_date": True, "images": []}}}
    seen = {"started": [], "alerts": [], "journal": [], "forgotten": []}
    monkeypatch.setattr(tool_auto_update.tool_updates, "summary", lambda: found)
    monkeypatch.setattr(tool_auto_update.tool_updates, "forget", seen["forgotten"].append)
    monkeypatch.setattr(tool_auto_update.tools, "find_tool", lambda pid: {**TOOL, "id": pid})
    monkeypatch.setattr(tool_auto_update.heavy_hours, "is_now", lambda now=None: True)
    monkeypatch.setattr(tool_auto_update, "_busy", lambda: False)
    monkeypatch.setattr(tool_auto_update.background_tasks, "start_task", lambda *a, **k: seen["started"].append((a, k)))
    monkeypatch.setattr(tool_auto_update.notifications, "send", lambda *a, **k: seen["alerts"].append(a[1]))
    monkeypatch.setattr(tool_auto_update.activity_log, "record", lambda *a, **k: seen["journal"].append(a[1]))
    return found, seen


def test_on_by_default_and_one_tool_can_be_left_out(server):
    assert tool_auto_settings.read()["enabled"] and tool_auto_settings.applies("nextcloud")
    tool_auto_settings.set_tool("nextcloud", False)
    assert not tool_auto_settings.applies("nextcloud") and tool_auto_settings.applies("vaultwarden")
    tool_auto_settings.set_tool("nextcloud", True)
    assert tool_auto_settings.applies("nextcloud")
    tool_auto_settings.set_enabled(False)
    assert not tool_auto_settings.applies("vaultwarden") and tool_auto_update.pending() == []
    with pytest.raises(ValueError):
        tool_auto_settings.set_enabled("oui")


def test_one_at_a_time_in_working_hours(server, monkeypatch):
    _, seen = server
    monkeypatch.setattr(tool_auto_update.heavy_hours, "is_now", lambda now=None: False)
    tool_auto_update.watch()
    assert seen["started"] == []  # hors des heures de travail : on attend
    monkeypatch.setattr(tool_auto_update.heavy_hours, "is_now", lambda now=None: True)
    tool_auto_update.watch()
    tool_auto_update.watch()  # déjà une en cours : pas une deuxième
    assert len(seen["started"]) == 1
    args, keywords = seen["started"][0]
    keywords["after"](0, "rolled_back\n")  # la version essayée est retenue par ses empreintes
    assert tool_auto_settings.read()["failed"]["vaultwarden"] == ["sha256:v2"]
    assert args[1:3] == ("tool", {"folder": "/opt/stacks/vaultwarden", "gesture": "update", "address": ""})
    assert callable(keywords["after"])


def test_waits_for_a_backup_or_the_app_update(server, monkeypatch):
    """Pas de conflit : un outil ne redémarre pas en pleine sauvegarde, ni pendant la mise à jour de Jabba."""
    _, seen = server
    monkeypatch.undo()  # le vrai _busy, avec un faux état
    monkeypatch.setattr(tool_auto_update.backups, "read", lambda: {"unit": "jabba-sauvegarde"})
    monkeypatch.setattr(tool_auto_update.backups, "is_running", lambda settings: True)
    assert tool_auto_update._busy()
    monkeypatch.setattr(tool_auto_update.backups, "is_running", lambda settings: False)
    monkeypatch.setitem(tool_auto_update.app_update.CURRENT_UPDATE, "unit", "jabba-maj")
    monkeypatch.setitem(tool_auto_update.app_update.CURRENT_UPDATE, "reported", False)
    assert tool_auto_update._busy()
    monkeypatch.setitem(tool_auto_update.app_update.CURRENT_UPDATE, "unit", None)
    assert not tool_auto_update._busy()


def test_a_version_published_less_than_three_days_ago_waits(server):
    found, _ = server
    found["tools"]["vaultwarden"]["ready"] = False
    assert tool_auto_update.pending() == []


def test_a_removed_tool_does_not_block_the_others(server, monkeypatch):
    found, seen = server
    found["tools"] = {"ancien": dict(NEW), "vaultwarden": dict(NEW)}

    def find(pid):
        if pid == "ancien":
            raise tool_auto_update.ServiceError(404, "Outil inconnu")
        return {**TOOL, "id": pid}

    monkeypatch.setattr(tool_auto_update.tools, "find_tool", find)
    tool_auto_update.watch()
    assert seen["started"][0][0][4] == "vaultwarden"


def test_left_out_up_to_date_and_hidden_tools_wait(server):
    found, _ = server
    found["tools"]["acces-domaine"] = dict(NEW)  # se met déjà à jour tout seul, tout de suite
    tool_auto_settings.set_tool("vaultwarden", False)
    assert tool_auto_update.pending() == []


def test_success_is_quiet_and_noted(server):
    _, seen = server
    tool_auto_update.finished(TOOL, NEW["images"], 0, "updated\n")
    assert seen["forgotten"] == ["vaultwarden"] and seen["alerts"] == []
    assert seen["journal"] == ["Vaultwarden mis à jour tout seul"] and tool_auto_update.RUNNING["pid"] is None


def test_rolled_back_alerts_once_and_waits_for_the_next_version(server):
    """Une version ratée se reconnaît à ses empreintes publiées : le nom de l'image (« :latest ») ne change pas
    d'une version à l'autre, la suivante doit quand même être essayée."""
    found, seen = server
    tool_auto_update.finished(TOOL, ["sha256:v2"], 0, "rolled_back\n")
    assert seen["alerts"] == ["Vaultwarden : mise à jour annulée"] and seen["forgotten"] == []
    assert tool_auto_update.pending() == []  # la même version n'est pas retentée
    found["tools"]["vaultwarden"]["published"] = ["sha256:v3"]  # même image « :latest », nouvelle version
    assert tool_auto_update.pending() == ["vaultwarden"]
    tool_auto_update.finished(TOOL, ["sha256:v3"], 3, "")
    assert seen["alerts"][-1] == "Vaultwarden : ne redémarre plus"
    tool_auto_update.finished(TOOL, ["sha256:v3"], 1, "")  # téléchargement impossible : rien n'a changé, pas d'alerte
    assert len(seen["alerts"]) == 2


def test_the_workbench_button_keeps_the_automatic_slot_and_journal(server):
    """Le bouton « Mettre à jour » d'un autre outil, pendant une mise à jour automatique : elle garde sa place (pas
    deux à la fois), et le journal ne dit pas « tout seul » pour un geste fait à la main."""
    _, seen = server
    tool_auto_update.RUNNING["pid"] = "nextcloud"
    tool_auto_update.finished(TOOL, [], 0, "updated\n", auto=False)
    assert tool_auto_update.RUNNING["pid"] == "nextcloud" and seen["journal"] == []
    assert seen["forgotten"] == ["vaultwarden"]


def test_update_gesture_has_the_rollback():
    command, timeout = actions.build("tool", {"folder": "/opt/stacks/vaultwarden", "gesture": "update"})
    assert "rolled_back" in command[2] and command[4] == "/opt/stacks/vaultwarden" and timeout >= 1500


def _run_update(tmp_path, new_starts, changes=True):
    """tool_update.sh face à un faux Docker (et une fausse horloge) ; rend (sortie, code, gestes de Docker)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    pulled = tmp_path / "pulled"
    (bin_dir / "docker").write_text(
        f"""#!/bin/sh
echo "$*" >> {log}
case "$*" in
  "compose config --images") echo "outil/image:latest" ;;
  "image inspect -f {{{{.Id}}}} outil/image:latest") [ -e {pulled} ] && echo sha256:neuve || echo sha256:ancienne ;;
  "compose pull -q") {"touch " + str(pulled) if changes else "true"} ;;
  "tag sha256:ancienne outil/image:latest") rm -f {pulled} ;;
  compose\\ ps*) [ -e {pulled} ] && echo "{"running||0" if new_starts else "restarting||1"}" || echo "running||0" ;;
esac
exit 0
"""
    )
    clock = tmp_path / "clock"
    clock.write_text("0")
    (bin_dir / "date").write_text(f'#!/bin/sh\nt=$(cat {clock}); echo $((t + 60)) > {clock}; echo "$t"\n')
    (bin_dir / "sleep").write_text("#!/bin/sh\nexit 0\n")
    for name in ("docker", "date", "sleep"):
        os.chmod(bin_dir / name, 0o755)
    folder = tmp_path / "outil"
    folder.mkdir()
    script = os.path.join(ROOT, "app/host/scripts/tool_update.sh")
    found = subprocess.run(
        ["sh", script, str(folder)], capture_output=True, text=True, env={"PATH": f"{bin_dir}:/usr/bin:/bin"}
    )
    return found.stdout.strip(), found.returncode, log.read_text()


def test_script_keeps_the_new_version_when_it_runs(tmp_path):
    output, code, gestures = _run_update(tmp_path, new_starts=True)
    assert (output, code) == ("updated", 0) and "image prune -f" in gestures and "tag " not in gestures


def test_script_puts_the_old_version_back_when_the_new_one_fails(tmp_path):
    output, code, gestures = _run_update(tmp_path, new_starts=False)
    assert (output, code) == ("rolled_back", 0)
    assert "tag sha256:ancienne outil/image:latest" in gestures and "image prune" not in gestures


def test_script_does_nothing_without_a_new_version(tmp_path):
    output, code, gestures = _run_update(tmp_path, new_starts=True, changes=False)
    assert (output, code) == ("unchanged", 0) and "compose up" not in gestures
