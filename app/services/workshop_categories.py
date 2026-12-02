"""Arbres du stock de l'atelier, sur trois niveaux : les catégories (Laser › Lentilles › 2 pouces) et
les emplacements (Atelier › Étagère du fond › Bac 3).

Chaque branche se nomme et se range dans l'ordre voulu ; les grandes catégories prennent aussi une
couleur. Fonctions pures sur l'état du stock (`kind` : "categories" ou "locations") :
services/workshop_stock.py s'occupe du fichier et du verrou.

Sommaire :
  COLORS, STARTER, KINDS               : couleurs ; grandes catégories de départ ; les deux arbres
  tree(entries)                        : rangées en arbre, avec depth, path (« Laser › Lentilles »), top, color
  descendants(entries, id)             : elle et tout ce qu'elle contient (ids)
  add(state, fields, kind)             : nouvelle branche (dans une autre, deux niveaux au-dessus au plus)
  update(state, id, fields, kind)      : nom ; couleur pour une grande catégorie
  move(state, id, direction, kind)     : monter (up) ou descendre (down) parmi ses sœurs
  delete(state, id, kind)              : elle et tout ce qu'elle contient ; les articles restent, détachés
  missing_starter(state)               : les grandes catégories de départ pas encore là
  add_starter(state)                   : ajoute celles qui manquent (pôles d'un fablab, ateliers, cuisine)
  interne : _depth, _siblings, _color
"""

from services import workshop

COLORS = ("green", "blue", "orange", "purple", "red", "yellow", "grey")
# Les pôles d'un fablab (machines) puis ses ateliers (matières), plus la cuisine : à renommer ou retirer.
STARTER = (
    ("Laser", "orange"),
    ("CNC", "blue"),
    ("Impression 3D", "purple"),
    ("Couture", "red"),
    ("Électronique", "yellow"),
    ("Bois", "green"),
    ("Métal", "grey"),
    ("Outils manuels", "green"),
    ("Cuisine", "purple"),
)
MAX_DEPTH = 3
# Pour chaque arbre : le champ de l'article qui y pointe, le nom dans les messages, la couleur ou non.
KINDS = {
    "categories": {"field": "category", "label": "catégorie", "colors": True},
    "locations": {"field": "place", "label": "emplacement", "colors": False},
}


def _depth(category, by_id):
    """1 pour une grande catégorie, 2 pour une catégorie, 3 pour une sous-catégorie."""
    depth = 1
    while category.get("parent") and category["parent"] in by_id and depth <= MAX_DEPTH:
        category = by_id[category["parent"]]
        depth += 1
    return depth


def _siblings(categories, parent):
    return sorted(
        (c for c in categories if c.get("parent") == parent),
        key=lambda c: (c.get("order", 0), c["name"].lower()),
    )


def _color(value):
    if value not in COLORS:
        raise ValueError("Couleur inconnue.")
    return value


def tree(categories):
    """Chaque catégorie suivie de ce qu'elle contient, dans l'ordre choisi."""
    result = []

    def walk(parent, path, top, depth):
        for category in _siblings(categories, parent):
            root = top or category
            label = path + [category["name"]]
            result.append(
                {
                    **category,
                    "depth": depth,
                    "path": " › ".join(label),
                    "top": root["id"],
                    "color": root.get("color") or "grey",
                }
            )
            if depth < MAX_DEPTH:
                walk(category["id"], label, root, depth + 1)

    walk(None, [], None, 1)
    return result


def descendants(entries, entry_id):
    found = {entry_id}
    while True:
        more = {e["id"] for e in entries if e.get("parent") in found} - found
        if not more:
            return found
        found |= more


def add(state, fields, kind="categories"):
    what = KINDS[kind]
    categories = state.setdefault(kind, [])
    by_id = {c["id"]: c for c in categories}
    name = workshop._text(fields.get("name"), "name", required=True)
    parent = fields.get("parent") or None
    if parent:
        workshop._find(categories, parent, what["label"])
        if _depth(by_id[parent], by_id) >= MAX_DEPTH:
            raise ValueError("Trois niveaux au plus.")
    if any(c["name"].lower() == name.lower() for c in _siblings(categories, parent)):
        raise ValueError("Ce nom existe déjà à cet endroit.")
    category = {
        "id": workshop._new_id(),
        "name": name,
        "parent": parent,
        "order": max((c.get("order", 0) for c in _siblings(categories, parent)), default=-1) + 1,
    }
    if not parent and what["colors"]:
        category["color"] = _color(fields.get("color") or COLORS[len(_siblings(categories, None)) % len(COLORS)])
    categories.append(category)
    return category


def update(state, category_id, fields, kind="categories"):
    what = KINDS[kind]
    entries = state.setdefault(kind, [])
    category = workshop._find(entries, category_id, what["label"])
    if "name" in fields:
        name = workshop._text(fields.get("name"), "name", required=True)
        if any(
            c["id"] != category_id and c["name"].lower() == name.lower()
            for c in _siblings(entries, category.get("parent"))
        ):
            raise ValueError("Ce nom existe déjà à cet endroit.")
        category["name"] = name
    if "color" in fields:
        if category.get("parent") or not what["colors"]:
            raise ValueError("Seules les grandes catégories ont une couleur.")
        category["color"] = _color(fields.get("color"))
    return category


def move(state, category_id, direction, kind="categories"):
    if direction not in ("up", "down"):
        raise ValueError("Sens inconnu.")
    entries = state.setdefault(kind, [])
    category = workshop._find(entries, category_id, KINDS[kind]["label"])
    siblings = _siblings(entries, category.get("parent"))
    index = siblings.index(category)
    other = index + (-1 if direction == "up" else 1)
    if 0 <= other < len(siblings):
        siblings[index], siblings[other] = siblings[other], siblings[index]
    for order, sibling in enumerate(siblings):
        sibling["order"] = order
    return category


def delete(state, category_id, kind="categories"):
    what = KINDS[kind]
    entries = state.setdefault(kind, [])
    workshop._find(entries, category_id, what["label"])
    gone = descendants(entries, category_id)
    state[kind] = [c for c in entries if c["id"] not in gone]
    for entry in state["items"]:
        if entry.get(what["field"]) in gone:
            entry[what["field"]] = None


def missing_starter(state):
    """Les grandes catégories de départ que le stock n'a pas encore (même nom, majuscules à part)."""
    have = {c["name"].lower() for c in state.get("categories", []) if not c.get("parent")}
    return [(name, color) for name, color in STARTER if name.lower() not in have]


def add_starter(state):
    missing = missing_starter(state)
    if not missing:
        raise ValueError("Tu as déjà tous les pôles de départ.")
    state.setdefault("categories", [])
    return [add(state, {"name": name, "color": color}) for name, color in missing]
