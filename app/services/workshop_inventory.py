"""Inventaire de l'atelier, vu d'ensemble : chiffres, export et import en tableur, dupliquer un article.

Sommaire :
  stats(today)               : nombre d'articles et valeur d'achat, par grande catégorie et par emplacement ;
                               à racheter, garanties qui finissent, entretiens en retard
  export_csv()               : tout le stock en CSV (point-virgule, pour Excel et Numbers en français)
  import_csv(text, who)      : ajoute les lignes d'un CSV (mêmes colonnes, ou l'export de Homebox) ; catégories et emplacements
                               créés au besoin ; un nom déjà pris est passé
  duplicate(id, who)         : une copie de l'article (« … (copie) »), avec un nouveau numéro, sans dossier
  interne : COLUMNS, HOMEBOX, _from_homebox, _import_row, _price, _path_id, _groups
"""

import csv
import io
import re

from services import workshop, workshop_categories, workshop_stock

# Colonnes du CSV : (clé, en-tête). Les listes (étiquettes, machines) sont séparées par des virgules.
COLUMNS = (
    ("asset", "Numéro"),
    ("name", "Nom"),
    ("category_path", "Catégorie"),
    ("place_path", "Emplacement"),
    ("location", "Précision"),
    ("quantity", "Quantité"),
    ("unit", "Unité"),
    ("threshold", "Alerte à partir de"),
    ("tags", "Étiquettes"),
    ("brand", "Marque"),
    ("model", "Modèle"),
    ("serial", "Numéro de série"),
    ("purchase_date", "Acheté le"),
    ("purchase_price", "Prix d'achat"),
    ("purchase_shop", "Magasin"),
    ("warranty_until", "Garantie jusqu'au"),
    ("note", "Note"),
)


# L'export CSV de Homebox (en-têtes « HB.… ») : ses colonnes, vers les nôtres. Pour passer de Homebox à la
# Mémoire d'atelier sans rien retaper (Homebox n'est plus proposé dans l'Établi).
HOMEBOX = {
    "hb.name": "name",
    "hb.location": "place_path",
    "hb.labels": "tags",
    "hb.quantity": "quantity",
    "hb.description": "note",
    "hb.notes": "homebox_notes",
    "hb.manufacturer": "brand",
    "hb.model_number": "model",
    "hb.serial_number": "serial",
    "hb.purchase_price": "purchase_price",
    "hb.purchase_from": "purchase_shop",
    "hb.purchase_time": "purchase_date",
    "hb.warranty_expires": "warranty_until",
}


def _from_homebox(values):
    """Une ligne de Homebox : emplacement « Garage / Étagère », étiquettes « a;b », dates avec l'heure."""
    if values.get("place_path"):
        values["place_path"] = values["place_path"].replace("/", "›")
    if values.get("tags"):
        values["tags"] = values["tags"].replace(";", ",")
    for key in ("purchase_date", "warranty_until"):
        date = values.get(key, "")[:10]
        values[key] = date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) and not date.startswith("0001") else ""
    if values.get("purchase_price"):
        price = _price(values["purchase_price"])
        values["purchase_price"] = f"{price:g} €" if price else ""
    notes = values.pop("homebox_notes", "")
    values["note"] = "\n".join(part for part in (values.get("note", ""), notes) if part)
    return values


def _price(text):
    """« 129 € », « 1 299,90 » → 129.0, 1299.9 ; illisible → 0."""
    cleaned = re.sub(r"[^\d,.]", "", str(text or "")).replace(",", ".")
    if cleaned.count(".") > 1:
        cleaned = cleaned.replace(".", "", cleaned.count(".") - 1)
    try:
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0


def _groups(items, key_of, tree):
    """Nombre et valeur par branche du premier niveau (« Sans … » pour les articles détachés)."""
    tops = {entry["id"]: entry for entry in tree}
    result = {}
    for item in items:
        branch = tops.get(key_of(item))
        name = tops[branch["top"]]["name"] if branch else ""
        group = result.setdefault(name, {"name": name, "count": 0, "value": 0.0})
        group["count"] += 1
        group["value"] += _price(item.get("purchase_price"))
    return sorted(result.values(), key=lambda group: (not group["name"], -group["value"], group["name"]))


def stats(today=None):
    today = today or workshop._today()
    data = workshop_stock.overview()
    items = data["items"]
    late = [
        {"item": item["id"], "name": item["name"], "title": task["title"], "next": task["next"]}
        for item in items
        for task in item.get("maintenance", [])
        if task["next"] <= today
    ]
    return {
        "count": len(items),
        "value": round(sum(_price(item.get("purchase_price")) for item in items), 2),
        "by_category": _groups(items, lambda item: item.get("category"), data["categories"]),
        "by_place": _groups(items, lambda item: item.get("place"), data["locations"]),
        "low": [{"id": i["id"], "name": i["name"]} for i in items if i["low"]],
        "warranty_soon": [
            {"id": i["id"], "name": i["name"], "until": i["warranty_until"]} for i in items if i["warranty_soon"]
        ],
        "maintenance_late": late,
    }


def export_csv():
    data = workshop_stock.overview()
    paths = {entry["id"]: entry["path"] for entry in data["categories"]}
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([title for _, title in COLUMNS])
    for item in data["items"]:
        values = {**item, "category_path": paths.get(item.get("category"), ""), "tags": ", ".join(item.get("tags", []))}
        writer.writerow(["" if values.get(key) is None else str(values.get(key, "")) for key, _ in COLUMNS])
    return "﻿" + buffer.getvalue()  # BOM : Excel lit les accents


def _path_id(state, kind, path):
    """L'id d'une branche d'après son chemin (« CNC › Fraises »), créée si elle manque."""
    parent = None
    for name in [part.strip() for part in re.split(r"›|>", path) if part.strip()][: workshop_categories.MAX_DEPTH]:
        found = next(
            (e for e in state[kind] if e.get("parent") == parent and e["name"].lower() == name.lower()),
            None,
        )
        parent = (found or workshop_categories.add(state, {"name": name, "parent": parent}, kind))["id"]
    return parent


def import_csv(text, who=None):
    """Ajoute les articles d'un tableau ; renvoie combien ont été ajoutés et lesquels ont été passés."""
    text = text.lstrip("﻿")
    if not text.strip():
        raise ValueError("Le fichier est vide.")
    delimiter = ";" if text.split("\n", 1)[0].count(";") >= text.split("\n", 1)[0].count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    titles = {title.lower(): key for key, title in COLUMNS} | HOMEBOX
    header = [titles.get(cell.strip().lower()) for cell in rows[0]]
    homebox = any(cell.strip().lower().startswith("hb.") for cell in rows[0])
    if "name" not in header:
        raise ValueError("Colonne « Nom » introuvable : pars d'un export du stock (ou de Homebox).")
    if len(rows) > 5001:
        raise ValueError("5000 lignes au plus.")
    added, skipped = 0, []
    with workshop_stock._lock:
        state = workshop_stock._read()
        names = {item["name"].lower() for item in state["items"]}
        for row in rows[1:]:
            values = {key: cell.strip() for key, cell in zip(header, row) if key}
            refused = _import_row(state, _from_homebox(values) if homebox else values, names, who)
            if refused is None:
                added += 1
            elif refused:
                skipped.append(refused)
        workshop_stock._write(state)
    return {"added": added, "skipped": skipped}


def _import_row(state, values, names, who):
    """Une ligne : None si ajoutée, "" si vide, sinon pourquoi elle est passée."""
    name = values.get("name", "")
    if not name:
        return ""
    if name.lower() in names:
        return name
    fields = {key: values[key] for key in values if key not in ("asset", "category_path", "place_path")}
    if values.get("category_path"):
        fields["category"] = _path_id(state, "categories", values["category_path"])
    if values.get("place_path"):
        fields["place"] = _path_id(state, "locations", values["place_path"])
    try:
        entry = workshop_stock._fields(fields, state)
    except (ValueError, KeyError) as error:
        return f"{name} ({error})"
    state["items"].append(
        {
            "id": workshop._new_id(),
            "asset": workshop_stock._asset(state["next_asset"]),
            **entry,
            "alerted": False,
            "warranty_alerted": False,
            "by": who,
        }
    )
    state["next_asset"] += 1
    names.add(name.lower())
    return None


def duplicate(item_id, who=None):
    original = workshop_stock.item(item_id)
    fields = {key: original.get(key) for key in original if key not in ("id", "asset", "folder", "by")}
    fields["name"] = f"{original['name']} (copie)"
    number = 2
    existing = {item["name"].lower() for item in workshop_stock.overview()["items"]}
    while fields["name"].lower() in existing:
        fields["name"] = f"{original['name']} (copie {number})"
        number += 1
    fields["maintenance"] = [{**task, "id": None} for task in original.get("maintenance", [])]
    return workshop_stock.add_item(fields, who)
