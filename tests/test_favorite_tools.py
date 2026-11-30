"""Favoris : l'étoile d'un outil dans l'Établi l'ajoute (à la fin) ou le retire ; l'écran Favoris les montre."""

import pytest
from fastapi.testclient import TestClient

import main
from services import home_data

H = {"X-Jabba": "1"}


@pytest.fixture
def accueil(tmp_path, monkeypatch):
    monkeypatch.setattr(home_data, "HOME_FILE", str(tmp_path / "accueil.json"))


def test_star_adds_then_removes(accueil):
    assert home_data.read()["favorite_tools"] == []
    assert home_data.set_favorite_tool("jellyfin", True) == ["jellyfin"]
    assert home_data.set_favorite_tool("nextcloud", True) == ["jellyfin", "nextcloud"]
    assert home_data.set_favorite_tool("jellyfin", True) == ["nextcloud", "jellyfin"]  # jamais en double
    assert home_data.set_favorite_tool("nextcloud", False) == ["jellyfin"]
    assert home_data.read()["favorite_tools"] == ["jellyfin"]


@pytest.mark.parametrize("bad", ["", "../etc", "A b", None, "x" * 41])
def test_unknown_names_refused(accueil, bad):
    with pytest.raises(ValueError):
        home_data.set_favorite_tool(bad, True)


def test_api(accueil):
    with TestClient(main.app, base_url="https://testserver") as client:
        login = {"username": "serveur-demo", "password": "demo-mot-de-passe"}
        assert client.post("/api/admin/login", json=login, headers=H).status_code == 200
        assert client.get("/api/tools-favorites", headers=H).json() == {"tools": []}
        answer = client.post("/api/tools-favorites", json={"id": "jellyfin", "favorite": True}, headers=H)
        assert answer.json() == {"tools": ["jellyfin"]}
        refused = client.post("/api/tools-favorites", json={"id": "../x", "favorite": True}, headers=H)
        assert refused.status_code == 400
        assert client.get("/api/tools-favorites", headers=H).json() == {"tools": ["jellyfin"]}
