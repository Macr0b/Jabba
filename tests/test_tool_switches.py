"""Réglages simples d'outils : les inscriptions de Vaultwarden, la place maximale de Time Machine."""

import pytest

from host.catalog import TIME_MACHINE_ENV, VAULTWARDEN_COMPOSE
from services import tool_switches


@pytest.fixture
def stacks(monkeypatch):
    files = {
        "vaultwarden": {"compose": VAULTWARDEN_COMPOSE, "env": None},
        "time-machine": {"compose": "services: {}", "env": TIME_MACHINE_ENV},
    }
    saved = []
    monkeypatch.setattr(tool_switches.tool_logs, "config_parts", lambda pid: dict(files[pid]))

    def save(pid, compose, env, who=None):
        files[pid] = {"compose": compose, "env": env}
        saved.append(pid)

    monkeypatch.setattr(tool_switches.tool_logs, "save_config", save)
    monkeypatch.setattr(
        tool_switches.measurements, "disk_space", lambda paths: {"/srv/data": {"total": 1000e9, "used": 400e9}}
    )
    return files, saved


def test_vaultwarden_signups_close_and_reopen(stacks):
    files, _ = stacks
    assert tool_switches.read("vaultwarden") == {"kind": "vaultwarden", "signups_open": True}
    assert tool_switches.save("vaultwarden", {"signups_open": False})["signups_open"] is False
    assert 'SIGNUPS_ALLOWED: "false"' in files["vaultwarden"]["compose"]
    assert tool_switches.save("vaultwarden", {"signups_open": True})["signups_open"] is True
    with pytest.raises(ValueError):
        tool_switches.save("vaultwarden", {"signups_open": "non"})


def test_time_machine_limit(stacks):
    files, _ = stacks
    assert tool_switches.read("time-machine") == {"kind": "time-machine", "limit_gb": 0, "free_gb": 600}
    tool_switches.save("time-machine", {"limit_gb": 400})
    assert "VOLUME_SIZE_LIMIT=400 G" in files["time-machine"]["env"] and "PASSWORD=" in files["time-machine"]["env"]
    assert tool_switches.read("time-machine")["limit_gb"] == 400
    for refused in (10, -1, True, "400", 10**7):
        with pytest.raises(ValueError):
            tool_switches.save("time-machine", {"limit_gb": refused})
    tool_switches.save("time-machine", {"limit_gb": 0})
    assert tool_switches.read("time-machine")["limit_gb"] == 0


def test_default_at_install_is_half_the_free_space(stacks):
    files, saved = stacks
    assert "300 Go" in tool_switches.default_time_machine()
    assert "VOLUME_SIZE_LIMIT=300 G" in files["time-machine"]["env"]


def test_other_tools_have_no_simple_settings(stacks):
    with pytest.raises(ValueError):
        tool_switches.read("nextcloud")
