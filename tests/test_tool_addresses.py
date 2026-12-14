"""Une adresse à part par outil : clé Tailscale vérifiée puis oubliée, machine inscrite sans expiration,
conteneur lancé avec une clé d'inscription à usage unique, jamais avec la clé d'accès."""

import httpx
import pytest

from host import actions
from services import tool_addresses, tools

TOKEN = "tskey-api-kAbCdEf123-XyZ0123456789"
AUTH = "tskey-auth-k1234567-AbCdEfGh"


class FakeTailscale:
    def __init__(self):
        self.calls = []
        self.refused = False
        self.machines = []

    def __call__(self, method, url, json=None, headers=None, timeout=None):
        chemin = url.removeprefix(tool_addresses.API)
        self.calls.append((method, chemin, json, headers["Authorization"]))
        if self.refused:
            return httpx.Response(401, json={"message": "invalid"})
        if method == "GET" and chemin == "/tailnet/-/devices":
            return httpx.Response(200, json={"devices": self.machines})
        if method == "POST" and chemin == "/tailnet/-/keys":
            return httpx.Response(200, json={"key": AUTH})
        return httpx.Response(200, content=b"")


@pytest.fixture
def ts(tmp_path, monkeypatch):
    monkeypatch.setattr(tool_addresses, "TOKEN_FILE", str(tmp_path / "tailscale-api.json"))
    monkeypatch.setattr(tool_addresses, "ADDRESSES_FILE", str(tmp_path / "adresses.json"))
    monkeypatch.setattr(tool_addresses.config, "DEMO", False)
    monkeypatch.setattr(tool_addresses.activity_log, "record", lambda *a, **k: None)
    from services import tool_setup

    addresses_told = []
    monkeypatch.setattr(tool_setup, "after_address", lambda outil, url: addresses_told.append((outil, url)))
    tool_addresses._STATE.clear()
    fake = FakeTailscale()
    monkeypatch.setattr(tool_addresses.httpx, "request", fake)
    # Le fil de création tourne tout de suite, dans le test.
    monkeypatch.setattr(
        tool_addresses.threading, "Thread", lambda target, daemon: type("T", (), {"start": staticmethod(target)})()
    )
    actions_run = []

    def action(nom, input_text=None, **args):
        actions_run.append((nom, input_text, args))
        if nom == "tool_address":  # le conteneur s'inscrit : la machine apparaît dans Tailscale
            fake.machines.append(
                {
                    "id": f"n-{args['tool']}",
                    "hostname": args["tool"],
                    "name": f"{args['tool']}.tail1234.ts.net",
                    "created": "2099-01-01T00:00:00Z",
                }
            )
        return 0, "", ""

    monkeypatch.setattr(tool_addresses.commands, "run_action", action)
    fake.actions = actions_run
    return fake


def test_key_checked_then_kept_private(ts, tmp_path):
    tool_addresses.save_token("  " + TOKEN + "\n")
    assert ts.calls == [("GET", "/tailnet/-/devices", None, f"Bearer {TOKEN}")]
    assert (tmp_path / "tailscale-api.json").stat().st_mode & 0o077 == 0
    assert tool_addresses.status(set())["key_ready"]


@pytest.mark.parametrize(
    "key",
    [
        "",
        None,
        "tskey-auth-k1234567-AbCdEfGh",
        "abc",
        "tskey-api-court",
        "tskey-api-" + "a" * 300,
        f"{TOKEN} ; rm -rf /",
    ],
)
def test_key_refused_before_any_call(ts, key):
    with pytest.raises(tool_addresses.AddressError):
        tool_addresses.save_token(key)
    assert not ts.calls and not tool_addresses.status(set())["key_ready"]


def test_key_refused_by_tailscale_is_not_kept(ts):
    ts.refused = True
    with pytest.raises(tool_addresses.AddressError, match="refuse la clé"):
        tool_addresses.save_token(TOKEN)
    assert not tool_addresses.status(set())["key_ready"]


def test_addresses_created_then_key_forgotten(ts):
    tool_addresses.save_token(TOKEN)
    runs = tool_addresses.create_missing({"vaultwarden", "immich", "homebox", "nextcloud", "jabba-app"}, "rob")
    assert runs == ["immich", "nextcloud", "vaultwarden"]  # homebox (plus au catalogue), Jabba : rien
    assert tool_addresses.address("vaultwarden") == "https://vaultwarden.tail1234.ts.net"
    assert tool_addresses.address("immich") == "https://immich.tail1234.ts.net"
    # Une clé d'inscription à usage unique par outil ; la clé d'accès ne quitte jamais l'appli.
    keys = [a for a in ts.calls if a[1] == "/tailnet/-/keys"]
    assert len(keys) == 3 and all(a[2]["capabilities"]["devices"]["create"]["reusable"] is False for a in keys)
    assert all(a[2]["expirySeconds"] == 3600 for a in keys)
    start = [a for a in ts.actions if a[0] == "tool_address"]
    assert [a[1] for a in start] == [AUTH, AUTH, AUTH] and all(TOKEN not in str(a) for a in ts.actions)
    # La machine ne doit pas expirer au bout de 6 mois.
    assert ("POST", "/device/n-vaultwarden/key", {"keyExpiryDisabled": True}, f"Bearer {TOKEN}") in ts.calls
    assert tool_addresses.status(set())["key_ready"]  # gardée : les prochains outils auront leur adresse seuls
    assert tool_addresses.create_missing({"vaultwarden"}, "rob") == []  # déjà là : rien à refaire


def test_a_failure_keeps_the_key_and_says_why(ts, monkeypatch):
    tool_addresses.save_token(TOKEN)
    monkeypatch.setattr(tool_addresses.commands, "run_action", lambda *a, **k: (1, "", "pull access denied"))
    tool_addresses.create_missing({"immich"})
    etat = tool_addresses.status({"immich"})
    assert etat["key_ready"]  # on pourra réessayer
    assert etat["tools"] == [{"id": "immich", "name": "Immich", "address": None, "state": "pull access denied"}]


def test_machine_that_never_shows_up(ts):
    tool_addresses.save_token(TOKEN)
    clock = iter(range(0, 10_000, 30))
    with pytest.raises(tool_addresses.AddressError, match="pas apparue"):
        tool_addresses._wait_for_device("immich", since=0, now=lambda: next(clock), sleep=lambda s: None)


def test_old_machine_with_the_same_name_ignored(ts):
    """Une vieille machine « immich » (hors ligne) : on prend celle inscrite à l'instant (immich-1)."""
    tool_addresses.save_token(TOKEN)
    ts.machines += [
        {"id": "vieux", "hostname": "immich", "name": "immich.tail1234.ts.net", "created": "2020-01-01T00:00:00Z"},
        {"id": "neuf", "hostname": "immich", "name": "immich-1.tail1234.ts.net", "created": "2050-01-01T00:00:10Z"},
    ]
    machine = tool_addresses._wait_for_device("immich", since=tool_addresses._timestamp("2050-01-01T00:00:00Z"))
    assert machine["id"] == "neuf"


def test_without_key_nothing_runs(ts):
    with pytest.raises(tool_addresses.AddressError, match="clé"):
        tool_addresses.create_missing({"vaultwarden"})


def test_address_action_refuses_the_rest():
    for args in ({"tool": "jabba-app"}, {"tool": "../x"}, {"tool": "changedetection"}, {}):
        with pytest.raises(actions.ActionError):
            actions.build("tool_address", args)
    commande, _ = actions.build("tool_address", {"tool": "vaultwarden"})
    assert commande[-2:] == ["vaultwarden", "8222"]  # le port vient du catalogue, pas de la demande
    with pytest.raises(actions.ActionError):
        actions.host_input("tool_address", {"tool": "vaultwarden"}, TOKEN)  # jamais la clé d'accès
    assert actions.host_input("tool_address", {"tool": "vaultwarden"}, AUTH) == AUTH
    with pytest.raises(actions.ActionError):
        actions.build("address_in_tool", {"tool": "vaultwarden", "address": "vaultwarden.tail1234.ts.net"})


def test_tool_link_takes_its_address(ts, monkeypatch):
    monkeypatch.setattr(tools.config, "DEMO", True)
    before = {t["id"]: t["link"] for t in tools.list_tools()}
    tool_addresses.json_files.save(
        tool_addresses.ADDRESSES_FILE, {"adguard-home": "https://adguard-home.tail1234.ts.net"}
    )
    after = {t["id"]: t["link"] for t in tools.list_tools()}
    assert after["adguard-home"] == "https://adguard-home.tail1234.ts.net" != before["adguard-home"]
    assert after["jellyfin"] == before["jellyfin"]


def test_address_created_during_activation(ts):
    """Un outil qu'on allume reçoit son adresse dans la foulée, sans rien demander (clé gardée)."""
    tool_addresses.save_token(TOKEN)
    assert tool_addresses.after_install("immich", "rob") == "Adresse : https://immich.tail1234.ts.net"
    assert tool_addresses.after_install("immich", "rob") == ""  # déjà là
    assert tool_addresses.after_install("changedetection", "rob") == ""  # pas de compte : pas d'adresse
    assert tool_addresses.after_install("time-machine", "rob") == ""  # pas de page


def test_activation_without_key_nothing_fails(ts):
    assert tool_addresses.after_install("immich", "rob") == ""
    assert not ts.calls and tool_addresses.address("immich") is None  # la carte de réparation le dira


def test_expired_key_forgotten_and_reported(ts):
    tool_addresses.save_token(TOKEN)
    ts.refused = True
    message = tool_addresses.after_install("immich", "rob")
    assert message.startswith("Adresse à part non créée") and "expirée" in message
    assert not tool_addresses.status(set())["key_ready"]  # inutile de garder une clé morte
    assert tool_addresses.status({"immich"})["tools"][0]["state"].startswith("Tailscale refuse la clé")


def test_install_then_address_in_the_same_task(ts, monkeypatch):
    from services import background_tasks, optional_tools

    tool_addresses.save_token(TOKEN)
    monkeypatch.setattr(background_tasks.config, "DEMO", False)
    monkeypatch.setattr(optional_tools.actions, "optional_password", lambda *a: None)
    monkeypatch.setattr(
        background_tasks.threading, "Thread", lambda target, daemon: type("T", (), {"start": staticmethod(target)})()
    )
    monkeypatch.setattr(background_tasks.activity_log, "record", lambda *a, **k: None)
    started_ones = []

    def action(nom, input_text=None, **args):
        started_ones.append(nom)
        if nom == "tool_address":
            ts.machines.append(
                {
                    "id": "n-h",
                    "hostname": "immich",
                    "name": "immich.tail1234.ts.net",
                    "created": "2099-01-01T00:00:00Z",
                }
            )
        return 0, "installé\n", ""

    monkeypatch.setattr(background_tasks.commands, "run_action", action)
    monkeypatch.setattr(tool_addresses.commands, "run_action", action)
    task = optional_tools.install("immich", "rob")
    assert started_ones == ["install_optional_tool", "tool_address"]
    assert task["state"] == "done" and "Adresse : https://immich.tail1234.ts.net" in task["log"]


def test_address_already_there_from_an_old_install(ts, monkeypatch):
    """Un conteneur « adresse-immich » d'une ancienne pile : gardé, et sa machine (ancienne) reprise."""
    tool_addresses.save_token(TOKEN)
    ts.machines.append(
        {"id": "n-ancien", "hostname": "immich", "name": "immich.tail1234.ts.net", "created": "2026-01-01T00:00:00Z"}
    )
    monkeypatch.setattr(tool_addresses.commands, "run_action", lambda *a, **k: (0, "DEJA\n", ""))
    assert tool_addresses.after_install("immich") == "Adresse : https://immich.tail1234.ts.net"
    assert ("POST", "/device/n-ancien/key", {"keyExpiryDisabled": True}, f"Bearer {TOKEN}") in ts.calls


def test_script_keeps_the_container_of_another_stack(tmp_path):
    """Essai à blanc du script : docker répond qu'adresse-immich appartient à la pile « adresses »."""
    import os
    import subprocess

    fake = tmp_path / "docker"
    fake.write_text(
        '#!/bin/sh\n[ "$1" = inspect ] && { echo adresses; exit 0; }\necho "$@" >> "$(dirname "$0")/appels"\n'
    )
    fake.chmod(0o755)
    commande, _ = actions.build("tool_address", {"tool": "immich"})
    output = subprocess.run(
        commande,
        input=AUTH,
        text=True,
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
    )
    assert output.returncode == 0 and output.stdout.strip() == "DEJA"
    assert (tmp_path / "appels").read_text().strip() == "start adresse-immich"  # rien d'écrit, rien de recréé


def test_old_stack_not_down_when_a_tool_sleeps(monkeypatch):
    """Ancienne pile « adresses » : l'adresse d'un outil désactivé ou désinstallé est arrêtée avec lui.
    La pile reste « active » (pas d'alerte « Adresses en panne ») ; elle tombe si l'outil, lui, tourne."""
    import json

    def line(name, project, state):
        labels = f"com.docker.compose.project={project},com.docker.compose.project.working_dir=/opt/stacks/{project}"
        return json.dumps({"Names": name, "State": state, "Status": "", "Labels": labels})

    lines = [
        line("adresse-jellyfin", "adresses", "running"),
        line("adresse-paperless", "adresses", "exited"),  # outil désinstallé
        line("adresse-immich", "adresses", "exited"),  # outil désactivé
        line("jellyfin", "jellyfin", "running"),
        line("immich", "immich", "exited"),
    ]
    monkeypatch.setattr(tools.config, "DEMO", False)
    monkeypatch.setattr(tools.commands, "run_action", lambda *a, **k: (0, "\n".join(lines), ""))
    states = {tool["id"]: tool["state"] for tool in tools.list_tools()}
    assert states["adresses"] == "active"
    lines[-1] = line("immich", "immich", "running")  # l'outil tourne, son adresse non : vraie panne
    states = {tool["id"]: tool["state"] for tool in tools.list_tools()}
    assert states["adresses"] == "partial"


def test_old_tool_machines_are_removed_but_never_a_computer(ts):
    """Les machines d'outils retirés (ou d'un ancien serveur), hors ligne depuis une semaine : retirées.
    L'adresse d'un outil installé, une machine vue récemment, un ordinateur ou un téléphone : jamais."""
    tool_addresses.save_token(TOKEN)
    now = tool_addresses._timestamp("2026-12-14T12:00:00Z")
    old, recent = "2026-11-01T00:00:00Z", "2026-12-13T00:00:00Z"
    ts.machines[:] = [
        {"id": "a", "hostname": "nextcloud", "name": "nextcloud.tail1234.ts.net.", "lastSeen": old},
        {"id": "b", "hostname": "homebox", "name": "homebox.tail1234.ts.net.", "lastSeen": old},
        {"id": "c", "hostname": "immich", "name": "immich.tail1234.ts.net.", "lastSeen": old},
        {"id": "d", "hostname": "immich", "name": "immich-1.tail1234.ts.net.", "lastSeen": recent},
        {"id": "e", "hostname": "MacBook Pro", "name": "macbook-pro.tail1234.ts.net.", "lastSeen": old},
        {"id": "f", "hostname": "jabba", "name": "jabba.tail1234.ts.net.", "lastSeen": old},
        {"id": "g", "hostname": "vaultwarden", "name": "vaultwarden.tail1234.ts.net.", "lastSeen": old},
    ]
    tool_addresses.json_files.save(
        tool_addresses.ADDRESSES_FILE,
        {"nextcloud": "https://nextcloud.tail1234.ts.net", "vaultwarden": "https://vaultwarden.tail1234.ts.net"},
    )
    removed = tool_addresses.clean_old({"nextcloud", "immich"}, now)
    deleted = [call[1] for call in ts.calls if call[0] == "DELETE"]
    assert deleted == ["/device/b", "/device/c", "/device/g"] and sorted(removed) == [
        "homebox",
        "immich",
        "vaultwarden",
    ]
    assert tool_addresses.address("nextcloud") and tool_addresses.address("vaultwarden") is None  # Vaultwarden retiré
