"""Notes de frais et frais kilométriques (onglets de Papiers) : la facture lue arrive sur la fiche, se corrige
(le nom du vendeur corrigé est retenu), la fiche se génère au style du modèle avec les factures à la suite et
se range dans Papiers ; les trajets au barème officiel (tranches de l'année) ou au prix fixe, la distance par
OpenStreetMap. Données inventées."""

import datetime
import subprocess

import httpx
import pytest
from test_expense_reader import MARKET, SHOP
from test_papers import _minimal_pdf

from services import disk_browser, expense_mileage, expense_pdf, expenses, papers


@pytest.fixture
def office(tmp_path, monkeypatch):
    mine = tmp_path / "mes-dossiers"
    mine.mkdir()
    monkeypatch.setenv("DOSSIERS_DISQUE", f"Mes dossiers={mine}")
    monkeypatch.setenv("JABBA_SANS_BAC_A_SABLE", "1")
    monkeypatch.setattr(disk_browser, "TRASH_NAME", str(tmp_path / "corbeille"))
    monkeypatch.setattr(papers.files_source, "known_disks", lambda: {})
    for name, value in (("STATE_FILE", "papiers.json"), ("TEXT_DIR", "textes"), ("THUMB_DIR", "apercus")):
        monkeypatch.setattr(papers, name, str(tmp_path / value))
    monkeypatch.setattr(papers, "_queue", lambda document_id: papers._process(document_id))
    monkeypatch.setattr(expenses, "STATE_FILE", str(tmp_path / "notes-de-frais.json"))
    monkeypatch.setattr(expenses, "CACHE_DIR", str(tmp_path / "notes-de-frais"))
    papers.set_enabled(True)
    papers.set_root("/Mes dossiers/Papiers")
    texts = {}
    real_document = papers.document
    monkeypatch.setattr(
        papers,
        "document",
        lambda paper_id: {**real_document(paper_id), **({"text": texts[paper_id]} if paper_id in texts else {})},
    )

    def invoice(name, text):
        path = tmp_path / f"{name}.pdf"
        path.write_bytes(_minimal_pdf(f"Facture {name}"))
        document = papers.add_file(str(path), f"{name}.pdf", "serveur-test")
        texts[document["id"]] = text
        return document["id"]

    return invoice


def _pdf_text(path_or_bytes, tmp_path):
    if isinstance(path_or_bytes, bytes):
        (tmp_path / "x.pdf").write_bytes(path_or_bytes)
        path_or_bytes = tmp_path / "x.pdf"
    pages = subprocess.run(["pdfinfo", str(path_or_bytes)], capture_output=True, text=True).stdout
    text = subprocess.run(["pdftotext", "-layout", str(path_or_bytes), "-"], capture_output=True, text=True).stdout
    return text, int(next(line.split()[-1] for line in pages.splitlines() if line.startswith("Pages:")))


def test_an_invoice_fills_the_sheet_then_the_pdf_lands_in_papers(office, tmp_path):
    expenses.save_settings("rob", {"name": "Nom Test", "manager": "Gérant Test", "sign": False})
    shop = office("magasin", SHOP)
    invoice = expenses.add_invoice("rob", shop)
    assert invoice["vendor"] == "Brico du Coin" and invoice["checked"] and len(invoice["lines"]) == 2
    with pytest.raises(ValueError, match="déjà sur la fiche"):
        expenses.add_invoice("rob", shop)
    # le vendeur corrigé est retenu pour la prochaine facture de ce vendeur
    expenses.edit_draft("rob", {"invoices": [{"id": invoice["id"], "vendor": "Brico Coin Centre"}]})
    expenses.add_invoice("rob", office("en-ligne", MARKET))
    seen = expenses.state("rob")
    assert seen["draft"]["totals"] == {"ht": 93.06, "tva": 18.61, "ttc": 111.67}
    assert seen["draft"]["period"].endswith(str(datetime.date.today().year))
    other = office("magasin-bis", SHOP.replace("0457700012345", "0457700099999"))
    assert expenses.add_invoice("rob", other)["vendor"] == "Brico Coin Centre"
    expenses.remove_invoice("rob", expenses.state("rob")["draft"]["invoices"][-1]["id"])
    found = expenses.generate("rob", "serveur-test", with_mileage=False)
    assert found["number"] == f"NDF-{datetime.date.today().year}-001"
    text, pages = _pdf_text(papers.real_path(found["document"]), tmp_path)
    assert pages == 3  # la fiche, puis les deux factures
    assert "TOTAL GÉNÉRAL : 111,67 €" in text and "Facture Brico Coin Centre N° 0457700012345" in text
    after = expenses.state("rob")
    assert after["draft"]["invoices"] == [] and after["history"][0]["total"] == 111.67
    assert expenses.state("autre")["draft"]["invoices"] == []  # chacun sa fiche


def test_corrected_lines_are_checked(office):
    invoice = expenses.add_invoice("rob", office("magasin", SHOP))
    change = {"id": invoice["id"], "lines": [{"label": "Peinture", "ht": 40, "rate": 20, "tva": 8}]}
    draft = expenses.edit_draft("rob", {"invoices": [change]})["draft"]
    assert draft["invoices"][0]["checked"] is False  # 48 € ne retombe pas sur les 51,70 € de la facture
    with pytest.raises(ValueError, match="incomplet"):
        expenses.edit_draft("rob", {"invoices": [{"id": invoice["id"], "lines": [{"label": "", "ht": 1}]}]})


def test_the_official_scale_and_its_tranches():
    assert expense_mileage.yearly(5, 1000) == pytest.approx(636.0)
    assert expense_mileage.yearly(5, 5000) == pytest.approx(expense_mileage.yearly(5, 5000.0))
    assert expense_mileage.yearly(5, 10000) == pytest.approx(10000 * 0.357 + 1395)
    assert expense_mileage.yearly(7, 30000) == pytest.approx(30000 * 0.470)
    assert expense_mileage.yearly(2, 100) == expense_mileage.yearly(3, 100)  # 3 CV et moins
    # le barème électrique publié (service-public.gouv.fr), pas un simple × 1,2
    assert expense_mileage.BAREME_ELECTRIC[5] == ((0.763, 0), (0.428, 1674), (0.512, 0))
    assert expense_mileage.BAREME_ELECTRIC[7] == ((0.836, 0), (0.473, 1818), (0.564, 0))
    assert expense_mileage.yearly(5, 100, electric=True) == pytest.approx(76.3)
    assert expense_mileage.yearly(5, 10000, electric=True) == pytest.approx(5954)  # exemple officiel
    assert expense_mileage.yearly(5, 4000) == pytest.approx(2544)  # exemple de service-public.gouv.fr
    # d'une tranche à l'autre, le barème officiel ne fait qu'un petit écart (appliqué tel quel)
    for power in range(3, 8):
        for limit in expense_mileage.LIMITS:
            gap = expense_mileage.yearly(power, limit + 0.001) - expense_mileage.yearly(power, limit)
            assert abs(gap) < 20


def test_trips_scale_fixed_price_and_usual_trips(office, monkeypatch):
    monkeypatch.setattr(expense_mileage, "route_km", lambda start, end: 73)
    expenses.save_settings("rob", {"power": 5, "mode": "scale"})
    expense_mileage.add_trip("rob", {"start": "Ville A", "end": "Ville B", "round_trip": True, "reason": "Achats"})
    seen = expenses.state("rob")
    assert seen["mileage"]["trips"][0]["km"] == 146 and seen["mileage"]["total"] == pytest.approx(round(146 * 0.636, 2))
    assert seen["places"][0]["km"] == 73  # un trajet calculé devient un trajet habituel
    expenses.save_settings("rob", {"mode": "fixed", "per_km": 0.5})
    assert expenses.state("rob")["mileage"]["total"] == 73.0
    assert "0,500 € par km" in expenses.state("rob")["mileage"]["scale"]
    with pytest.raises(ValueError, match="Départ et arrivée"):
        expense_mileage.add_trip("rob", {"start": "", "end": "B"})
    with pytest.raises(ValueError, match="hors limites"):
        expense_mileage.add_trip("rob", {"start": "A", "end": "B", "km": 9000})
    trip = expenses.state("rob")["mileage"]["trips"][0]
    assert expense_mileage.remove_trip("rob", trip["id"])["mileage"]["trips"] == []


def test_route_distance_from_openstreetmap(monkeypatch):
    calls = []

    def answer(request):
        calls.append(request.url.host)
        if "nominatim" in request.url.host:
            assert request.headers["User-Agent"].startswith("Jabba")
            return httpx.Response(200, json=[{"lon": "7.75", "lat": "48.58"}])
        return httpx.Response(200, json={"routes": [{"distance": 72640.0}]})

    real_client = httpx.Client
    monkeypatch.setattr(
        expense_mileage.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(answer), **kw)
    )
    monkeypatch.setattr(expense_mileage.time, "sleep", lambda seconds: None)
    assert expense_mileage.route_km("Ville A", "Ville B") == 73
    assert calls == ["nominatim.openstreetmap.org", "nominatim.openstreetmap.org", "router.project-osrm.org"]


def test_the_pdf_follows_the_template_and_paginates(tmp_path):
    line = {"label": "Article de test assez long pour passer à la ligne dans la case description", "ht": 10.0,
            "rate": 20.0, "tva": 2.0, "qty": 1}  # fmt: skip
    invoices = [
        {"date": "2026-12-01", "vendor": f"Vendeur {i}", "number": f"F{i:04d}", "lines": [line]} for i in range(30)
    ]
    sheet = {"name": "Nom Test", "manager": "Gérant Test", "period": "Décembre 2026", "object": "Achats",
             "date": "14/12/2026", "invoices": invoices,
             "signature": {"ratio": 3, "strokes": [[[0.1, 0.5], [0.5, 0.2], [0.9, 0.6]]]}}  # fmt: skip
    text, pages = _pdf_text(expense_pdf.purchases(sheet), tmp_path)
    assert pages >= 2 and text.count("Description / Objet") == pages  # l'en-tête répété sur chaque page
    assert "TOTAL GÉNÉRAL : 360,00 €" in text and "Page 2 / " in text and "Le gérant" in text
    trips = {**sheet, "vehicle": "5 CV · AB-000-CD", "scale": "Barème test",
             "trips": [{"date": "2026-12-02", "start": "A", "end": "B", "round_trip": True, "km": 20, "amount": 12.72}]}  # fmt: skip
    text, pages = _pdf_text(expense_pdf.both({**sheet, "invoices": invoices[:1]}, trips), tmp_path)
    assert "FICHE DE FRAIS KILOMÉTRIQUES" in text and "TOTAL À REMBOURSER (achats + kilomètres) : 24,72 €" in text
    assert expense_pdf.money(1234.5) == "1 234,50 €"
    assert expense_pdf.wrap("un mot", 1000, 9) == ["un mot"]


def test_a_card_is_read_but_nothing_is_saved(monkeypatch):
    """Carte grise ou pièce d'identité : rangée dans Papiers, lue, renvoyée pour le formulaire ; illisible : on le dit."""
    stored = []
    monkeypatch.setattr(expenses, "_store", lambda login, path, name, who: stored.append(name) or "doc-1")
    text = {"doc-1": "A AB-123-CD\nD.1 MARQUE\nD.3 MODELE\nP.3 ES\nP.6 5"}
    monkeypatch.setattr(expenses, "_text", lambda paper_id: ({"id": paper_id}, text[paper_id]))
    result = expenses.read_card("serveur-test", "/tmp/x", "carte-grise.jpg", "vehicle", "test")
    assert result["read"]["power"] == 5 and result["paper"] == "doc-1" and stored == ["carte-grise.jpg"]
    assert expenses.state("serveur-test")["settings"]["plate"] == ""  # rien d'enregistré sans « Enregistrer »
    text["doc-1"] = "flou"
    with pytest.raises(ValueError, match="Rien de lisible"):
        expenses.read_card("serveur-test", "/tmp/x", "photo.jpg", "identity", "test")
    with pytest.raises(ValueError):
        expenses.read_card("serveur-test", "/tmp/x", "photo.jpg", "autre", "test")
