"""Mes outils (dans la mémoire d'atelier) : chaque outil, son état, prêté ou pas, d'un coup d'œil.

Inspiré du tableau de bord de Snipe-IT (chaque objet a un statut net, compté en haut) et de
ShareMyToolbox (la liste se lit par statut ; prêter et rendre d'un geste).
Un outil : une machine, ou un article du stock coché « C'est un outil » (ou qui a des entretiens).
Rangés par pôle, comme dans un fablab (Laser, CNC, Impression 3D, Couture… et les ateliers Bois,
Métal, Électronique) : la grande catégorie de l'article, ou le pôle choisi pour la machine.
Son statut, du plus fort au plus faible :
  out         Hors service (choisi à la main)
  loaned      Prêté (un prêt en cours sur cet article)
  repair      À réparer (choisi à la main)
  maintenance En entretien (choisi à la main, ou un entretien arrivé à échéance)
  ready       Prêt à servir

Sommaire :
  STATUSES                         : les statuts, dans l'ordre d'affichage
  board(today)                     : les outils (statut, détail, pôle), combien par statut, et les pôles
  set_condition(kind, id, value)   : l'état choisi à la main (machine ou article)
  interne : _status, _machine_tools, _item_tools, _poles
"""

from services import workshop, workshop_loans, workshop_stock

STATUSES = {
    "ready": "Prêt à servir",
    "loaned": "Prêté",
    "repair": "À réparer",
    "maintenance": "En entretien",
    "out": "Hors service",
}


def _status(condition, loan, late_tasks):
    """(statut, détail en clair)."""
    if condition == "out":
        return "out", ""
    if loan:
        late = " (en retard)" if loan["late"] else ""
        return "loaned", f"Prêté à {loan['who']} depuis le {loan['date']}{late}"
    if condition == "repair":
        return "repair", ""
    if condition == "maintenance" or late_tasks:
        return "maintenance", ("Entretien à faire : " + ", ".join(late_tasks)) if late_tasks else ""
    return "ready", ""


def _poles():
    """Les grandes catégories du stock, dans leur ordre : {id: {id, name, color}}, et pour chaque catégorie son pôle."""
    tree = workshop_stock.overview()["categories"]
    poles = {
        entry["id"]: {"id": entry["id"], "name": entry["name"], "color": entry["color"]}
        for entry in tree
        if entry["depth"] == 1
    }
    return poles, {entry["id"]: entry["top"] for entry in tree}


def _machine_tools(today):
    due = {}
    for reminder in workshop.due_reminders(today):
        due.setdefault(reminder["machine"], []).append(reminder["title"])
    result = []
    for machine in workshop.machines(today):
        status, detail = _status(machine.get("condition", "ok"), None, due.get(machine["id"], []))
        result.append(
            {
                "kind": "machine",
                "id": machine["id"],
                "name": machine["name"],
                "where": machine.get("location", ""),
                "pole": machine.get("pole") or None,
                "condition": machine.get("condition", "ok"),
                "status": status,
                "detail": detail,
                "loan": None,
            }
        )
    return result


def _item_tools(today):
    loans = {loan["item"]: loan for loan in workshop_loans.loans(today)["current"] if loan.get("item")}
    result = []
    for item in workshop_stock.overview()["items"]:
        if item.get("gone_date") or not (item.get("tool") or item.get("maintenance") or item["id"] in loans):
            continue  # un consommable (visserie, colle) : pas dans Mes outils
        late = [task["title"] for task in item.get("maintenance", []) if task["next"] <= today]
        loan = loans.get(item["id"])
        status, detail = _status(item.get("condition", "ok"), loan, late)
        result.append(
            {
                "kind": "item",
                "id": item["id"],
                "name": item["name"],
                "asset": item.get("asset", ""),
                "where": item["place_path"],
                "category": item.get("category"),
                "condition": item.get("condition", "ok"),
                "status": status,
                "detail": detail,
                "loan": loan and {"id": loan["id"], "who": loan["who"], "late": loan["late"]},
            }
        )
    return result


def board(today=None):
    today = today or workshop._today()
    poles, top = _poles()
    tools = sorted(_machine_tools(today) + _item_tools(today), key=lambda tool: tool["name"].lower())
    for tool in tools:
        pole = top.get(tool.pop("category", None)) if tool["kind"] == "item" else tool["pole"]
        tool["pole"] = pole if pole in poles else None
    counts = {status: sum(1 for tool in tools if tool["status"] == status) for status in STATUSES}
    return {
        "tools": tools,
        "counts": counts,
        "statuses": STATUSES,
        "conditions": workshop_stock.CONDITIONS,
        "poles": list(poles.values()),
    }


def set_condition(kind, tool_id, condition):
    if condition not in workshop_stock.CONDITIONS:
        raise ValueError("État inconnu.")
    if kind == "item":
        return workshop_stock.update_item(tool_id, {"condition": condition, "tool": True})
    if kind != "machine":
        raise ValueError("Outil inconnu.")
    with workshop._lock:
        state = workshop._read()
        machine = workshop._find(state["machines"], tool_id, "machine")
        machine["condition"] = condition
        workshop._write(state)
    return machine
