"""Liens d'invitation : un lien par personne, 7 jours, une seule fois ; la personne choisit son mot de
passe ; quelqu'un d'inconnu n'ouvre que la page d'arrivée, rien d'autre."""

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
