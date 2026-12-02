"""Courses (outil de l'appli, à activer dans l'Établi) : une liste partagée par toute la maison, liée au stock.

Inspirée d'AnyList (taper vite avec des suggestions, plusieurs articles d'un coup, toucher pour barrer,
retrouver les articles habituels et récents) et de Grocy (ce qui passe sous son seuil dans le stock
arrive tout seul sur la liste ; ce qu'on achète retourne dans le stock).
La liste est rangée par magasin : pour un article du stock, son fournisseur le moins cher en stock
(d'après la veille des prix, services/price_watch.py), sinon le premier ; ou celui qu'on choisit.

Deux sortes de lignes :
  - celles qu'on ajoute (« Lait », « Colle à bois ») : barrées en magasin, puis « Vider le caddie » ;
  - celles du stock (Mémoire d'atelier, sous le seuil) : « Acheté » ajoute la quantité au stock et la
    ligne disparaît ; « Pas cette fois » la cache jusqu'au prochain changement de quantité.

Fichier : courses.json → active, items, history (ce qu'on a déjà acheté : nom, magasin, combien de fois),
favorites (les habituels), skipped (article du stock → sa quantité quand on a dit « pas cette fois »).

Sommaire :
  is_enabled() / set_enabled(on)        : l'outil est-il activé dans l'Établi
  overview()                            : les lignes (ajoutées et du stock), les magasins, récents et habituels
  add(fields, who)                      : une ou plusieurs lignes (« lait, œufs, pain » en une fois)
  update(id, fields)                    : barrer / débarrer, quantité, magasin, note, nom
  delete(id)                            : retirer une ligne
  clear_checked()                       : vider le caddie (les lignes barrées partent, l'historique les garde)
  set_favorite(name, on)                : un article habituel
  stock_bought(item_id, quantity)       : acheté : la quantité va dans le stock
  stock_skip(item_id)                   : pas cette fois (revient quand la quantité change)
  interne : _read, _write, _names, _remember, _best_supplier, _stock_lines, _suggested
"""

import os
import re
import threading
import time

from services import json_files, price_watch, workshop, workshop_stock

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "courses.json")
NO_STORE = ""
MAX_ITEMS = 500
RECENT = 16
_lock = threading.Lock()


def _read():
    state = json_files.load(STATE_FILE, {}) or {}
    for key, empty in (("items", []), ("history", {}), ("favorites", []), ("skipped", {})):
        state.setdefault(key, empty)
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


def is_enabled():
    return bool(_read().get("active"))


def set_enabled(enabled):
    with _lock:
        state = _read()
        state["active"] = bool(enabled)
        _write(state)


def _names(text):
    """« lait, œufs ; pain » ou une ligne par article : plusieurs articles d'un coup."""
    return [name.strip() for name in re.split(r"[,;\n]", str(text or "")) if name.strip()]


def _remember(state, name, store):
    entry = state["history"].setdefault(name.lower(), {"name": name, "store": store, "count": 0})
    entry.update(name=name, store=store or entry.get("store", NO_STORE), last=time.time())
    entry["count"] += 1


def _suggested(item):
    """Combien racheter : de quoi revenir au double du seuil (au moins 1)."""
    want = max(1, 2 * (item["threshold"] or 0) - item["quantity"])
    return int(want) if want == int(want) else round(want, 3)


def _best_supplier(suppliers, prices):
    """Le fournisseur où acheter : le moins cher parmi ceux en stock d'après la veille des prix, sinon le premier."""
    seen = [(supplier, prices.get(supplier.get("url"), {})) for supplier in suppliers]
    priced = [pair for pair in seen if pair[1].get("price") and pair[1].get("in_stock") is not False]
    return min(priced, key=lambda pair: pair[1]["price"]) if priced else seen[0]


def _stock_lines(state):
    """Les articles du stock sous leur seuil (si la Mémoire d'atelier est là), sauf « pas cette fois »."""
    if not workshop.is_enabled():
        return []
    lines = []
    prices = price_watch.views()
    for item in workshop_stock.overview()["items"]:
        skipped = state["skipped"].get(item["id"])
        if not item["low"] or (skipped is not None and skipped == item["quantity"]):
            continue
        supplier, seen = _best_supplier(item.get("suppliers") or [{}], prices)
        lines.append(
            {
                "id": item["id"],
                "name": item["name"],
                "left": f"{item['quantity']:g} {item['unit']}",
                "suggested": _suggested(item),
                "unit": item["unit"],
                "store": supplier.get("name", NO_STORE),
                "url": supplier.get("url", ""),
                "price": supplier.get("price", ""),
                "seen_price": seen.get("price"),
                "currency": seen.get("currency", ""),
                "in_stock": seen.get("in_stock"),
                "reference": supplier.get("ref", ""),
            }
        )
    return lines


def overview():
    state = _read()
    stock = _stock_lines(state)
    on_list = {item["name"].lower() for item in state["items"] if not item["checked"]}
    history = sorted(state["history"].values(), key=lambda entry: -entry.get("last", 0))
    stores = {entry.get("store") for entry in history} | {item["store"] for item in state["items"] + stock}
    favorites = [name for name in state["favorites"] if name.lower() not in on_list]
    recent = [entry["name"] for entry in history if entry["name"].lower() not in on_list][:RECENT]
    return {
        "items": state["items"],
        "stock": stock,
        "stores": sorted((store for store in stores if store), key=str.lower),
        "favorites": favorites,
        "all_favorites": state["favorites"],
        "recent": recent,
        "stock_linked": workshop.is_enabled(),
    }


def add(fields, who=None):
    names = _names(fields.get("name"))
    if not names:
        raise ValueError("Écris ce qu'il faut acheter.")
    store = workshop._text(fields.get("store"), "name")
    quantity = workshop._text(fields.get("quantity"), "name")
    added = []
    with _lock:
        state = _read()
        for name in names:
            name = workshop._text(name, "name")
            same = next((i for i in state["items"] if i["name"].lower() == name.lower() and not i["checked"]), None)
            if same:  # déjà sur la liste : pas en double
                added.append(same)
                continue
            if len(state["items"]) >= MAX_ITEMS:
                raise ValueError(f"{MAX_ITEMS} lignes au plus.")
            known = state["history"].get(name.lower(), {})
            line = {
                "id": workshop._new_id(),
                "name": name,
                "quantity": quantity if len(names) == 1 else "",
                "store": store or known.get("store", NO_STORE),  # le magasin de la dernière fois
                "note": "",
                "checked": False,
                "by": who,
                "added": time.time(),
            }
            state["items"].append(line)
            added.append(line)
        _write(state)
    return added


def update(line_id, fields):
    with _lock:
        state = _read()
        line = workshop._find(state["items"], line_id, "ligne")
        for field in ("name", "quantity", "store"):
            if field in fields:
                line[field] = workshop._text(fields[field], "name", required=field == "name")
        if "note" in fields:
            line["note"] = workshop._text(fields["note"], "parts")
        if "checked" in fields:
            line["checked"] = fields["checked"] is True
        _write(state)
    return line


def delete(line_id):
    with _lock:
        state = _read()
        workshop._find(state["items"], line_id, "ligne")
        state["items"] = [item for item in state["items"] if item["id"] != line_id]
        _write(state)


def clear_checked():
    with _lock:
        state = _read()
        done = [item for item in state["items"] if item["checked"]]
        for item in done:
            _remember(state, item["name"], item["store"])
        state["items"] = [item for item in state["items"] if not item["checked"]]
        _write(state)
    return len(done)


def set_favorite(name, on):
    name = workshop._text(name, "name", required=True)
    with _lock:
        state = _read()
        others = [favorite for favorite in state["favorites"] if favorite.lower() != name.lower()]
        state["favorites"] = sorted(others + [name] if on else others, key=str.lower)
        _write(state)
    return state["favorites"]


def stock_bought(item_id, quantity):
    """Acheté : la quantité part dans le stock ; la ligne disparaît (l'article n'est plus sous son seuil)."""
    try:
        amount = float(str(quantity).replace(",", "."))
    except (TypeError, ValueError):
        amount = 0
    if amount <= 0:
        raise ValueError("Combien en as-tu acheté ?")
    item = workshop_stock.adjust(item_id, amount)
    with _lock:
        state = _read()
        state["skipped"].pop(item_id, None)
        supplier = (item.get("suppliers") or [{}])[0]
        _remember(state, item["name"], supplier.get("name", NO_STORE))
        _write(state)
    return item


def stock_skip(item_id):
    item = workshop_stock.item(item_id)  # KeyError si l'article n'existe pas
    with _lock:
        state = _read()
        state["skipped"][item_id] = item["quantity"]
        _write(state)
