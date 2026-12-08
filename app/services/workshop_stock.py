"""Stock de l'atelier (dans la mémoire d'atelier) : catégories, emplacements, articles, alertes.

Un article : nom, numéro d'inventaire (000-001, donné tout seul), catégorie, emplacement (et une
précision : « tiroir du haut »), quantité et unité, seuil d'alerte, note, machines qui l'utilisent,
fournisseurs (nom, lien, prix, référence ; plusieurs possibles), étiquettes, champs libres,
entretiens qui reviennent, marque, modèle, numéro de série,
achat (date, prix, magasin), fin de garantie, et le dossier de ses pièces jointes (photos, notices,
factures) dans Fichiers.
Alertes : sous le seuil (une fois ; elle repart si le stock remonte puis redescend), et un mois
avant la fin de la garantie.
Catégories et emplacements, sur trois niveaux chacun : services/workshop_categories.py.
Un article coché « C'est un outil » a aussi un état (CONDITIONS) : il apparaît dans Mes outils
(services/workshop_tools.py).

Sommaire :
  overview()                           : catégories et emplacements (en arbre), articles, combien à racheter
  item(id)                             : un article, avec ses machines et son emplacement en clair
  items_for_machine(machine_id)        : les consommables d'une machine
  place(id)                            : un emplacement, ce qu'il contient (sous-emplacements compris)
  add_category / update_category / move_category / delete_category / add_starter_categories
  add_place / update_place / move_place / delete_place
  set_attachments_root(path)           : le dossier de Fichiers où ranger les pièces jointes
  rebase_attachments(new)              : il a déménagé (tool_folders) : les dossiers des articles suivent
  add_item / update_item / delete_item
  adjust(id, delta)                    : + ou − sur la quantité
  watch_stock()                        : une alerte par article passé sous son seuil
  watch_warranty(today)                : une alerte un mois avant la fin d'une garantie
  maintenance_done(id, task_id)        : entretien d'un outil fait, le prochain se recale
  watch_maintenance(today)             : une alerte par entretien d'outil arrivé à échéance
  interne : _read, _write, _assign_assets, _asset, _number, _optional_date, _suppliers, _url, _ids,
            _tags, _custom_fields, _maintenance, _list_fields, _tool_fields, _life_fields,
            _low, _warranty_soon, _view, _places, _machine_names, _fields, _locked
"""

import datetime
import os
import threading

from services import json_files, notifications, workshop, workshop_categories

STATE_FILE = os.path.join(workshop.DATA_DIR, "atelier-stock.json")
UNITS = ("pièces", "m", "cm", "mm", "kg", "g", "L", "mL", "m²", "boîtes", "rouleaux", "paquets", "plaques")
MAX_SUPPLIERS = 10
MAX_TAGS = 20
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


def _tags(value):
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


def _custom_fields(value):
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


def _maintenance(value, previous):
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
        next_date = _optional_date(entry.get("next"), "Prochain entretien") or workshop._today()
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
            # Prix voulu : la veille des prix alerte quand il est atteint (services/price_watch.py).
            "target": workshop._text(entry.get("target"), "location"),
        }
        if supplier["name"] or supplier["url"]:
            result.append(supplier)
    return result


# L'état d'un outil (machine ou article) : comme les « status labels » de Snipe-IT.
CONDITIONS = {"ok": "Prêt à servir", "repair": "À réparer", "maintenance": "En entretien", "out": "Hors service"}


def _ids(state, kind):
    return {entry["id"] for entry in state[kind]}


def _low(item):
    gone = item.get("gone_date")  # sorti du stock (vendu, donné…) : plus rien à racheter
    return not gone and item.get("threshold") is not None and item["quantity"] <= item["threshold"]


def _warranty_soon(item, today):
    """La garantie finit dans moins d'un mois (ou est finie depuis peu) : à surveiller."""
    until = item.get("warranty_until")
    if not until or item.get("warranty_lifetime") or item.get("gone_date"):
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
        "tags": sorted({tag for entry in state["items"] for tag in entry.get("tags", [])}, key=str.lower),
        "colors": workshop_categories.COLORS,
        "items": items,
        "low": sum(1 for item in items if item["low"]),
        "units": UNITS,
        "conditions": CONDITIONS,
        "gone_reasons": GONE_REASONS,
        "starter_missing": [name for name, _ in workshop_categories.missing_starter(state)],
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


def rebase_attachments(new):
    """Après un déménagement du dossier (tool_folders) : le dossier et celui de chaque article suivent."""
    new = "/" + "/".join(part for part in str(new).split("/") if part)

    def change(state):
        old = "/" + "/".join(part for part in str(state.get("attachments_root", "")).split("/") if part)
        for entry in state["items"]:
            folder = "/" + "/".join(part for part in str(entry.get("folder") or "").split("/") if part)
            if old != "/" and folder.startswith(old + "/"):
                entry["folder"] = new + folder[len(old) :]
        state["attachments_root"] = new

    _locked(change)


def add_starter_categories():
    """Les pôles d'un fablab (Laser, CNC, Impression 3D, Couture…) et ses ateliers (Bois, Métal…) qui
    manquent : à renommer, recolorer ou retirer ensuite."""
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
    return result | _list_fields(fields, current) | _tool_fields(fields, current) | _life_fields(fields, current)


def _list_fields(fields, current):
    """Les champs en liste : machines, fournisseurs, étiquettes, champs libres, entretiens."""
    result = {}
    if current is None or "machines" in fields:
        machines = fields.get("machines") or []
        known = _machine_names()
        if not isinstance(machines, list) or any(m not in known for m in machines):
            raise KeyError("machine")
        result["machines"] = list(dict.fromkeys(machines))
    if current is None or "suppliers" in fields:
        result["suppliers"] = _suppliers(fields.get("suppliers") or [])
    if current is None or "tags" in fields:
        result["tags"] = _tags(fields.get("tags") or [])
    if current is None or "custom_fields" in fields:
        result["custom_fields"] = _custom_fields(fields.get("custom_fields") or [])
    if current is None or "maintenance" in fields:
        result["maintenance"] = _maintenance(fields.get("maintenance") or [], (current or {}).get("maintenance", []))
    return result


GONE_REASONS = {"sold": "Vendu", "given": "Donné", "thrown": "Jeté", "lost": "Perdu"}


def _life_fields(fields, current):
    """Assurance, garantie à vie et ses détails, et la sortie du stock (vendu, donné, jeté, perdu : à qui,
    combien, quand), comme Homebox. Un article sorti reste dans l'historique mais quitte le stock."""
    result = {}
    for flag in ("insured", "warranty_lifetime"):
        if current is None or flag in fields:
            result[flag] = fields.get(flag) is True
    for field, limit in (("warranty_note", "text"), ("gone_to", "name"), ("gone_price", "location")):
        if current is None or field in fields:
            result[field] = workshop._text(fields.get(field), limit)
    if current is None or "gone_date" in fields:
        result["gone_date"] = _optional_date(fields.get("gone_date"), "Sorti le")
    if current is None or "gone_reason" in fields:
        reason = fields.get("gone_reason") or ""
        if reason and reason not in GONE_REASONS:
            raise ValueError("Raison de sortie inconnue.")
        result["gone_reason"] = reason
    return result


def _tool_fields(fields, current):
    """« C'est un outil » (il se prête, il s'abîme) et son état : Mes outils (services/workshop_tools.py)."""
    result = {}
    if current is None or "tool" in fields:
        result["tool"] = fields.get("tool") is True
    if current is None or "condition" in fields:
        condition = fields.get("condition") or "ok"
        if condition not in CONDITIONS:
            raise ValueError("État inconnu.")
        result["condition"] = condition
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


def maintenance_done(item_id, maintenance_id, today=None):
    """Entretien fait : le prochain est dans « tous les combien de jours », à partir d'aujourd'hui."""
    today = today or workshop._today()
    with _lock:
        state = _read()
        entry = workshop._find(state["items"], item_id, "article")
        task = workshop._find(entry.get("maintenance", []), maintenance_id, "entretien")
        task["next"] = (datetime.date.fromisoformat(today) + datetime.timedelta(days=task["every_days"])).isoformat()
        task["alerted"] = False
        _write(state)
    return entry


def watch_maintenance(today=None):
    """Une alerte par entretien d'outil arrivé à échéance."""
    if not workshop.is_enabled():
        return []
    today = today or workshop._today()
    sent = []
    with _lock:
        state = _read()
        for entry in state["items"]:
            for task in [] if entry.get("gone_date") else entry.get("maintenance", []):  # sorti : plus d'entretien
                if task["next"] <= today and not task.get("alerted"):
                    task["alerted"] = True
                    sent.append((entry, task))
        if sent:
            _write(state)
    for entry, task in sent:
        notifications.send(
            "workshop",
            f"Entretien : {entry['name']}",
            f"{task['title']} (prévu le {task['next']}).",
            f"/#/atelier?article={entry['id']}",
            family="workshop",
        )
    return [task for _, task in sent]
