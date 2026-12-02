"""API du stock et des prêts de la mémoire d'atelier, et des étiquettes à QR code.

Sommaire :
  GET    /api/workshop/stock                         stock_overview (catégories, articles, à racheter)
  POST   /api/workshop/stock/categories              add_category
  POST   /api/workshop/stock/categories/starter      starter_categories (Laser, CNC, Outils manuels, Cuisine)
  PATCH  /api/workshop/stock/categories/{id}         edit_category (nom, couleur)
  POST   /api/workshop/stock/categories/{id}/move    move_category ({"direction": "up"} ou "down")
  DELETE /api/workshop/stock/categories/{id}         remove_category (les articles restent)
  POST   /api/workshop/stock/places                  add_place
  GET    /api/workshop/stock/places/{id}             show_place (ce qu'il contient)
  PATCH  /api/workshop/stock/places/{id}             edit_place
  POST   /api/workshop/stock/places/{id}/move        move_place
  DELETE /api/workshop/stock/places/{id}             remove_place (les articles restent)
  PUT    /api/workshop/stock/attachments-root        attachments_root (dossier des pièces jointes)
  POST   /api/workshop/stock/items                   add_item
  GET    /api/workshop/stock/items/{id}              show_item
  PATCH  /api/workshop/stock/items/{id}              edit_item
  DELETE /api/workshop/stock/items/{id}              remove_item
  POST   /api/workshop/stock/items/{id}/adjust       adjust_item ({"delta": 1} ou -1)
  POST   /api/workshop/stock/items/{id}/duplicate    duplicate_item
  POST   /api/workshop/stock/items/{id}/maintenance/{task}/done  maintenance_done
  GET    /api/workshop/stock/stats                   stock_stats (chiffres)
  GET    /api/workshop/stock/export.csv              export_stock (tableur)
  POST   /api/workshop/stock/import                  import_stock ({"text": contenu du CSV})
  GET    /api/workshop/machines/{id}/consumables     machine_consumables
  GET    /api/workshop/loans                         loan_list
  POST   /api/workshop/loans                         add_loan
  POST   /api/workshop/loans/{id}/returned           loan_returned
  DELETE /api/workshop/loans/{id}                    remove_loan
  GET    /api/workshop/qr.svg?machine=…|item=…|place=…  label_qr_code (ouvre la fiche dans Jabba)
  interne : _body
"""

import io

from fastapi import APIRouter, HTTPException, Request, Response

from routes.workshop import _ready, _run
from services import workshop, workshop_inventory, workshop_loans, workshop_stock

router = APIRouter()


async def _body(request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête illisible.")
    return body


# ---------------------------------------------------------------- stock
@router.get("/api/workshop/stock")
def stock_overview(request: Request):
    _ready(request)
    return workshop_stock.overview()


@router.post("/api/workshop/stock/categories")
async def add_category(request: Request):
    _ready(request)
    return _run(workshop_stock.add_category, await _body(request))


@router.post("/api/workshop/stock/categories/starter")
def starter_categories(request: Request):
    _ready(request)
    return {"categories": _run(workshop_stock.add_starter_categories)}


@router.patch("/api/workshop/stock/categories/{category_id}")
async def edit_category(category_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.update_category, category_id, await _body(request))


@router.post("/api/workshop/stock/categories/{category_id}/move")
async def move_category(category_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.move_category, category_id, (await _body(request)).get("direction"))


@router.delete("/api/workshop/stock/categories/{category_id}")
def remove_category(category_id: str, request: Request):
    _ready(request)
    _run(workshop_stock.delete_category, category_id)
    return {"ok": True}


@router.post("/api/workshop/stock/places")
async def add_place(request: Request):
    _ready(request)
    return _run(workshop_stock.add_place, await _body(request))


@router.get("/api/workshop/stock/places/{place_id}")
def show_place(place_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.place, place_id)


@router.patch("/api/workshop/stock/places/{place_id}")
async def edit_place(place_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.update_place, place_id, await _body(request))


@router.post("/api/workshop/stock/places/{place_id}/move")
async def move_place(place_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.move_place, place_id, (await _body(request)).get("direction"))


@router.delete("/api/workshop/stock/places/{place_id}")
def remove_place(place_id: str, request: Request):
    _ready(request)
    _run(workshop_stock.delete_place, place_id)
    return {"ok": True}


@router.put("/api/workshop/stock/attachments-root")
async def attachments_root(request: Request):
    _ready(request)
    return _run(workshop_stock.set_attachments_root, (await _body(request)).get("path"))


@router.post("/api/workshop/stock/items")
async def add_item(request: Request):
    _ready(request)
    return _run(workshop_stock.add_item, await _body(request), request.state.name)


@router.get("/api/workshop/stock/items/{item_id}")
def show_item(item_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.item, item_id)


@router.patch("/api/workshop/stock/items/{item_id}")
async def edit_item(item_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.update_item, item_id, await _body(request))


@router.delete("/api/workshop/stock/items/{item_id}")
def remove_item(item_id: str, request: Request):
    _ready(request)
    _run(workshop_stock.delete_item, item_id)
    return {"ok": True}


@router.post("/api/workshop/stock/items/{item_id}/adjust")
async def adjust_item(item_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.adjust, item_id, (await _body(request)).get("delta"))


@router.post("/api/workshop/stock/items/{item_id}/duplicate")
def duplicate_item(item_id: str, request: Request):
    _ready(request)
    return _run(workshop_inventory.duplicate, item_id, request.state.name)


@router.post("/api/workshop/stock/items/{item_id}/maintenance/{task_id}/done")
def maintenance_done(item_id: str, task_id: str, request: Request):
    _ready(request)
    return _run(workshop_stock.maintenance_done, item_id, task_id)


@router.get("/api/workshop/stock/stats")
def stock_stats(request: Request):
    _ready(request)
    return workshop_inventory.stats()


@router.get("/api/workshop/stock/export.csv")
def export_stock(request: Request):
    _ready(request)
    name = f"stock-atelier-{workshop._today()}.csv"
    return Response(
        workshop_inventory.export_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


@router.post("/api/workshop/stock/import")
async def import_stock(request: Request):
    _ready(request)
    text = (await _body(request)).get("text")
    if not isinstance(text, str) or len(text) > 5_000_000:
        raise HTTPException(400, "Fichier illisible ou trop gros (5 Mo au plus).")
    return _run(workshop_inventory.import_csv, text, request.state.name)


@router.get("/api/workshop/machines/{machine_id}/consumables")
def machine_consumables(machine_id: str, request: Request):
    _ready(request)
    return {"items": workshop_stock.items_for_machine(machine_id)}


# ---------------------------------------------------------------- prêts
@router.get("/api/workshop/loans")
def loan_list(request: Request):
    _ready(request)
    return workshop_loans.loans()


@router.post("/api/workshop/loans")
async def add_loan(request: Request):
    _ready(request)
    return _run(workshop_loans.add_loan, await _body(request), request.state.name)


@router.post("/api/workshop/loans/{loan_id}/returned")
def loan_returned(loan_id: str, request: Request):
    _ready(request)
    return _run(workshop_loans.returned, loan_id)


@router.delete("/api/workshop/loans/{loan_id}")
def remove_loan(loan_id: str, request: Request):
    _ready(request)
    _run(workshop_loans.delete_loan, loan_id)
    return {"ok": True}


# ---------------------------------------------------------------- étiquettes
@router.get("/api/workshop/qr.svg")
def label_qr_code(request: Request, machine: str = "", item: str = "", place: str = ""):
    """Le QR code d'une étiquette : il ouvre la fiche de la machine, de l'article ou de l'emplacement."""
    _ready(request)
    import segno

    if machine:
        _run(workshop.machine, machine)
        target = f"machine={machine}"
    elif item:
        _run(workshop_stock.item, item)
        target = f"article={item}"
    elif place:
        _run(workshop_stock.place, place)
        target = f"lieu={place}"
    else:
        raise HTTPException(400, "Machine ou article attendu.")
    host = request.headers.get("host", "")
    link = f"https://{host}/#/atelier?{target}"
    buffer = io.BytesIO()
    segno.make(link, error="m").save(buffer, kind="svg", scale=8, border=2, dark="#111418", light="#ffffff")
    return Response(buffer.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})
