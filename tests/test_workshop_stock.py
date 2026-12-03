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


def test_starter_categories_fablab_poles_only_missing_ones(alerts):
    workshop_stock.add_category({"name": "laser", "color": "red"})  # déjà là (majuscules à part) : pas en double
    names = [c["name"] for c in workshop_stock.add_starter_categories()]
    assert names[:4] == ["CNC", "Impression 3D", "Couture", "Électronique"] and "Laser" not in names
    assert {"Bois", "Métal", "Outils manuels", "Cuisine"} <= set(names)
    assert workshop_stock.overview()["starter_missing"] == []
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
    drill = workshop_stock.add_item({"name": "Perceuse Visso", "quantity": 1})
    loan = workshop_loans.add_loan(
        {"item": drill["id"], "who": "Paul", "date": "2026-11-01", "remind_days": "14"}, "rob"
    )
    assert loan["thing"] == "Perceuse Visso"
    other = workshop_loans.add_loan({"thing": "Serre-joints x4", "who": "Léa", "date": "2026-11-20"})
    with pytest.raises(ValueError):
        workshop_loans.add_loan({"thing": "", "who": "Paul"})
    with pytest.raises(KeyError):
        workshop_loans.add_loan({"item": "inconnu", "who": "Paul"})
    data = workshop_loans.loans(today="2026-11-30")
    assert [entry["id"] for entry in data["current"]] == [loan["id"], other["id"]]
    assert data["current"][0]["late"] and not data["current"][1]["late"]
    assert [entry["thing"] for entry in workshop_loans.watch_loans(today="2026-11-30")] == ["Perceuse Visso"]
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
            "brand": "Visso",
            "model": "DHP482",
            "serial": "SN123",
            "purchase_date": "2024-12-20",
            "purchase_price": "129 €",
            "purchase_shop": "Magasin de bricolage",
            "warranty_until": "2026-12-20",
        }
    )
    assert drill["brand"] == "Visso" and drill["warranty_until"] == "2026-12-20"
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


def test_tags_custom_fields_and_tool_maintenance(alerts):
    from services import workshop_inventory  # noqa: F401  (chargé avec le stock)

    saw = workshop_stock.add_item(
        {
            "name": "Scie plongeante",
            "tags": "À réparer, valeur élevée, à réparer",
            "custom_fields": [
                {"label": "Lame", "value": "48 dents"},
                {"label": "Notice", "value": "https://exemple.fr/n.pdf"},
                {"label": "", "value": ""},
            ],
            "maintenance": [{"title": "Changer les charbons", "every_days": "180", "next": "2026-12-10"}],
        }
    )
    assert saw["tags"] == ["À réparer", "valeur élevée"] and len(saw["custom_fields"]) == 2
    task = saw["maintenance"][0]
    assert workshop_stock.watch_maintenance(today="2026-12-09") == []
    assert [t["title"] for t in workshop_stock.watch_maintenance(today="2026-12-10")] == ["Changer les charbons"]
    assert workshop_stock.watch_maintenance(today="2026-12-11") == []  # une seule fois
    # Modifier la fiche sans toucher à l'entretien : il garde son id et son état.
    same = workshop_stock.update_item(saw["id"], {"maintenance": [task | {"alerted": True}]})["maintenance"][0]
    assert same["id"] == task["id"] and same["alerted"] is True
    done = workshop_stock.maintenance_done(saw["id"], task["id"], today="2026-12-12")["maintenance"][0]
    assert done["next"] == "2027-06-10" and done["alerted"] is False
    with pytest.raises(ValueError):
        workshop_stock.update_item(saw["id"], {"maintenance": [{"title": "X", "every_days": 0}]})


def test_stats_export_import_and_duplicate(alerts):
    from services import workshop_inventory

    workshop_stock.add_starter_categories()
    cnc = next(c for c in workshop_stock.overview()["categories"] if c["name"] == "CNC")
    workshop_stock.add_item(
        {
            "name": "Fraise 6 mm",
            "category": cnc["id"],
            "purchase_price": "25,80 €",
            "quantity": 1,
            "threshold": 2,
            "tags": ["Usure"],
        }
    )
    workshop_stock.add_item({"name": "Perceuse", "purchase_price": "1 299,90 €"})
    data = workshop_inventory.stats()
    assert data["count"] == 2 and data["value"] == 1325.7 and [i["name"] for i in data["low"]] == ["Fraise 6 mm"]
    assert data["by_category"][0] == {"name": "CNC", "count": 1, "value": 25.8}
    text = workshop_inventory.export_csv()
    assert text.startswith("﻿Numéro;Nom;Catégorie") and "Fraise 6 mm;CNC;" in text and "Usure" in text
    # Réimporter : les noms déjà là sont passés ; une nouvelle ligne crée ses catégorie et emplacement.
    text += "\n;Lame 48 dents;Outils manuels › Scies;Atelier › Mur;;3;pièces;1;;;;;;;;;\n"
    result = workshop_inventory.import_csv(text)
    assert result["added"] == 1 and sorted(result["skipped"]) == ["Fraise 6 mm", "Perceuse"]
    lame = next(i for i in workshop_stock.overview()["items"] if i["name"] == "Lame 48 dents")
    assert lame["asset"] == "000-003" and lame["place_path"] == "Atelier › Mur" and lame["quantity"] == 3
    assert (
        next(c for c in workshop_stock.overview()["categories"] if c["id"] == lame["category"])["path"]
        == "Outils manuels › Scies"
    )
    with pytest.raises(ValueError):
        workshop_inventory.import_csv("Truc;Machin\n1;2")
    copy = workshop_inventory.duplicate(lame["id"])
    again = workshop_inventory.duplicate(lame["id"])
    assert (copy["name"], again["name"]) == ("Lame 48 dents (copie)", "Lame 48 dents (copie 2)")
    assert copy["asset"] == "000-004" and copy["place"] == lame["place"] and copy["folder"] == ""


def test_my_tools_board_status_and_loans(alerts):
    """Mes outils : machines et articles « outil », un statut net chacun, prêté ou pas ; la visserie n'y est pas."""
    from services import workshop_tools

    laser = workshop.add_machine({"name": "Laser", "location": "Fablab"})
    perceuse = workshop_stock.add_item({"name": "Perceuse", "tool": True})
    scie = workshop_stock.add_item({"name": "Scie sauteuse", "tool": True})
    workshop_stock.add_item({"name": "Vis M4", "quantity": 200})
    board = workshop_tools.board("2026-12-02")
    assert [tool["name"] for tool in board["tools"]] == ["Laser", "Perceuse", "Scie sauteuse"]
    assert board["counts"]["ready"] == 3

    loan = workshop_loans.add_loan({"item": perceuse["id"], "who": "Paul", "date": "2026-11-12"})
    workshop_tools.set_condition("item", scie["id"], "repair")
    workshop_tools.set_condition("machine", laser["id"], "out")
    board = workshop_tools.board("2026-12-02")
    by_name = {tool["name"]: tool for tool in board["tools"]}
    assert by_name["Perceuse"]["status"] == "loaned" and "Paul" in by_name["Perceuse"]["detail"]
    assert by_name["Scie sauteuse"]["status"] == "repair" and by_name["Laser"]["status"] == "out"
    assert board["counts"] == {"ready": 0, "loaned": 1, "repair": 1, "maintenance": 0, "out": 1}
    with pytest.raises(ValueError):
        workshop_tools.set_condition("item", scie["id"], "cassé")

    workshop_loans.returned(loan["id"])
    workshop_tools.set_condition("machine", laser["id"], "ok")
    workshop.add_reminder(laser["id"], {"title": "Nettoyer la lentille", "every_days": 7, "last": "2026-11-01"})
    by_name = {tool["name"]: tool for tool in workshop_tools.board("2026-12-02")["tools"]}
    assert by_name["Perceuse"]["status"] == "ready"
    assert by_name["Laser"]["status"] == "maintenance" and "lentille" in by_name["Laser"]["detail"]


def test_my_tools_grouped_by_fablab_pole(alerts):
    """Mes outils : rangés par pôle (la grande catégorie de l'article, ou le pôle choisi pour la machine)."""
    from services import workshop_tools

    laser = workshop_stock.add_category({"name": "Laser", "color": "orange"})
    lentilles = workshop_stock.add_category({"name": "Lentilles", "parent": laser["id"]})
    bois = workshop_stock.add_category({"name": "Bois", "color": "green"})
    machine = workshop.add_machine({"name": "Laserix", "pole": laser["id"]})
    workshop_stock.add_item({"name": "Nettoyeur de lentille", "tool": True, "category": lentilles["id"]})
    workshop_stock.add_item({"name": "Rabot", "tool": True, "category": bois["id"]})
    workshop_stock.add_item({"name": "Mètre", "tool": True})
    board = workshop_tools.board("2026-12-02")
    assert [pole["name"] for pole in board["poles"]] == ["Laser", "Bois"]
    poles = {tool["name"]: tool["pole"] for tool in board["tools"]}
    assert poles == {"Laserix": laser["id"], "Nettoyeur de lentille": laser["id"], "Rabot": bois["id"], "Mètre": None}
    workshop.update_machine(machine["id"], {"pole": bois["id"]})
    assert {t["name"]: t["pole"] for t in workshop_tools.board("2026-12-02")["tools"]}["Laserix"] == bois["id"]


def test_sold_insured_lifetime_warranty_like_homebox(alerts):
    """Ce que Homebox savait aussi : assuré, garantie à vie (et ses détails), sorti du stock (vendu, à qui,
    combien, quand) — l'article reste retrouvable mais quitte le stock, les alertes et la valeur."""
    from services import workshop_inventory

    saw = workshop_stock.add_item({"name": "Scie plongeante", "purchase_price": "400 €", "threshold": 1, "quantity": 1})
    workshop_stock.add_item({"name": "Serre-joints", "purchase_price": "50 €"})
    assert workshop_stock.item(saw["id"])["low"] and workshop_inventory.stats()["value"] == 450
    workshop_stock.update_item(
        saw["id"],
        {
            "insured": True,
            "warranty_lifetime": True,
            "warranty_until": "2026-12-20",
            "warranty_note": "Carte dans le classeur",
        },
    )
    seen = workshop_stock.item(saw["id"])
    assert seen["insured"] and seen["warranty_lifetime"] and seen["warranty_note"] == "Carte dans le classeur"
    assert workshop_stock.watch_warranty(today="2026-12-01") == []  # à vie : pas d'alerte de fin
    workshop_stock.update_item(
        saw["id"], {"gone_date": "2026-12-02", "gone_reason": "sold", "gone_to": "Alex", "gone_price": "250 €"}
    )
    gone = workshop_stock.item(saw["id"])
    assert gone["gone_reason"] == "sold" and gone["gone_to"] == "Alex" and not gone["low"]
    assert workshop_inventory.stats()["value"] == 50 and workshop_inventory.stats()["count"] == 1
    assert workshop_stock.overview()["gone_reasons"]["sold"] == "Vendu"
    for wrong in ({"gone_reason": "volé"}, {"gone_date": "02/12/2026"}):
        with pytest.raises(ValueError):
            workshop_stock.update_item(saw["id"], wrong)
