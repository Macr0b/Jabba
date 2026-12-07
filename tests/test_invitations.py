"""Liens d'invitation : un lien par personne, 7 jours, une seule fois ; la personne choisit son mot de
passe ; quelqu'un d'inconnu n'ouvre que la page d'arrivée, rien d'autre."""

import os
import time

import pytest
from fastapi.testclient import TestClient

import main
from security import accounts, guard, invitations

H = {"X-Jabba": "1"}
STRONG = "une phrase longue que personne ne devine 42"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "ACCOUNTS_FILE", str(tmp_path / "comptes.json"))
    monkeypatch.setattr(invitations, "FILE", str(tmp_path / "invitations.json"))
    guard._LOGINS_CACHE.update(t=0, v=set())
    yield
    guard._LOGINS_CACHE.update(t=0, v=set())


def test_a_link_works_once_for_seven_days(store):
    made = invitations.create("admin", "Camille", "rob", "admin")
    assert invitations.describe(made["code"]) == {"by": "rob", "rank": "admin", "exp": made["exp"]}
    assert made["exp"] - time.time() > 6.9 * 86400
    assert "code" not in str(invitations.pending()) and made["code"] not in open(invitations.FILE).read()  # empreinte
    with pytest.raises(accounts.Refusal):
        invitations.redeem(made["code"], "camille", "Camille", "court", "camille@exemple.fr", set())  # trop faible
    account, _ = invitations.redeem(made["code"], "camille", "Camille", STRONG, "camille@exemple.fr", set())
    assert account["rank"] == "admin" and not accounts.find("camille").get("temporary")
    assert accounts.check_credentials("camille", STRONG)
    with pytest.raises(accounts.Refusal) as refused:
        invitations.redeem(made["code"], "autre", "Autre", STRONG, None, set())
    assert refused.value.code == 410  # déjà servi
    for wrong in ("", "x" * 43, made["code"][:-1], None, 42):
        assert invitations.describe(wrong) is None


def test_rights_expiry_and_cancel(store, monkeypatch):
    with pytest.raises(accounts.Refusal):
        invitations.create("super", "", "camille", "admin")  # un admin n'invite pas de super admin
    made = invitations.create("super", "", "rob", "super")
    gone = invitations.create("admin", "", "rob", "super")
    invitations.cancel(gone["id"])
    assert invitations.describe(gone["code"]) is None
    monkeypatch.setattr(invitations.time, "time", lambda: made["exp"] + 1)
    assert invitations.describe(made["code"]) is None and invitations.pending() == []


def test_a_stranger_only_reaches_the_welcome_page(store, monkeypatch):
    monkeypatch.setattr(guard.config, "DEMO", False)
    monkeypatch.setattr(guard, "_HOSTNAME_CACHE", {})  # le nom du serveur, hors démo : pas gardé pour la suite
    stranger = {**H, "tailscale-user-login": "camille@exemple.fr"}
    made = invitations.create("admin", "Camille", "rob", "super")
    with TestClient(main.app, base_url="https://testserver") as client:
        assert client.get("/api/accounts", headers=stranger).status_code == 403
        assert client.get("/", headers=stranger).status_code == 403
        assert client.get("/invitation?code=" + made["code"], headers=stranger).status_code == 200
        assert client.get("/api/invitation?code=nope", headers=stranger).status_code == 410
        info = client.get("/api/invitation", params={"code": made["code"]}, headers=stranger).json()
        assert info["by"] == "rob"
        body = {"code": made["code"], "username": "camille", "name": "Camille", "password": STRONG}
        assert client.post("/api/invitation", json=body, headers=stranger).status_code == 200
        assert accounts.find("camille")["tailscale"] == "camille@exemple.fr"  # son compte Tailscale, relié
        assert client.get("/api/me", headers=stranger).status_code == 200  # elle entre dans l'appli
        assert client.post("/api/invitation", json=body, headers=stranger).status_code == 410


def test_admin_makes_a_link_to_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(invitations, "FILE", str(tmp_path / "invitations.json"))
    from services import tailscale_share

    monkeypatch.setattr(tailscale_share.tool_addresses, "_token", lambda: "")
    with TestClient(main.app, base_url="https://testserver") as client:
        login = {"username": "serveur-demo", "password": "demo-mot-de-passe"}
        assert client.post("/api/admin/login", json=login, headers=H).status_code == 200
        made = client.post("/api/invitations", json={"label": "Camille"}, headers=H).json()
        assert made["link"].startswith("https://testserver/invitation?code=")
        assert made["tailscale"]["page"].startswith("https://login.tailscale.com/")  # sans clé : à la main
        listed = client.get("/api/invitations", headers=H).json()["invitations"]
        assert [item["label"] for item in listed] == ["Camille"]
        assert client.delete(f"/api/invitations/{listed[0]['id']}", headers=H).status_code == 200


def test_papiers_and_videotheque_install_as_their_own_apps():
    with TestClient(main.app, base_url="https://testserver") as client:
        page = client.get("/appli/papiers").text
        assert 'href="/appli/papiers/manifest.webmanifest"' in page and "<title>Papiers</title>" in page
        assert 'content="papiers?numeriser"' in page  # s'ouvre direct sur la numérisation
        manifest = client.get("/appli/videotheque/manifest.webmanifest").json()
        assert manifest["name"] == "Vidéothèque" and manifest["start_url"] == "/appli/videotheque#/videotheque"
        assert manifest["icons"][0]["src"] == "/static/icone-videotheque-192.png"
        assert client.get(manifest["icons"][0]["src"]).status_code == 200
        assert client.get("/appli/inconnue").status_code == 404


def test_every_tool_decided_as_app():
    """Chaque outil intégré, d'aujourd'hui ou à venir : installable à part (APPS) ou non, avec la raison
    (NOT_AS_APP). Un nouvel outil oublié fait échouer ce test."""
    from interface_files import APPS, NOT_AS_APP

    from services import optional_tools

    undecided = set(optional_tools.BUILT_IN) - set(APPS) - set(NOT_AS_APP)
    assert not undecided, f"À ranger dans APPS ou NOT_AS_APP : {sorted(undecided)}"
    assert not set(APPS) & set(NOT_AS_APP)
    assert set(APPS) <= set(optional_tools.BUILT_IN)
    for tool_id, item in APPS.items():
        assert item["start"] == optional_tools.BUILT_IN[tool_id]["page"] or item["start"].startswith(
            optional_tools.BUILT_IN[tool_id]["page"] + "?"
        )


def test_app_icons():
    """Les trois tailles de chaque icône (tests/outils/app_icons.py les fabrique)."""
    from interface_files import APPS
    from PIL import Image

    static = os.path.join(os.path.dirname(main.__file__), "static")
    for tool_id in APPS:
        for size in (180, 192, 512):
            path = os.path.join(static, f"icone-{tool_id}-{size}.png")
            assert os.path.exists(path), f"icône manquante : python3 tests/outils/app_icons.py ({tool_id})"
            assert Image.open(path).size == (size, size)


def test_courses_taches_atelier_install_too():
    with TestClient(main.app, base_url="https://testserver") as client:
        for tool_id, start in (("courses", "courses"), ("taches", "taches"), ("atelier", "atelier")):
            page = client.get(f"/appli/{tool_id}").text
            assert f'content="{start}"' in page and f"icone-{tool_id}-180.png" in page
            assert (
                client.get(f"/appli/{tool_id}/manifest.webmanifest").json()["start_url"] == f"/appli/{tool_id}#/{start}"
            )
        tools = {item["id"]: item for item in optional_tools_catalog()}
        assert tools["courses"]["app"] == "/appli/courses" and tools["veille"]["app"] == ""


def optional_tools_catalog():
    from services import optional_tools

    return optional_tools.catalog(set())


def test_invite_also_to_tools_with_their_own_address(monkeypatch):
    """Les outils cochés (ceux qui ont leur propre adresse) reçoivent chacun un lien de partage Tailscale."""
    from services import tailscale_share, tool_addresses

    addresses = {"jellyfin": "https://jellyfin.exemple.ts.net", "immich": "https://immich.exemple.ts.net"}
    monkeypatch.setattr(tool_addresses, "address", lambda tool: addresses.get(tool))
    devices = [
        {"id": "d1", "name": "jellyfin.exemple.ts.net."},
        {"id": "d2", "name": "serveur-test.exemple.ts.net."},
    ]
    calls = []

    def api(method, path, body=None, token=None):
        calls.append((method, path))
        if path == "/tailnet/-/devices":
            return {"devices": devices}
        return [{"inviteUrl": f"https://login.tailscale.com/admin/invite/{path.split('/')[2]}"}]

    monkeypatch.setattr(tool_addresses, "_api", api)
    installed = {"jellyfin", "immich", "vaultwarden"}
    assert [tool["id"] for tool in tailscale_share.shareable_tools(installed)] == ["immich", "jellyfin"]
    links = tailscale_share.tool_links(["jellyfin", "immich", "vaultwarden", "jellyfin", "../x"], installed)
    assert links[0] == {
        "id": "jellyfin",
        "name": links[0]["name"],
        "url": "https://login.tailscale.com/admin/invite/d1",
    }
    assert links[1]["id"] == "immich" and "Tailscale" in links[1]["error"]  # pas encore dans Tailscale
    assert len(links) == 2  # vaultwarden sans adresse, doublons et inconnus ignorés
    assert ("POST", "/device/d1/device-invites") in calls
    assert tailscale_share.tool_links([], installed) == [] and tailscale_share.tool_links("jellyfin", installed) == []
