"""API de la Veille des pages : les pages surveillées, ce qui a changé, si les sites répondent.

Sommaire :
  GET    /api/page-watch                 page_list (pages, état, derniers changements)
  POST   /api/page-watch                 add_page ({name, url, mode, every, selector, ignore, keywords})
  PATCH  /api/page-watch/{id}            edit_page (dont {paused})
  DELETE /api/page-watch/{id}            remove_page
  POST   /api/page-watch/{id}/check      check_page (vérifier maintenant)
  GET    /api/page-watch/{id}/version?at= page_version (la page telle qu'elle était à un changement)
  GET    /api/page-watch/export          export_pages (la liste, en JSON)
  POST   /api/page-watch/import          import_pages (un export, ou une adresse par ligne : {text} ou {pages})
  interne : _ready ; _run, _body (routes/tool_helpers.py)
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import tool_access
from services import page_watch

router = APIRouter()


def _ready(request):
    tool_access.require(request, "veille")
    if not page_watch.is_enabled():
        raise HTTPException(404, "La veille des pages n'est pas activée (Établi).")


@router.get("/api/page-watch/export")
def export_pages(request: Request):
    _ready(request)
    headers = {"Content-Disposition": "attachment; filename=veille-des-pages.json"}
    return JSONResponse(page_watch.export(), headers=headers)


@router.post("/api/page-watch/import")
async def import_pages(request: Request):
    _ready(request)
    body = await _body(request)
    data = body.get("text") if isinstance(body.get("text"), str) else body
    return _run(page_watch.import_pages, data, request.state.name)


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


@router.get("/api/page-watch/{page_id}/version")
def page_version(page_id: str, request: Request, at: float = 0):
    _ready(request)
    return {"lines": _run(page_watch.version, page_id, at)}
