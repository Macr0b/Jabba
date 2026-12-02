"""Courses : la liste partagée, rangée par magasin, et liée au stock de la Mémoire d'atelier."""

import pytest

from services import price_watch, shopping, workshop, workshop_loans, workshop_stock


@pytest.fixture
def courses(tmp_path, monkeypatch):
    monkeypatch.setattr(shopping, "STATE_FILE", str(tmp_path / "courses.json"))
    monkeypatch.setattr(workshop, "STATE_FILE", str(tmp_path / "atelier.json"))
    monkeypatch.setattr(workshop_stock, "STATE_FILE", str(tmp_path / "atelier-stock.json"))
    monkeypatch.setattr(workshop_loans, "STATE_FILE", str(tmp_path / "atelier-prets.json"))
    monkeypatch.setattr(price_watch, "STATE_FILE", str(tmp_path / "veille-prix.json"))
    shopping.set_enabled(True)


def test_several_at_once_no_double_and_store_remembered(courses):
    added = shopping.add({"name": "lait, œufs ; pain", "store": "Marché"}, "rob")
    assert [line["name"] for line in added] == ["lait", "œufs", "pain"]
    assert shopping.add({"name": "Lait"})[0]["id"] == added[0]["id"]  # déjà sur la liste : pas en double
    with pytest.raises(ValueError):
        shopping.add({"name": " , "})
    shopping.update(added[0]["id"], {"checked": True})
    assert shopping.clear_checked() == 1
    data = shopping.overview()
    assert [line["name"] for line in data["items"]] == ["œufs", "pain"]
    assert data["recent"] == ["lait"] and data["stores"] == ["Marché"]
    assert shopping.add({"name": "lait"})[0]["store"] == "Marché"  # le magasin de la dernière fois


def test_favorites_shown_only_when_not_on_the_list(courses):
    shopping.set_favorite("Café", True)
    assert shopping.overview()["favorites"] == ["Café"]
    line = shopping.add({"name": "café"})[0]
    assert shopping.overview()["favorites"] == []
    shopping.delete(line["id"])
    shopping.set_favorite("café", False)
    assert shopping.overview()["all_favorites"] == []


def test_low_stock_arrives_by_itself_then_bought_goes_back_to_stock(courses):
    workshop.set_enabled(True)
    supplier = {"name": "Würth", "url": "https://exemple.fr/vis", "price": "9 €"}
    vis = workshop_stock.add_item({"name": "Vis M4", "quantity": 3, "threshold": 5, "suppliers": [supplier]})
    workshop_stock.add_item({"name": "Colle", "quantity": 10, "threshold": 2})
    [line] = shopping.overview()["stock"]
    assert line["name"] == "Vis M4" and line["store"] == "Würth" and line["url"] == "https://exemple.fr/vis"
    assert line["suggested"] == 7  # de quoi revenir au double du seuil
    shopping.stock_skip(vis["id"])
    assert shopping.overview()["stock"] == []  # pas cette fois…
    workshop_stock.adjust(vis["id"], -1)
    assert len(shopping.overview()["stock"]) == 1  # … jusqu'au prochain changement
    shopping.stock_bought(vis["id"], "7")
    assert workshop_stock.item(vis["id"])["quantity"] == 9 and shopping.overview()["stock"] == []
    with pytest.raises(ValueError):
        shopping.stock_bought(vis["id"], "0")


def test_no_stock_lines_without_the_workshop(courses):
    assert shopping.overview()["stock"] == [] and shopping.overview()["stock_linked"] is False
