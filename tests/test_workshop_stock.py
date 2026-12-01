"""Mémoire d'atelier : stock (catégories, articles, fournisseurs, seuils), prêts, étiquettes à QR code."""

import pytest

from services import workshop, workshop_loans, workshop_stock


@pytest.fixture
def alerts(tmp_path, monkeypatch):
    monkeypatch.setattr(workshop, "STATE_FILE", str(tmp_path / "atelier.json"))
    monkeypatch.setattr(workshop_stock, "STATE_FILE", str(tmp_path / "atelier-stock.json"))
    monkeypatch.setattr(workshop_loans, "STATE_FILE", str(tmp_path / "atelier-prets.json"))
    sent = []
    monkeypatch.setattr(workshop.notifications, "send", lambda *a, **k: sent.append(a))
    workshop.set_enabled(True)
    return sent


def test_categories_three_levels_colors_and_order(alerts):
    laser = workshop_stock.add_category({"name": "Laser", "color": "orange"})
    lentilles = workshop_stock.add_category({"name": "Lentilles", "parent": laser["id"]})
    deux = workshop_stock.add_category({"name": "2 pouces", "parent": lentilles["id"]})
    with pytest.raises(ValueError):
        workshop_stock.add_category({"name": "Trop loin", "parent": deux["id"]})  # pas de 4e niveau
    with pytest.raises(ValueError):
        workshop_stock.add_category({"name": "laser"})  # existe déjà au même niveau
    workshop_stock.add_category({"name": "Lentilles"})  # même nom ailleurs : permis
    tree = workshop_stock.overview()["categories"]
    assert [(c["path"], c["depth"]) for c in tree][:3] == [
        ("Laser", 1),
        ("Laser › Lentilles", 2),
        ("Laser › Lentilles › 2 pouces", 3),
    ]
    assert {c["color"] for c in tree[:3]} == {"orange"}  # la couleur de la grande catégorie
    with pytest.raises(ValueError):
        workshop_stock.update_category(lentilles["id"], {"color": "blue"})  # couleur : grandes catégories seulement
    with pytest.raises(ValueError):
        workshop_stock.update_category(laser["id"], {"color": "fuchsia"})
    workshop_stock.update_category(laser["id"], {"name": "Découpe laser", "color": "red"})
    workshop_stock.move_category(laser["id"], "down")
    tops = [c["name"] for c in workshop_stock.overview()["categories"] if c["depth"] == 1]
    assert tops == ["Lentilles", "Découpe laser"]
    vis = workshop_stock.add_item({"name": "Lentille ZnSe", "category": deux["id"]})
    workshop_stock.delete_category(laser["id"])  # tout ce qu'elle contient part ; l'article reste
    assert [c["name"] for c in workshop_stock.overview()["categories"]] == ["Lentilles"]
    assert workshop_stock.item(vis["id"])["category"] is None


def test_starter_categories_once(alerts):
    names = [c["name"] for c in workshop_stock.add_starter_categories()]
    assert names == ["Laser", "CNC", "Outils manuels", "Cuisine"]
    with pytest.raises(ValueError):
        workshop_stock.add_starter_categories()


def test_item_suppliers_with_links_and_machines(alerts):
    cnc = workshop.add_machine({"name": "CNC"})
    item = workshop_stock.add_item(
        {
            "name": "Fraise 6 mm 2 dents",
            "quantity": "2,5",
            "unit": "pièces",
            "machines": [cnc["id"]],
            "suppliers": [
                {"name": "Fraisesonline", "url": "https://exemple.fr/fraise-6", "price": "12,90 €", "ref": "F6-2D"},
                {"name": "Magasin du coin", "url": "", "price": "15 €"},
                {"name": "", "url": ""},  # ligne vide ignorée
            ],
        },
        "rob",
    )
    assert item["quantity"] == 2.5 and len(item["suppliers"]) == 2 and item["by"] == "rob"
    assert workshop_stock.item(item["id"])["machine_names"] == ["CNC"]
    assert [i["id"] for i in workshop_stock.items_for_machine(cnc["id"])] == [item["id"]]
    for bad in ("javascript:alert(1)", "ftp://exemple.fr", "exemple.fr"):
        with pytest.raises(ValueError):
            workshop_stock.update_item(item["id"], {"suppliers": [{"name": "X", "url": bad}]})
    with pytest.raises(KeyError):
        workshop_stock.update_item(item["id"], {"machines": ["inconnue"]})
    with pytest.raises(ValueError):
        workshop_stock.add_item({"name": "fraise 6 MM 2 dents"})  # même nom
    workshop_stock.update_item(item["id"], {"note": "Pour le MDF"})
    assert workshop_stock.item(item["id"])["suppliers"][0]["ref"] == "F6-2D"  # le reste ne bouge pas


def test_threshold_alert_once_then_again_after_restock(alerts):
    item = workshop_stock.add_item({"name": "Fraise 3 mm", "quantity": 4, "threshold": "2"})
    assert workshop_stock.watch_stock() == []
    workshop_stock.adjust(item["id"], -1)
    assert workshop_stock.adjust(item["id"], -1)["quantity"] == 2
    assert workshop_stock.overview()["low"] == 1
    assert len(workshop_stock.watch_stock()) == 1 and "Fraise 3 mm" in alerts[0][1]
    assert workshop_stock.watch_stock() == []  # une seule fois
    workshop_stock.adjust(item["id"], 5)  # racheté
    workshop_stock.adjust(item["id"], -6)
    assert workshop_stock.item(item["id"])["quantity"] == 1
    assert len(workshop_stock.watch_stock()) == 1  # repassé sous le seuil : nouvelle alerte
    assert workshop_stock.adjust(item["id"], -10)["quantity"] == 0  # jamais sous zéro
    workshop_stock.update_item(item["id"], {"threshold": ""})
    assert workshop_stock.item(item["id"])["low"] is False  # sans seuil, jamais à racheter


def test_no_alert_when_the_tool_is_off(alerts):
    workshop_stock.add_item({"name": "Colle", "quantity": 0, "threshold": 1})
    workshop.set_enabled(False)
    assert workshop_stock.watch_stock() == [] and alerts == []


def test_loans_reminder_and_return(alerts):
    drill = workshop_stock.add_item({"name": "Perceuse Makita", "quantity": 1})
    loan = workshop_loans.add_loan(
        {"item": drill["id"], "who": "Paul", "date": "2026-11-01", "remind_days": "14"}, "rob"
    )
    assert loan["thing"] == "Perceuse Makita"
    other = workshop_loans.add_loan({"thing": "Serre-joints x4", "who": "Léa", "date": "2026-11-20"})
    with pytest.raises(ValueError):
        workshop_loans.add_loan({"thing": "", "who": "Paul"})
    with pytest.raises(KeyError):
        workshop_loans.add_loan({"item": "inconnu", "who": "Paul"})
    data = workshop_loans.loans(today="2026-11-30")
    assert [entry["id"] for entry in data["current"]] == [loan["id"], other["id"]]
    assert data["current"][0]["late"] and not data["current"][1]["late"]
    assert [entry["thing"] for entry in workshop_loans.watch_loans(today="2026-11-30")] == ["Perceuse Makita"]
    assert [entry["id"] for entry in workshop_loans.watch_loans(today="2026-12-30")] == [other["id"]] and len(
        alerts
    ) == 2
    workshop_loans.returned(loan["id"], today="2026-12-01")
    data = workshop_loans.loans(today="2026-12-01")
    assert data["returned"][0]["returned"] == "2026-12-01" and len(data["current"]) == 1
    workshop_loans.delete_loan(other["id"])
    assert workshop_loans.loans()["current"] == []


def test_asset_numbers_given_once_and_kept(alerts, tmp_path):
    import json

    first = workshop_stock.add_item({"name": "Scie sauteuse"})
    second = workshop_stock.add_item({"name": "Ponceuse"})
    assert (first["asset"], second["asset"]) == ("000-001", "000-002")
    workshop_stock.delete_item(first["id"])
    assert workshop_stock.add_item({"name": "Défonceuse"})["asset"] == "000-003"  # jamais réutilisé
    # Articles d'avant la 0.20 : un numéro chacun, dans l'ordre, à la première lecture.
    path = tmp_path / "atelier-stock.json"
    state = json.loads(path.read_text())
    for entry in state["items"]:
        entry.pop("asset")
    state.pop("next_asset")
    path.write_text(json.dumps(state))
    assert [i["asset"] for i in workshop_stock.overview()["items"]] == ["000-002", "000-001"]  # tri par nom
    assert workshop_stock.add_item({"name": "Visseuse"})["asset"] == "000-003"


def test_locations_tree_and_what_is_inside(alerts):
    atelier = workshop_stock.add_place({"name": "Atelier"})
    etagere = workshop_stock.add_place({"name": "Étagère du fond", "parent": atelier["id"]})
    bac = workshop_stock.add_place({"name": "Bac 3", "parent": etagere["id"]})
    with pytest.raises(ValueError):
        workshop_stock.add_place({"name": "Trop loin", "parent": bac["id"]})
    with pytest.raises(ValueError):
        workshop_stock.update_place(atelier["id"], {"color": "red"})  # pas de couleur pour un emplacement
    vis = workshop_stock.add_item({"name": "Vis M4", "place": bac["id"], "location": "côté gauche"})
    workshop_stock.add_item({"name": "Serre-joints", "place": atelier["id"]})
    assert workshop_stock.item(vis["id"])["place_path"] == "Atelier › Étagère du fond › Bac 3"
    inside = workshop_stock.place(atelier["id"])
    assert [i["name"] for i in inside["items"]] == ["Serre-joints", "Vis M4"]  # sous-emplacements compris
    assert [c["name"] for c in inside["children"]] == ["Étagère du fond"]
    assert [i["name"] for i in workshop_stock.place(bac["id"])["items"]] == ["Vis M4"]
    with pytest.raises(KeyError):
        workshop_stock.update_item(vis["id"], {"place": "inconnu"})
    workshop_stock.delete_place(etagere["id"])
    assert (
        workshop_stock.item(vis["id"])["place"] is None and workshop_stock.item(vis["id"])["location"] == "côté gauche"
    )


def test_purchase_warranty_alert_a_month_before(alerts):
    drill = workshop_stock.add_item(
        {
            "name": "Perceuse",
            "brand": "Makita",
            "model": "DHP482",
            "serial": "SN123",
            "purchase_date": "2024-12-20",
            "purchase_price": "129 €",
            "purchase_shop": "Leroy Merlin",
            "warranty_until": "2026-12-20",
        }
    )
    assert drill["brand"] == "Makita" and drill["warranty_until"] == "2026-12-20"
    with pytest.raises(ValueError):
        workshop_stock.update_item(drill["id"], {"warranty_until": "20/12/2026"})
    assert workshop_stock.watch_warranty(today="2026-11-19") == []  # plus d'un mois avant
    assert [e["name"] for e in workshop_stock.watch_warranty(today="2026-11-21")] == ["Perceuse"]
    assert workshop_stock.item(drill["id"])["warranty_soon"] is not None
    assert workshop_stock.watch_warranty(today="2026-11-25") == []  # une seule fois
    workshop_stock.update_item(drill["id"], {"warranty_until": "2027-06-01"})  # prolongée : nouvelle alerte plus tard
    assert [e["name"] for e in workshop_stock.watch_warranty(today="2027-05-10")] == ["Perceuse"]
    assert workshop_stock.watch_warranty(today="2027-07-01") == []  # finie : plus d'alerte


def test_attachments_root(alerts):
    assert workshop_stock.overview()["attachments_root"] == ""
    workshop_stock.set_attachments_root("/Documents/Atelier")
    assert workshop_stock.overview()["attachments_root"] == "/Documents/Atelier"
    with pytest.raises(ValueError):
        workshop_stock.set_attachments_root("")
