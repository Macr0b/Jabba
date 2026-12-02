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
    assert commande[-3:-1] == ["/opt/dockge", "5001"]  # jamais /opt/stacks, où vivent les autres outils


def test_risky_compose_refused():
    from host.actions_tools import compose_risks

    safe = "services:\n  a:\n    image: x\n    volumes:\n      - /srv/data/films:/films\n      - /etc/localtime:/etc/localtime:ro\n      - ./donnees:/data\n"
    assert compose_risks(safe) == []
    for risky in (
        "    privileged: true\n",
        "      - /var/run/docker.sock:/var/run/docker.sock\n",
        "      - /:/hote\n",
        "      - /etc:/etc\n",
        "      - /root/.ssh:/cles\n",
        "    pid: host\n",
        "    cap_add:\n      - SYS_ADMIN\n",
        "        source: /home\n",
    ):
        assert compose_risks(safe + risky), risky


def test_save_action_refuses_jabba_itself_and_danger():
    ok = "services:\n  a:\n    image: x\n"
    commande, _ = actions.build("tool_config_save", {"folder": "/opt/stacks/immich", "compose": ok, "env": "A=1"})
    assert commande[-5:-1] == ["/opt/stacks/immich", ok, "A=1", "1"]
    for folder in (
        "/opt/stacks/jabba-app",
        "/opt/stacks/adresses",
        "/opt/stacks/adresse-immich",
        "/opt/stacks/acces-domaine",
        "/opt/dockge",
        "/etc",
    ):
        with pytest.raises(ActionError):
            actions.build("tool_config_save", {"folder": folder, "compose": ok})
    with pytest.raises(ActionError, match="sécurité"):
        actions.build("tool_config_save", {"folder": "/opt/stacks/immich", "compose": ok + "    privileged: true\n"})
    with pytest.raises(ActionError):
        actions.build("tool_config_save", {"folder": "/opt/stacks/immich", "compose": "  "})


def _run_save(tmp_path, compose, env, docker):
    import os

    tool = tmp_path / "outil"
    tool.mkdir(exist_ok=True)
    if not (tool / "compose.yaml").exists():
        (tool / "compose.yaml").write_text("services:\n  a:\n    image: ancien\n")
        (tool / ".env").write_text("TZ=Europe/Paris\nDB_PASSWORD=secret\n")
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    resolved = 'case "$*" in *"--format json"*) echo \'{"services": {"a": {"image": "x"}}}\'; exit 0 ;; esac\n'
    (fake / "docker").write_text("#!/bin/sh\n" + ("" if "--format json" in docker else resolved) + docker)
    (fake / "docker").chmod(0o755)
    (fake / "sleep").write_text("#!/bin/sh\n")
    (fake / "sleep").chmod(0o755)
    commande, _ = actions.build("tool_config_save", {"folder": "/opt/stacks/outil", "compose": compose, "env": env})
    commande[-5] = str(tool)
    result = subprocess.run(
        commande, capture_output=True, text=True, env={**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    )
    return result, tool


def test_save_refused_when_the_resolved_file_is_dangerous(tmp_path):
    """« docker compose config » accepte le fichier, mais résolu il monte la racine du serveur : refusé."""
    root = 'case "$*" in *"--format json"*) echo \'{"services": {"a": {"volumes": [{"type": "bind", "source": "/"}]}}}\'; exit 0 ;; esac\n'
    result, tool = _run_save(tmp_path, "services:\n  a:\n    image: x\n", None, root + "exit 0\n")
    assert result.returncode == 2 and "le dossier / du serveur" in result.stdout
    assert "ancien" in (tool / "compose.yaml").read_text() and not list(tool.glob(".jabba-new*"))


def test_save_keeps_secrets_validates_and_rolls_back(tmp_path):
    new = "services:\n  a:\n    image: nouveau\n"
    result, tool = _run_save(tmp_path, new, "TZ=Europe/Paris\nDB_PASSWORD=••••••\nNOUVEAU=1", "exit 0\n")
    assert result.returncode == 0 and "OK" in result.stdout
    assert "nouveau" in (tool / "compose.yaml").read_text()
    assert (tool / ".env").read_text() == "TZ=Europe/Paris\nDB_PASSWORD=secret\nNOUVEAU=1\n"  # le secret gardé
    assert len(list((tool / ".jabba-copies").iterdir())) == 2  # copie d'avant : compose et .env
    # Fichier refusé par « docker compose config » : rien ne change.
    result, tool = _run_save(
        tmp_path,
        "pas: [du yaml",
        None,
        'case "$*" in *" config "*) echo "yaml invalide"; exit 1 ;; esac\nexit 0\n',
    )
    assert (
        result.returncode == 2 and "yaml invalide" in result.stdout and "nouveau" in (tool / "compose.yaml").read_text()
    )
    # L'outil redémarre en boucle : l'ancienne configuration est remise.
    looping = 'case "$*" in *restarting*) echo abc123 ;; esac\nexit 0\n'
    result, tool = _run_save(tmp_path, "services:\n  a:\n    image: casse\n", None, looping)
    assert result.returncode == 3 and "nouveau" in (tool / "compose.yaml").read_text()


def test_custom_tool_install_with_the_same_guards():
    ok = "services:\n  domotique:\n    image: ghcr.io/home-assistant/home-assistant:stable\n"
    commande, _ = actions.build("custom_tool_install", {"name": "home-assistant", "compose": ok, "env": ""})
    assert commande[3:6] == ["/opt/stacks/home-assistant", ok, ""]
    for name in ("jabba-app", "nextcloud", "immich", "adresses", "adresse-x", "homebox", "dockge", "../x", "A", ""):
        with pytest.raises(ActionError):
            actions.build("custom_tool_install", {"name": name, "compose": ok})
    with pytest.raises(ActionError, match="sécurité"):
        actions.build("custom_tool_install", {"name": "x", "compose": ok + "    volumes:\n      - /:/hote\n"})


def test_unknown_stack_is_yours_not_a_leftover():
    from services import tools

    mine = tools._tool("home-assistant", {"folder": "/opt/stacks/home-assistant", "containers": []})
    assert mine["custom"] and not mine["leftover"] and mine["role"] == "Ajouté à la main"
    ntfy = tools._tool("ntfy", {"folder": "/opt/stacks/ntfy", "containers": []})
    assert ntfy["leftover"] and not ntfy["custom"]


def test_resolved_compose_check_cannot_be_dodged():
    """Le compose tel que Docker le comprendra : une autre écriture, une variable du .env ou un chemin
    relatif ne contournent pas les garde-fous."""
    from host import compose_check

    def service(**fields):
        return {"services": {"app": {"image": "x", **fields}}}

    bind = lambda source: {"type": "bind", "source": source, "target": "/x"}  # noqa: E731
    assert (
        compose_check.risks(service(volumes=[bind("/srv/data/films"), bind("/opt/stacks/app/data")]), "/opt/stacks/app")
        == []
    )
    assert compose_check.risks(service(volumes=[bind("/etc/localtime"), {"type": "volume", "source": "base"}])) == []
    assert compose_check.risks(service(devices=[{"source": "/dev/dri/renderD128", "target": "/dev/dri"}])) == []
    dangerous = [
        service(privileged=True),  # écrit « "privileged": yes » dans le fichier
        service(cap_add=["SYS_ADMIN"]),
        service(pid="host"),
        service(network_mode="host"),
        service(volumes=[bind("/")]),  # « ${RACINE}:/x » avec RACINE=/ dans le .env
        service(volumes=[bind("/etc")]),  # « ../../../etc:/x » depuis /opt/stacks/app
        service(volumes=[bind("/var/run/docker.sock")]),
        service(volumes=[bind("/opt/jabba")]),
        service(devices=["/dev/sda:/dev/sda"]),
        service(volumes=[bind("/opt/stacks/jabba-app/donnees")]),  # les secrets de Jabba
        service(volumes=[bind("/opt/stacks")]),  # tous les outils et leurs .env
        service(volumes=[bind("/opt/stacks/nextcloud")]),  # un autre outil
        service(volumes=[bind("/srv/../etc")]),
        service(volumes_from=["jabba-app"]),
        service(env_file=[{"path": "/etc/shadow"}]),
        service(build={"context": "/"}),
        service(build="/root"),
        service(sysctls={"kernel.x": 1}),
        {"services": {}, "volumes": {"v": {"driver_opts": {"type": "none", "o": "bind", "device": "/etc"}}}},
        {"services": {}, "volumes": {"v": {"driver_opts": {"type": "ext4", "device": "/dev/sda1"}}}},
        {"services": {}, "secrets": {"s": {"file": "/etc/shadow"}}},
        {"services": {}, "configs": {"c": {"file": "/root/.ssh/id_ed25519"}}},
        {"services": "pas un dictionnaire"},
    ]
    for config in dangerous:
        assert compose_check.risks(config, "/opt/stacks/app"), config
    own = service(volumes=[bind("/opt/stacks/app/donnees")], build={"context": "/opt/stacks/app"})
    assert compose_check.risks(own, "/opt/stacks/app") == []  # son propre dossier : oui
    assert compose_check.risks(own, "/opt/stacks/autre") != []  # pas celui d'un autre
    nas = {"services": {}, "volumes": {"v": {"driver_opts": {"type": "nfs", "o": "addr=nas", "device": ":/films"}}}}
    assert compose_check.risks(nas) == []  # un partage du NAS : permis


def test_scripts_receive_the_checker():
    commande, _ = actions.build("tool_config_save", {"folder": "/opt/stacks/essai", "compose": "services: {}\n"})
    assert "def risks(config, own=None)" in commande[-1] and 'python3 -c "$4" "$0"' in commande[2]
    commande, _ = actions.build("custom_tool_install", {"name": "essai", "compose": "services: {}\n"})
    assert "def risks(config, own=None)" in commande[-1] and 'python3 -c "$3" "$0"' in commande[2]


def test_the_checker_runs_as_the_server_will_run_it():
    """Le programme tel que les scripts le lancent : le compose résolu sur l'entrée, le dossier de l'outil."""
    import json
    import sys

    from host.action_common import compose_checker

    def run(config, folder):
        return subprocess.run(
            [sys.executable, "-c", compose_checker(), folder], input=json.dumps(config), capture_output=True, text=True
        )

    secrets = {"services": {"a": {"volumes": [{"type": "bind", "source": "/opt/stacks/jabba-app/donnees"}]}}}
    refused = run(secrets, "/opt/stacks/essai")
    assert refused.returncode == 2 and "/opt/stacks/jabba-app/donnees" in refused.stdout
    mine = {"services": {"a": {"volumes": [{"type": "bind", "source": "/opt/stacks/essai/donnees"}]}}}
    assert run(mine, "/opt/stacks/essai").returncode == 0
    assert run(mine, "/etc").returncode == 2  # un dossier « à soi » hors de /opt/stacks n'est jamais accepté
    assert (
        subprocess.run(
            [sys.executable, "-c", compose_checker()], input="pas du json", capture_output=True, text=True
        ).returncode
        == 2
    )
