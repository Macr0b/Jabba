"""Catégories du stock de l'atelier, sur trois niveaux : grande catégorie › catégorie › sous-catégorie.

Les grandes catégories (Laser, CNC, Outils manuels, Cuisine…) se nomment, prennent une couleur et se
rangent dans l'ordre voulu ; les autres niveaux se nomment et se rangent aussi. Fonctions pures sur
l'état du stock : services/workshop_stock.py s'occupe du fichier et du verrou.

Sommaire :
  COLORS, STARTER                      : couleurs proposées ; grandes catégories de départ
  tree(categories)                     : rangées en arbre, avec depth, path (« Laser › Lentilles »), top, color
  add(state, fields)                   : nouvelle catégorie (dans une autre, deux niveaux au-dessus au plus)
  update(state, id, fields)            : nom ; couleur pour une grande catégorie
  move(state, id, direction)           : monter (up) ou descendre (down) parmi ses sœurs
  delete(state, id)                    : elle et tout ce qu'elle contient ; les articles restent, sans catégorie
  add_starter(state)                   : les grandes catégories de départ, si le stock n'en a aucune
  interne : _depth, _siblings, _color
"""

from services import workshop

COLORS = ("green", "blue", "orange", "purple", "red", "yellow", "grey")
STARTER = (("Laser", "orange"), ("CNC", "blue"), ("Outils manuels", "green"), ("Cuisine", "purple"))
MAX_DEPTH = 3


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


def add(state, fields):
    categories = state["categories"]
    by_id = {c["id"]: c for c in categories}
    name = workshop._text(fields.get("name"), "name", required=True)
    parent = fields.get("parent") or None
    if parent:
        workshop._find(categories, parent, "catégorie")
        if _depth(by_id[parent], by_id) >= MAX_DEPTH:
            raise ValueError("Trois niveaux au plus : grande catégorie › catégorie › sous-catégorie.")
    if any(c["name"].lower() == name.lower() for c in _siblings(categories, parent)):
        raise ValueError("Cette catégorie existe déjà.")
    category = {
        "id": workshop._new_id(),
        "name": name,
        "parent": parent,
        "order": max((c.get("order", 0) for c in _siblings(categories, parent)), default=-1) + 1,
    }
    if not parent:
        category["color"] = _color(fields.get("color") or COLORS[len(_siblings(categories, None)) % len(COLORS)])
    categories.append(category)
    return category


def update(state, category_id, fields):
    category = workshop._find(state["categories"], category_id, "catégorie")
    if "name" in fields:
        name = workshop._text(fields.get("name"), "name", required=True)
        if any(
            c["id"] != category_id and c["name"].lower() == name.lower()
            for c in _siblings(state["categories"], category.get("parent"))
        ):
            raise ValueError("Cette catégorie existe déjà.")
        category["name"] = name
    if "color" in fields:
        if category.get("parent"):
            raise ValueError("Seules les grandes catégories ont une couleur.")
        category["color"] = _color(fields.get("color"))
    return category


def move(state, category_id, direction):
    if direction not in ("up", "down"):
        raise ValueError("Sens inconnu.")
    category = workshop._find(state["categories"], category_id, "catégorie")
    siblings = _siblings(state["categories"], category.get("parent"))
    index = siblings.index(category)
    other = index + (-1 if direction == "up" else 1)
    if 0 <= other < len(siblings):
        siblings[index], siblings[other] = siblings[other], siblings[index]
    for order, sibling in enumerate(siblings):
        sibling["order"] = order
    return category


def delete(state, category_id):
    workshop._find(state["categories"], category_id, "catégorie")
    gone = {category_id}
    while True:
        more = {c["id"] for c in state["categories"] if c.get("parent") in gone} - gone
        if not more:
            break
        gone |= more
    state["categories"] = [c for c in state["categories"] if c["id"] not in gone]
    for entry in state["items"]:
        if entry.get("category") in gone:
            entry["category"] = None


def add_starter(state):
    if any(not c.get("parent") for c in state["categories"]):
        raise ValueError("Tu as déjà des grandes catégories.")
    return [add(state, {"name": name, "color": color}) for name, color in STARTER]
