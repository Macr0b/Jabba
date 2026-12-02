"""API des Courses : la liste partagée, liée au stock de la Mémoire d'atelier.

Sommaire :
  GET    /api/shopping                         shopping_list (lignes, lignes du stock, magasins, récents, habituels)
  POST   /api/shopping/items                   add_lines ({name : un ou plusieurs, séparés par des virgules ; quantity, store})
  PATCH  /api/shopping/items/{id}              edit_line ({checked, quantity, store, note, name})
  DELETE /api/shopping/items/{id}              remove_line
  POST   /api/shopping/clear                   clear_cart (vider le caddie)
  POST   /api/shopping/favorites               favorite ({name, on})
  POST   /api/shopping/stock/{article}/bought  bought ({quantity} : ajouté au stock)
  POST   /api/shopping/stock/{article}/skip    skip (pas cette fois)
  interne : _ready, _run, _body
"""

from fastapi import APIRouter, HTTPException, Request

from security import tool_access
from services import shopping

router = APIRouter()


def _ready(request):
    tool_access.require(request, "courses")
    if not shopping.is_enabled():
        raise HTTPException(404, "Les courses ne sont pas activées (Établi).")


def _run(action, *args):
    try:
        return action(*args)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except KeyError as error:
        raise HTTPException(404, f"Introuvable : {error.args[0]}.")


async def _body(request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête illisible.")
    return body


@router.get("/api/shopping")
def shopping_list(request: Request):
    _ready(request)
    return shopping.overview()


@router.post("/api/shopping/items")
async def add_lines(request: Request):
    _ready(request)
    return _run(shopping.add, await _body(request), request.state.name)


@router.patch("/api/shopping/items/{line_id}")
async def edit_line(line_id: str, request: Request):
    _ready(request)
    return _run(shopping.update, line_id, await _body(request))


@router.delete("/api/shopping/items/{line_id}")
def remove_line(line_id: str, request: Request):
    _ready(request)
    _run(shopping.delete, line_id)
    return {"ok": True}


@router.post("/api/shopping/clear")
def clear_cart(request: Request):
    _ready(request)
    return {"cleared": shopping.clear_checked()}


@router.post("/api/shopping/favorites")
async def favorite(request: Request):
    _ready(request)
    body = await _body(request)
    return {"favorites": _run(shopping.set_favorite, body.get("name"), body.get("on") is True)}


@router.post("/api/shopping/stock/{item_id}/bought")
async def bought(item_id: str, request: Request):
    _ready(request)
    body = await _body(request)
    return _run(shopping.stock_bought, item_id, body.get("quantity"))


@router.post("/api/shopping/stock/{item_id}/skip")
def skip(item_id: str, request: Request):
    _ready(request)
    _run(shopping.stock_skip, item_id)
    return {"ok": True}
