"""Le rangement des cartes : ordre et cartes masquées, par écran ; rien d'autre qu'une liste d'identifiants."""

import json

import pytest

from services import card_order


@pytest.fixture(autouse=True)
def fichiers(tmp_path, monkeypatch):
    monkeypatch.setattr(card_order, "ORDER_FILE", str(tmp_path / "rangement.json"))
    monkeypatch.setattr(card_order, "OLD_FILE", str(tmp_path / "ordre-etabli.json"))
    return tmp_path


def test_empty_at_start():
    for ecran in card_order.SCREENS:
        assert card_order.read(ecran) == {"order": [], "hidden_items": []}


def test_order_and_hidden_cards_per_screen():
    card_order.save("workbench", ["jellyfin", "adguard-home", "jellyfin"], ["immich"])
    card_order.save("home-tiles", ["/Mes dossiers/Atelier", "/R2-D2"], [])
    assert card_order.read("workbench") == {"order": ["jellyfin", "adguard-home"], "hidden_items": ["immich"]}
    assert card_order.read("home-tiles")["order"] == ["/Mes dossiers/Atelier", "/R2-D2"]
    assert card_order.read("home-measures") == {"order": [], "hidden_items": []}  # un écran ne touche pas les autres


def test_old_file_taken_over(fichiers):
    (fichiers / "ordre-etabli.json").write_text(json.dumps({"order": ["atelier", "jellyfin"]}))
    assert card_order.read("workbench") == {"order": ["atelier", "jellyfin"], "hidden_items": []}


@pytest.mark.parametrize("order", [None, "jellyfin", [1], [""], ["a\nb"], ["x" * 301], ["ok"] * 201, [{"id": "x"}]])
def test_order_refused(order):
    with pytest.raises(ValueError):
        card_order.save("workbench", order)
    assert card_order.read("workbench") == {"order": [], "hidden_items": []}


def test_unknown_screen():
    with pytest.raises(ValueError):
        card_order.read("../etc")
    with pytest.raises(ValueError):
        card_order.save("systeme", [])


def test_home_tools_can_be_arranged():
    """« Mes outils » de l'Accueil (et le menu, qui suit le même ordre) se range comme les autres écrans."""
    card_order.save("home-tools", ["veille", "papiers"], ["courses"])
    assert card_order.read("home-tools") == {"order": ["veille", "papiers"], "hidden_items": ["courses"]}
