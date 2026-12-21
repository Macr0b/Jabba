"""Stock de l'atelier : la vérification de chaque champ saisi d'un article (nombres, dates, étiquettes, champs
libres, entretiens qui reviennent, fournisseurs et leurs liens). Une valeur invalide lève ValueError avec une
phrase à montrer telle quelle.

Sommaire :
  MAX_SUPPLIERS, MAX_TAGS
  number(value, field, allow_empty)  : un nombre positif (ou rien si permis)
  optional_date(value, field)        : une date AAAA-MM-JJ, ou None
  tags(value)                        : les étiquettes, sans doublon
  custom_fields(value)               : les champs libres [{label, value}]
  maintenance(value, previous)       : les entretiens qui reviennent (gardent leur id et leur dernière date)
  url(value)                         : un lien http(s), ou ""
  suppliers(value)                   : les fournisseurs [{name, url, price, ref, target}]
"""

import datetime

from services import workshop

MAX_SUPPLIERS = 10
MAX_TAGS = 20


def number(value, field, allow_empty=False):
    """Une quantité ou un seuil : nombre positif, à virgule possible (2,5 m) ; vide → None si permis."""
    text = str(value if value is not None else "").strip().replace(",", ".")
    if not text:
        if allow_empty:
            return None
        raise ValueError(f"« {field} » : un nombre est attendu.")
    try:
        number = float(text)
    except ValueError:
        raise ValueError(f"« {field} » : un nombre est attendu.")
    if not 0 <= number <= 1_000_000:
        raise ValueError(f"« {field} » : entre 0 et 1 000 000.")
    return int(number) if number == int(number) else round(number, 3)


def optional_date(value, field):
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"« {field} » : date attendue (AAAA-MM-JJ).")


def tags(value):
    """Étiquettes transversales (« À réparer », « Valeur élevée ») : 20 au plus, sans doublon."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        raise ValueError("Étiquettes : une liste est attendue.")
    tags = []
    for tag in value:
        text = " ".join(str(tag).split())[:40]
        if text and text.lower() not in (t.lower() for t in tags):
            tags.append(text)
    if len(tags) > MAX_TAGS:
        raise ValueError(f"{MAX_TAGS} étiquettes au plus.")
    return tags


def custom_fields(value):
    """Champs libres : un nom et une valeur (un lien https:// s'affiche cliquable) ; 20 au plus."""
    if not isinstance(value, list):
        raise ValueError("Champs libres : une liste est attendue.")
    result = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError("Champ libre illisible.")
        label = workshop._text(entry.get("label"), "name")
        text = workshop._text(entry.get("value"), "folder")
        if label or text:
            result.append({"label": label, "value": text})
    if len(result) > MAX_TAGS:
        raise ValueError(f"{MAX_TAGS} champs libres au plus.")
    return result


def maintenance(value, previous):
    """Entretiens qui reviennent (batterie, lame, graissage) : quoi, tous les combien de jours, prochain.

    Un entretien déjà là garde son id et son état d'alerte tant que sa date ne change pas.
    """
    if not isinstance(value, list) or len(value) > MAX_TAGS:
        raise ValueError(f"Entretiens : {MAX_TAGS} au plus.")
    known = {entry["id"]: entry for entry in previous}
    result = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError("Entretien illisible.")
        title = workshop._text(entry.get("title"), "title")
        if not title:
            continue
        try:
            every = int(entry.get("every_days") or 0)
        except (TypeError, ValueError):
            every = 0
        if not 1 <= every <= 3650:
            raise ValueError("Entretien : tous les 1 à 3650 jours.")
        next_date = optional_date(entry.get("next"), "Prochain entretien") or workshop._today()
        old = known.get(entry.get("id"), {})
        result.append(
            {
                "id": old.get("id") or workshop._new_id(),
                "title": title,
                "every_days": every,
                "next": next_date,
                "alerted": old.get("alerted", False) and old.get("next") == next_date,
            }
        )
    return result


def url(value):
    """Un lien de fournisseur : http ou https seulement (jamais javascript: ni autre)."""
    text = str(value or "").strip()
    if text and not text.lower().startswith(("https://", "http://")):
        raise ValueError("Le lien doit commencer par https://")
    if len(text) > 1000:
        raise ValueError("Lien trop long.")
    return text


def suppliers(value):
    if not isinstance(value, list):
        raise ValueError("Fournisseurs : une liste est attendue.")
    if len(value) > MAX_SUPPLIERS:
        raise ValueError(f"{MAX_SUPPLIERS} fournisseurs au plus.")
    result = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError("Fournisseur illisible.")
        supplier = {
            "name": workshop._text(entry.get("name"), "name"),
            "url": url(entry.get("url")),
            "price": workshop._text(entry.get("price"), "location"),
            "ref": workshop._text(entry.get("ref"), "location"),
            # Prix voulu : la veille des prix alerte quand il est atteint (services/price_watch.py).
            "target": workshop._text(entry.get("target"), "location"),
        }
        if supplier["name"] or supplier["url"]:
            result.append(supplier)
    return result


# L'état d'un outil (machine ou article) : comme les « status labels » de Snipe-IT.
