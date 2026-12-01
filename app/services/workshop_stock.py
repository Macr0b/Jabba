"""Stock de l'atelier (dans la mémoire d'atelier) : catégories, articles, fournisseurs, seuils d'alerte.

Un article : nom, catégorie, quantité et unité, emplacement, seuil d'alerte, note, machines qui
l'utilisent, et ses fournisseurs (nom, lien, prix, référence ; plusieurs possibles). Sous le seuil,
une alerte part une fois ; elle repart si le stock remonte puis redescend.
Les catégories ont un seul niveau de sous-catégories (Visserie › M4).

Sommaire :
  overview()                           : catégories (rangées), articles, et combien sont à racheter
  item(id)                             : un article, avec les noms de ses machines
  items_for_machine(machine_id)        : les consommables d'une machine
  add_category / rename_category / delete_category
  add_item / update_item / delete_item
  adjust(id, delta)                    : + ou − sur la quantité
  watch_stock()                        : une alerte par article passé sous son seuil
  interne : _read, _write, _number, _suppliers, _url, _category_ids, _low, _view, _machine_names, _fields
"""

import os
import threading

from services import json_files, notifications, workshop

STATE_FILE = os.path.join(workshop.DATA_DIR, "atelier-stock.json")
UNITS = ("pièces", "m", "cm", "mm", "kg", "g", "L", "mL", "m²", "boîtes", "rouleaux", "paquets", "plaques")
MAX_SUPPLIERS = 10
_lock = threading.Lock()


def _read():
    return json_files.load(STATE_FILE, {"categories": [], "items": []})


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


def _category_ids(state):
    return {category["id"] for category in state["categories"]}


def _low(item):
    return item.get("threshold") is not None and item["quantity"] <= item["threshold"]


def _view(item, machine_names):
    return {
        **item,
        "low": _low(item),
        "machine_names": [machine_names[m] for m in item.get("machines", []) if m in machine_names],
    }


def _machine_names():
    return {machine["id"]: machine["name"] for machine in workshop._read()["machines"]}


# ---------------------------------------------------------------- lecture
def overview():
    state = _read()
    names = _machine_names()
    by_id = {category["id"]: category for category in state["categories"]}

    def sort_key(category):
        parent = by_id.get(category.get("parent"))
        return ((parent or category)["name"].lower(), parent is not None, category["name"].lower())

    items = [_view(item, names) for item in sorted(state["items"], key=lambda item: item["name"].lower())]
    return {
        "categories": sorted(state["categories"], key=sort_key),
        "items": items,
        "low": sum(1 for item in items if item["low"]),
        "units": UNITS,
        "machines": [{"id": key, "name": value} for key, value in sorted(names.items(), key=lambda pair: pair[1])],
    }


def item(item_id):
    return _view(workshop._find(_read()["items"], item_id, "article"), _machine_names())


def items_for_machine(machine_id):
    names = _machine_names()
    return [_view(entry, names) for entry in _read()["items"] if machine_id in entry.get("machines", [])]


# ---------------------------------------------------------------- catégories
def add_category(fields):
    name = workshop._text(fields.get("name"), "name", required=True)
    parent = fields.get("parent") or None
    with _lock:
        state = _read()
        if parent:
            found = workshop._find(state["categories"], parent, "catégorie")
            if found.get("parent"):
                raise ValueError("Une sous-catégorie ne peut pas en contenir une autre.")
        if any(c["name"].lower() == name.lower() and c.get("parent") == parent for c in state["categories"]):
            raise ValueError("Cette catégorie existe déjà.")
        category = {"id": workshop._new_id(), "name": name, "parent": parent}
        state["categories"].append(category)
        _write(state)
    return category


def rename_category(category_id, fields):
    name = workshop._text(fields.get("name"), "name", required=True)
    with _lock:
        state = _read()
        category = workshop._find(state["categories"], category_id, "catégorie")
        category["name"] = name
        _write(state)
    return category


def delete_category(category_id):
    """Ses sous-catégories partent avec elle ; leurs articles restent, sans catégorie."""
    with _lock:
        state = _read()
        workshop._find(state["categories"], category_id, "catégorie")
        gone = {category_id} | {c["id"] for c in state["categories"] if c.get("parent") == category_id}
        state["categories"] = [c for c in state["categories"] if c["id"] not in gone]
        for entry in state["items"]:
            if entry.get("category") in gone:
                entry["category"] = None
        _write(state)


# ---------------------------------------------------------------- articles
def _fields(fields, state, current=None):
    """Les champs envoyés, vérifiés ; `current` : l'article modifié (seuls les champs envoyés changent)."""
    result = {}
    if current is None or "name" in fields:
        result["name"] = workshop._text(fields.get("name"), "name", required=True)
    if current is None or "category" in fields:
        category = fields.get("category") or None
        if category and category not in _category_ids(state):
            raise KeyError("catégorie")
        result["category"] = category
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
        entry = {"id": workshop._new_id(), **_fields(fields, state), "alerted": False, "by": who}
        if any(other["name"].lower() == entry["name"].lower() for other in state["items"]):
            raise ValueError("Un article porte déjà ce nom.")
        state["items"].append(entry)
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
