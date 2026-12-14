"""Notes de frais : le lecteur de factures. Factures inventées (noms, adresses et numéros fictifs), qui
reprennent les formes rencontrées : achat en magasin (HT et TVA sous chaque article), commande sur une place
de marché (« Vendu par », récapitulatif en page 2), facture d'artisan en HT, ticket de caisse sans tableau ;
et la même facture lue en photo (sans l'alignement des colonnes)."""

import re

from services import expense_reader

SHOP = """
                                 FACTURE N° 0457700012345 DUPLICATA
                                                    Ticket 1234 / Date de vente : 02/11/2026
                                                         Exemplaire client / Date d'émission : 02/11/2026
Brico du Coin Centre
12 rue des Essais                                                                  MR Client Test
99000 VILLE-TEST                                                                   1 rue Imaginaire
N°       Réf                              Désignation article                                Prix unit.          Remise      Prix            Quantité         Total TTC
        Article                                                                                TTC                         unit. TTC
                       PEINTURE
1    95310000          1PX ENDUIT FACADE 15KG BLANC                                              10.90 €                     10.90 €           2                     21.80 €
                       Tx TVA : 20.0 Montant TVA : 3.63 € Montant HT
                       : 18.17 €
                       JARDIN
2    63770000          GRILLAGE GALVA 25MM                                                       29.90 €                     29.90 €           1                     29.90 €
                       1M50X5M
                       Tx TVA : 20.0 Montant TVA : 4.98 € Montant HT
                       : 24.92 €
                                  Total HT                 Montant TVA
 TVA 20.00%                                   43.09 €                           8.61 €        Total TTC sans remise         51.70 €
 Total TVA                                    43.09 €                           8.61 €        Total TTC remise               0.00 €
                                                                                              Total TTC                     51.70 €
                                      S.A. BRICO DU COIN FRANCE - Capital de 1 000 000 - 000 000 000 RCS VILLE
"""

MARKET = """
                                                                                                Facture
                                                                                     Vendu par
                                                                                     AtelierLumenTradingCompany
                                                                                     Date de la facture/Date de la livraison      08.10.2026
                                                                                     Numéro de la facture                         FR00TEST1234
                                                                                     Total à payer                                59,97 €
   Détails de la facture
   Description                                                              Qté    Prix Unitaire    Taux TVA    Prix Unitaire    Total
                                                                                         HT                          TTC          TTC
   1 Pièce Sac Lavable pour Aspirateur Modèle 487                            1        16,65 €        20 %        19,99 €      19,99 €
   | B000TEST01
   ASIN: B000TEST01
   1 Pièce Sac Lavable pour Aspirateur Modèle 487                            2        16,66 €        20 %        19,99 €      39,98 €
   | B000TEST01
   Frais d'expédition                                                                 0,00 €                    0,00 €       0,00 €
                                                                         Facture Total                                    59,97 €
                                                                                                          Page 1 de 2
\f                                                                                       Numéro de la facture FR00TEST1234
                                                                         Taux TVA          Total HT        TVA
                                                                           20 %             49,97 €      10,00 €
"""

CRAFTSMAN = """
MENUISERIE DES TESTS
Facture n° F-2026-0042                      Date de facture : 15 novembre 2026
Désignation                         Qté      Prix unitaire HT      Total HT
Pose d'étagères en chêne             1           320,00               320,00
Fourniture visserie inox             2            12,50                25,00
                                               Total HT               345,00
                                               TVA 20 %                69,00
                                               Total TTC              414,00
"""

TICKET = """
QUINCAILLERIE TEST
LE 21/11/2026 14:02
VIS INOX 4X40               7,90
CHEVILLES 8MM               4,20
COLLE BOIS 250G             6,90
TOTAL                      19,00
DONT TVA 20%                3,17
CB                         19,00
"""


def test_shop_invoice_with_vat_under_each_item():
    found = expense_reader.parse(SHOP)
    assert found["vendor"] == "Brico du Coin" and found["number"] == "0457700012345"
    assert found["date"] == "2026-11-02"
    assert [(line["label"], line["qty"], line["ht"], line["tva"]) for line in found["lines"]] == [
        ("1PX ENDUIT FACADE 15KG BLANC", 2, 18.17, 3.63),
        ("GRILLAGE GALVA 25MM 1M50X5M", 1, 24.92, 4.98),
    ]
    assert (found["total_ht"], found["total_tva"], found["total_ttc"], found["checked"]) == (43.09, 8.61, 51.7, True)


def test_marketplace_invoice_merges_the_same_item_and_spreads_the_vat():
    found = expense_reader.parse(MARKET)
    assert found["vendor"] == "AtelierLumenTradingCompany" and found["number"] == "FR00TEST1234"
    assert found["date"] == "2026-10-08"
    assert len(found["lines"]) == 1
    line = found["lines"][0]
    assert line["qty"] == 3 and line["ht"] == 49.97 and line["tva"] == 10.0 and line["rate"] == 20.0
    assert found["total_ttc"] == 59.97 and found["checked"]


def test_craftsman_invoice_in_ht():
    found = expense_reader.parse(CRAFTSMAN)
    assert found["number"] == "F-2026-0042" and found["date"] == "2026-11-15"
    assert [(line["ht"], line["tva"]) for line in found["lines"]] == [(320.0, 64.0), (25.0, 5.0)]
    assert found["total_ttc"] == 414.0 and found["checked"]


def test_ticket_without_a_table():
    found = expense_reader.parse(TICKET)
    assert found["date"] == "2026-11-21" and found["vendor"] == "Quincaillerie Test"
    assert found["total_ttc"] == 19.0
    assert found["lines"][0]["label"].startswith("Vis inox 4x40")


def test_the_same_invoice_read_from_a_photo():
    """Le texte d'une photo perd l'alignement : une seule espace entre les mots."""
    photo = "\n".join(re.sub(r"\s+", " ", line).strip() for line in SHOP.splitlines())
    found = expense_reader.parse(photo)
    assert [(line["ht"], line["tva"]) for line in found["lines"]] == [(18.17, 3.63), (24.92, 4.98)]
    assert found["checked"]


def test_amounts_and_nothing_found():
    assert expense_reader.amount("1 234,56 €") == 1234.56 and expense_reader.amount("3.63") == 3.63
    assert expense_reader.amount("12") is None
    empty = expense_reader.parse("rien d'utile ici")
    assert empty["lines"] == [] and not empty["checked"] and empty["date"] == ""
