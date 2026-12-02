"""Journaux et configuration d'un outil, depuis sa carte de l'Établi (ce que Dockge montrait)."""

import subprocess

import pytest

from host import actions
from host.action_common import ActionError


def test_logs_action_checks_folder_and_lines():
    commande, _ = actions.build("tool_logs", {"folder": "/opt/stacks/immich", "lines": 200})
    assert commande[-2:] == ["/opt/stacks/immich", "200"]
    for args in (
        {"folder": "/etc", "lines": 200},
        {"folder": "/opt/stacks/../etc", "lines": 200},
        {"folder": "/opt/stacks/immich", "lines": 5},
        {"folder": "/opt/stacks/immich", "lines": "200; rm -rf /"},
        {"folder": "/opt/stacks/immich", "lines": True},
    ):
        with pytest.raises(ActionError):
            actions.build("tool_logs", args)


def test_config_hides_secrets(tmp_path):
    (tmp_path / "compose.yaml").write_text("services:\n  outil:\n    image: exemple\n")
    (tmp_path / ".env").write_text(
        "TZ=Europe/Paris\nDB_PASSWORD=tres-secret\nPAPERLESS_SECRET_KEY=abc\napi_token=xyz\n"
    )
    commande, _ = actions.build("tool_config", {"folder": "/opt/stacks/outil"})
    commande[-1] = str(tmp_path)  # même script, sur un dossier d'essai
    text = subprocess.run(commande, capture_output=True, text=True).stdout
    assert "=== compose.yaml ===" in text and "image: exemple" in text
    assert "TZ=Europe/Paris" in text and "DB_PASSWORD=••••••" in text and "api_token=••••••" in text
    assert "tres-secret" not in text and "abc" not in text and "xyz" not in text


def test_dockge_removed_from_its_own_folder():
    commande, _ = actions.build("remove_leftover_tool", {"tool": "dockge"})
    assert commande[-2:] == ["/opt/dockge", "5001"]  # jamais /opt/stacks, où vivent les autres outils
