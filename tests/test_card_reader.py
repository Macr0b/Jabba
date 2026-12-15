"""Lire une carte grise ou une carte d'identité (services/card_reader.py) : textes inventés, tels que lus."""

from services import card_reader

REGISTRATION = """CERTIFICAT D'IMMATRICULATION
A AB-123-CD  B 14/03/2019
C.1 MARTIN JEANNE
C.3 12 RUE DES TESTS 67000 STRASBOURG
D.1 RENAULT  D.2 BJA
D.3 CLIO  E VF1RJA00000000000
F.1 1588  F.2 1588
J.1 VP  J.3 CI
P.1 999  P.2 74  P.3 ES  P.6 5
"""

ELECTRIC = """A. EF-456-GH
D.1 : TESLA
D.3 : MODEL 3
P.3 : EL
P.6 : 3
"""

OLD = """A 1234 AB 67
D.1 PEUGEOT
D.3 MODELE
P.3 GO
P.6 6
"""


def test_a_registration_card_gives_the_car_and_its_horsepower():
    assert card_reader.vehicle(REGISTRATION) == {
        "plate": "AB-123-CD",
        "brand": "RENAULT",
        "model": "CLIO",
        "power": 5,
        "electric": False,
    }
    electric = card_reader.vehicle(ELECTRIC)
    assert electric["plate"] == "EF-456-GH" and electric["power"] == 3 and electric["electric"] is True
    assert electric["brand"] == "TESLA" and electric["model"] == "MODEL 3"
    old = card_reader.vehicle(OLD)
    assert old["plate"] == "1234 AB 67" and old["power"] == 6 and old["electric"] is False
    assert old["model"] == "MODELE"  # un « E » à la fin d'un mot n'est pas la case E
    assert card_reader.vehicle("rien d'utile ici") == {
        "plate": "",
        "brand": "",
        "model": "",
        "power": None,
        "electric": None,
    }


def test_an_identity_card_gives_the_name_from_its_machine_lines():
    card_2021 = "IDFRAX4RTBPFW46<<<<<<<<<<<<<<<\n9007138F3002119FRA<<<<<<<<<<<6\nMARTIN<<JEANNE<MARIE<<<<<<<<<<"
    assert card_reader.identity(card_2021) == {
        "last_name": "MARTIN",
        "first_names": "Jeanne Marie",
        "name": "MARTIN Jeanne",
    }
    old_card = "IDFRADUPONT<<<<<<<<<<<<<<<<<<<<670123\n0912670012345PAUL<<LUC<<<<<7001015M4"
    assert card_reader.identity(old_card)["name"] == "DUPONT Paul"
    passport = "P<FRALEROUX<<ALICE<ANNE<<<<<<<<<<<<<<<<<<<<<\n12AB345678FRA8501012F3001012<<<<<<<<<<<<<<02"
    assert card_reader.identity(passport)["first_names"] == "Alice Anne"
    # la lecture prend parfois « < » pour « « » : on s'en sort
    assert card_reader.identity("MARTIN««JEANNE<<<<<<<<<<<<<<<<<<<")["name"] == "MARTIN Jeanne"


def test_without_machine_lines_the_printed_labels_are_used():
    front = "RÉPUBLIQUE FRANÇAISE\nCARTE NATIONALE D'IDENTITÉ\nNom : BERNARD\nPrénom(s) : Léa, Rose\nSexe : F"
    assert card_reader.identity(front) == {"last_name": "BERNARD", "first_names": "Léa Rose", "name": "BERNARD Léa"}
    below = "NOM / Surname\nGARCIA\nPrénoms / Given names\nTOM\n"
    assert card_reader.identity(below)["name"] == "GARCIA Tom"
    assert card_reader.identity("rien")["name"] == ""
