"""Les échéances repérées dans un papier : bonnes dates, bon type, seulement à venir ; « Me prévenir » en fait
un champ date avec rappel, « Ignorer » ne la propose plus."""

import datetime

import pytest
from test_papers import shelf  # noqa: F401 (le décor des papiers)

from services import papers, papers_deadlines, papers_ocr

TODAY = datetime.date(2026, 12, 8)
FACTURE = """FACTURE n° 2026-118 du 02/12/2026
Montant à payer avant le 31/12/2026 par virement.
Garantie constructeur de 2 ans.
Contrat d'entretien : résiliation possible jusqu'au 15 mars 2027, il prend fin le 30.06.2027.
Ancienne échéance réglée le 01/01/2025. Carte valable jusqu'au 2031-04-30."""


def test_found_with_their_kind():
    found = {(item["kind"], item["date"]) for item in papers_deadlines.find(FACTURE, "2026-12-02", TODAY)}
    assert ("paiement", "2026-12-31") in found
    assert ("resiliation", "2027-03-15") in found
    assert ("contrat", "2027-06-30") in found
    assert ("expiration", "2031-04-30") in found
    assert ("garantie", "2028-12-02") in found  # 2 ans depuis la date du document
    assert not any(date.startswith("2025") or date == "2026-12-02" for _, date in found)  # passé, ou date seule


def test_nothing_in_a_plain_letter():
    assert papers_deadlines.find("Bonjour, rendez-vous le 12/01/2027 à 10 h.", "", TODAY) == []
    assert papers_deadlines.find("à payer avant le 31/02/2027", "", TODAY) == []  # date impossible


@pytest.fixture
def invoice(shelf, monkeypatch):  # noqa: F811
    tmp_path, _ = shelf
    monkeypatch.setattr(papers_ocr, "read", lambda path: {"text": FACTURE, "pages": 1, "ocr": False})
    monkeypatch.setattr(papers_ocr, "thumbnail", lambda path: b"")
    monkeypatch.setattr(
        papers_deadlines.datetime, "date", type("D", (datetime.date,), {"today": staticmethod(lambda: TODAY)})
    )
    papers.set_root("Mes dossiers/Papiers")
    (tmp_path / "facture.pdf").write_bytes(b"%PDF facture")
    return papers.add_file(str(tmp_path / "facture.pdf"), "facture.pdf")


def test_accept_makes_a_reminded_date_field_and_dismiss_hides(invoice):
    pending = papers_deadlines.pending(invoice["id"])
    assert any(item["kind"] == "paiement" for item in pending)
    papers_deadlines.accept(invoice["id"], "paiement", "2026-12-31")
    field = next(f for f in papers._read()["fields"] if f["name"] == "Paiement à faire")
    assert field["kind"] == "date" and field["remind_days"] == 5
    assert papers.document(invoice["id"])["fields"][field["id"]] == "2026-12-31"
    papers_deadlines.dismiss(invoice["id"], "contrat", "2027-06-30")
    left = {(item["kind"], item["date"]) for item in papers_deadlines.pending(invoice["id"])}
    assert ("paiement", "2026-12-31") not in left and ("contrat", "2027-06-30") not in left
    assert ("resiliation", "2027-03-15") in left
    papers_deadlines.accept(invoice["id"], "resiliation", "2027-03-15")  # le champ suivant, à côté du premier
    assert len(papers.document(invoice["id"])["fields"]) == 2
    with pytest.raises(ValueError):
        papers_deadlines.accept(invoice["id"], "inconnu", "2027-01-01")
