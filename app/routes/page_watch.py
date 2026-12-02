"""API de la Veille des pages : les pages surveillées, ce qui a changé, si les sites répondent.

Sommaire :
  GET    /api/page-watch                 page_list (pages, état, derniers changements)
  POST   /api/page-watch                 add_page ({name, url, mode, every, selector, ignore, keywords})
  PATCH  /api/page-watch/{id}            edit_page (dont {paused})
  DELETE /api/page-watch/{id}            remove_page
  POST   /api/page-watch/{id}/check      check_page (vérifier maintenant)
  interne : _ready, _run, _body
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request

from security import tool_access
from services import page_watch

router = APIRouter()


def _ready(request):
    tool_access.require(request, "veille")
    if not page_watch.is_enabled():
        raise HTTPException(404, "La veille des pages n'est pas activée (Établi).")


def _run(action, *args):
    try:
        return action(*args)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except KeyError as error:
        raise HTTPException(404, f"Introuvable : {error.args[0]}.")


async def _body(request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête illisible.")
    return body


@router.get("/api/page-watch")
def page_list(request: Request):
    _ready(request)
    return page_watch.overview()


@router.post("/api/page-watch")
async def add_page(request: Request):
    _ready(request)
    page = _run(page_watch.add, await _body(request), request.state.name)
    # La première lecture tout de suite : la page arrive avec son état, sans attendre le prochain tour.
    return await asyncio.to_thread(_run, page_watch.check, page["id"])


@router.patch("/api/page-watch/{page_id}")
async def edit_page(page_id: str, request: Request):
    _ready(request)
    return _run(page_watch.update, page_id, await _body(request))


@router.delete("/api/page-watch/{page_id}")
def remove_page(page_id: str, request: Request):
    _ready(request)
    _run(page_watch.delete, page_id)
    return {"ok": True}


@router.post("/api/page-watch/{page_id}/check")
async def check_page(page_id: str, request: Request):
    _ready(request)
    return await asyncio.to_thread(_run, page_watch.check, page_id)
