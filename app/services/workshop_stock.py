"""Stock de l'atelier (dans la mémoire d'atelier) : catégories, emplacements, articles, alertes.

Un article : nom, numéro d'inventaire (000-001, donné tout seul), catégorie, emplacement (et une
précision : « tiroir du haut »), quantité et unité, seuil d'alerte, note, machines qui l'utilisent,
fournisseurs (nom, lien, prix, référence ; plusieurs possibles), marque, modèle, numéro de série,
achat (date, prix, magasin), fin de garantie, et le dossier de ses pièces jointes (photos, notices,
factures) dans Fichiers.
Alertes : sous le seuil (une fois ; elle repart si le stock remonte puis redescend), et un mois
avant la fin de la garantie.
Catégories et emplacements, sur trois niveaux chacun : services/workshop_categories.py.

Sommaire :
  overview()                           : catégories et emplacements (en arbre), articles, combien à racheter
  item(id)                             : un article, avec ses machines et son emplacement en clair
  items_for_machine(machine_id)        : les consommables d'une machine
  place(id)                            : un emplacement, ce qu'il contient (sous-emplacements compris)
  add_category / update_category / move_category / delete_category / add_starter_categories
  add_place / update_place / move_place / delete_place
  set_attachments_root(path)           : le dossier de Fichiers où ranger les pièces jointes
  add_item / update_item / delete_item
  adjust(id, delta)                    : + ou − sur la quantité
  watch_stock()                        : une alerte par article passé sous son seuil
  watch_warranty(today)                : une alerte un mois avant la fin d'une garantie
  interne : _read, _write, _assign_assets, _asset, _number, _optional_date, _suppliers, _url, _ids,
            _low, _warranty_soon, _view, _places, _machine_names, _fields, _locked
"""

import datetime
import os
import threading

from services import json_files, notifications, workshop, workshop_categories

STATE_FILE = os.path.join(workshop.DATA_DIR, "atelier-stock.json")
UNITS = ("pièces", "m", "cm", "mm", "kg", "g", "L", "mL", "m²", "boîtes", "rouleaux", "paquets", "plaques")
MAX_SUPPLIERS = 10
WARRANTY_NOTICE_DAYS = 30
_lock = threading.RLock()  # _read peut écrire (numéros manquants) pendant une modification


def _asset(number):
    return f"{number // 1000:03d}-{number % 1000:03d}"


def _assign_assets(state):
    """Un numéro d'inventaire à chaque article qui n'en a pas (articles d'avant la 0.20), dans l'ordre."""
    changed = False
    for entry in state["items"]:
        if not entry.get("asset"):
            entry["asset"] = _asset(state["next_asset"])
            state["next_asset"] += 1
            changed = True
    return changed


def _read():
    """L'état du stock ; donne en passant un numéro aux articles qui n'en ont pas, et l'enregistre."""
    with _lock:
        state = json_files.load(STATE_FILE, {})
        for key in ("categories", "locations", "items"):
            state.setdefault(key, [])
        state.setdefault("next_asset", 1)
        if _assign_assets(state):
            _write(state)
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


def _number(value, field, allow_empty=False):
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


def _optional_date(value, field):
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError(f"« {field} » : date attendue (AAAA-MM-JJ).")


def _url(value):
    """Un lien de fournisseur : http ou https seulement (jamais javascript: ni autre)."""
    text = str(value or "").strip()
    if text and not text.lower().startswith(("https://", "http://")):
        raise ValueError("Le lien doit commencer par https://")
    if len(text) > 1000:
        raise ValueError("Lien trop long.")
    return text


def _suppliers(value):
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
            "url": _url(entry.get("url")),
            "price": workshop._text(entry.get("price"), "location"),
            "ref": workshop._text(entry.get("ref"), "location"),
        }
        if supplier["name"] or supplier["url"]:
            result.append(supplier)
    return result


def _ids(state, kind):
    return {entry["id"] for entry in state[kind]}


def _low(item):
    return item.get("threshold") is not None and item["quantity"] <= item["threshold"]


def _warranty_soon(item, today):
    """La garantie finit dans moins d'un mois (ou est finie depuis peu) : à surveiller."""
    until = item.get("warranty_until")
    if not until:
        return False
    notice = (datetime.date.fromisoformat(until) - datetime.timedelta(days=WARRANTY_NOTICE_DAYS)).isoformat()
    return notice <= today <= until


def _view(item, machine_names, places=None, today=None):
    places = places or {}
    place = places.get(item.get("place"))
    return {
        **item,
        "low": _low(item),
        "warranty_soon": _warranty_soon(item, today or workshop._today()),
        "machine_names": [machine_names[m] for m in item.get("machines", []) if m in machine_names],
        "place_path": place["path"] if place else "",
    }


def _places(state):
    return {entry["id"]: entry for entry in workshop_categories.tree(state["locations"])}


def _machine_names():
    return {machine["id"]: machine["name"] for machine in workshop._read()["machines"]}


# ---------------------------------------------------------------- lecture
def overview():
    state = _read()
    names = _machine_names()
    places = _places(state)
    items = [_view(item, names, places) for item in sorted(state["items"], key=lambda item: item["name"].lower())]
    return {
        "categories": workshop_categories.tree(state["categories"]),
        "locations": list(places.values()),
        "attachments_root": state.get("attachments_root", ""),
        "colors": workshop_categories.COLORS,
        "items": items,
        "low": sum(1 for item in items if item["low"]),
        "units": UNITS,
        "machines": [{"id": key, "name": value} for key, value in sorted(names.items(), key=lambda pair: pair[1])],
    }


def item(item_id):
    state = _read()
    return _view(workshop._find(state["items"], item_id, "article"), _machine_names(), _places(state))


def items_for_machine(machine_id):
    state = _read()
    names, places = _machine_names(), _places(state)
    return [_view(entry, names, places) for entry in state["items"] if machine_id in entry.get("machines", [])]


def place(place_id):
    """Un emplacement : son chemin, ses sous-emplacements, et tout ce qu'il contient, sous-emplacements compris."""
    state = _read()
    places = _places(state)
    if place_id not in places:
        raise KeyError("emplacement")
    inside = workshop_categories.descendants(state["locations"], place_id)
    names = _machine_names()
    items = [_view(e, names, places) for e in state["items"] if e.get("place") in inside]
    return {
        "place": places[place_id],
        "children": [p for p in places.values() if p.get("parent") == place_id],
        "items": sorted(items, key=lambda entry: (entry["place_path"], entry["name"].lower())),
    }


# ---------------------------------------------------------------- catégories (workshop_categories.py)
def _locked(change):
    """Applique `change(state)` sous le verrou, puis enregistre."""
    with _lock:
        state = _read()
        result = change(state)
        _write(state)
    return result


def add_category(fields):
    return _locked(lambda state: workshop_categories.add(state, fields))


def update_category(category_id, fields):
    return _locked(lambda state: workshop_categories.update(state, category_id, fields))


def move_category(category_id, direction):
    return _locked(lambda state: workshop_categories.move(state, category_id, direction))


def delete_category(category_id):
    """Elle et tout ce qu'elle contient ; les articles restent, sans catégorie."""
    _locked(lambda state: workshop_categories.delete(state, category_id))


def add_place(fields):
    return _locked(lambda state: workshop_categories.add(state, fields, "locations"))


def update_place(place_id, fields):
    return _locked(lambda state: workshop_categories.update(state, place_id, fields, "locations"))


def move_place(place_id, direction):
    return _locked(lambda state: workshop_categories.move(state, place_id, direction, "locations"))


def delete_place(place_id):
    """Lui et ce qu'il contient ; les articles restent, sans emplacement."""
    _locked(lambda state: workshop_categories.delete(state, place_id, "locations"))


def set_attachments_root(path):
    folder = workshop._text(path, "folder", required=True)

    def change(state):
        state["attachments_root"] = folder
        return {"attachments_root": folder}

    return _locked(change)


def add_starter_categories():
    """Laser, CNC, Outils manuels, Cuisine : à renommer, recolorer ou retirer ensuite."""
    return _locked(workshop_categories.add_starter)


# ---------------------------------------------------------------- articles
def _fields(fields, state, current=None):
    """Les champs envoyés, vérifiés ; `current` : l'article modifié (seuls les champs envoyés changent)."""
    result = {}
    if current is None or "name" in fields:
        result["name"] = workshop._text(fields.get("name"), "name", required=True)
    if current is None or "category" in fields:
        category = fields.get("category") or None
        if category and category not in _ids(state, "categories"):
            raise KeyError("catégorie")
        result["category"] = category
    if current is None or "place" in fields:
        place_id = fields.get("place") or None
        if place_id and place_id not in _ids(state, "locations"):
            raise KeyError("emplacement")
        result["place"] = place_id
    for field, limit in (
        ("brand", "name"),
        ("model", "model"),
        ("serial", "model"),
        ("purchase_price", "location"),
        ("purchase_shop", "name"),
        ("folder", "folder"),
    ):
        if current is None or field in fields:
            result[field] = workshop._text(fields.get(field), limit)
    for field, label in (("purchase_date", "Date d'achat"), ("warranty_until", "Fin de garantie")):
        if current is None or field in fields:
            result[field] = _optional_date(fields.get(field), label)
    if current is None or "quantity" in fields:
        result["quantity"] = _number(fields.get("quantity") or 0, "Quantité")
    if current is None or "unit" in fields:
        result["unit"] = workshop._text(fields.get("unit") or "pièces", "location")
    if current is None or "threshold" in fields:
        result["threshold"] = _number(fields.get("threshold"), "Seuil", allow_empty=True)
    for field, limit_field in (("location", "location"), ("note", "text")):
        if current is None or field in fields:
            result[field] = workshop._text(fields.get(field), limit_field)
    if current is None or "machines" in fields:
        machines = fields.get("machines") or []
        known = _machine_names()
        if not isinstance(machines, list) or any(m not in known for m in machines):
            raise KeyError("machine")
        result["machines"] = list(dict.fromkeys(machines))
    if current is None or "suppliers" in fields:
        result["suppliers"] = _suppliers(fields.get("suppliers") or [])
    return result


def add_item(fields, who=None):
    with _lock:
        state = _read()
        entry = {"id": workshop._new_id(), "asset": _asset(state["next_asset"]), **_fields(fields, state)}
        entry.update({"alerted": False, "warranty_alerted": False, "by": who})
        if any(other["name"].lower() == entry["name"].lower() for other in state["items"]):
            raise ValueError("Un article porte déjà ce nom.")
        state["items"].append(entry)
        state["next_asset"] += 1
        _write(state)
    return entry


def update_item(item_id, fields):
    with _lock:
        state = _read()
        entry = workshop._find(state["items"], item_id, "article")
        changes = _fields(fields, state, entry)
        if "name" in changes and any(
            other["id"] != item_id and other["name"].lower() == changes["name"].lower() for other in state["items"]
        ):
            raise ValueError("Un article porte déjà ce nom.")
        if "warranty_until" in changes and changes["warranty_until"] != entry.get("warranty_until"):
            entry["warranty_alerted"] = False
        entry.update(changes)
        if not _low(entry):
            entry["alerted"] = False
        _write(state)
    return entry


def delete_item(item_id):
    with _lock:
        state = _read()
        workshop._find(state["items"], item_id, "article")
        state["items"] = [entry for entry in state["items"] if entry["id"] != item_id]
        _write(state)


def adjust(item_id, delta):
    """+1 / −1 (ou plus) ; jamais sous zéro."""
    step = _number(abs(float(delta or 0)), "Quantité") * (1 if float(delta or 0) >= 0 else -1)
    with _lock:
        state = _read()
        entry = workshop._find(state["items"], item_id, "article")
        quantity = max(0, entry["quantity"] + step)
        entry["quantity"] = int(quantity) if quantity == int(quantity) else round(quantity, 3)
        if not _low(entry):
            entry["alerted"] = False
        _write(state)
    return entry


# ---------------------------------------------------------------- alertes
def watch_stock():
    """Une alerte par article passé sous son seuil (pas tous les jours tant qu'il y reste)."""
    if not workshop.is_enabled():
        return []
    with _lock:
        state = _read()
        sent = [entry for entry in state["items"] if _low(entry) and not entry.get("alerted")]
        for entry in sent:
            entry["alerted"] = True
        if sent:
            _write(state)
    for entry in sent:
        notifications.send(
            "workshop",
            f"À racheter : {entry['name']}",
            f"Il en reste {entry['quantity']} {entry['unit']} (seuil : {entry['threshold']}).",
            f"/#/atelier?article={entry['id']}",
            family="workshop",
        )
    return sent


def watch_warranty(today=None):
    """Une alerte par garantie qui finit dans moins d'un mois."""
    if not workshop.is_enabled():
        return []
    today = today or workshop._today()
    with _lock:
        state = _read()
        sent = [e for e in state["items"] if _warranty_soon(e, today) and not e.get("warranty_alerted")]
        for entry in sent:
            entry["warranty_alerted"] = True
        if sent:
            _write(state)
    for entry in sent:
        notifications.send(
            "workshop",
            f"Fin de garantie : {entry['name']}",
            f"Sa garantie se termine le {entry['warranty_until']}.",
            f"/#/atelier?article={entry['id']}",
            family="workshop",
        )
    return sent
