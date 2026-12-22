"""API de Photos › À imprimer : des sélections de photos à faire tirer, sans copie sur le serveur.

Sommaire :
  GET    /api/photos/print                          print_lists (les sélections)
  POST   /api/photos/print                          print_create ({name})
  GET    /api/photos/print/browse                   print_browse (?folder= : sous-dossiers et photos de Photos)
  GET    /api/photos/print/{id}                     print_detail (la sélection, photo par photo)
  PATCH  /api/photos/print/{id}                     print_rename ({name})
  DELETE /api/photos/print/{id}                     print_delete (aucune photo n'est touchée)
  POST   /api/photos/print/{id}/photos              print_add ({paths})
  PATCH  /api/photos/print/{id}/photos              print_item ({path, copies?, format?, focus?})
  POST   /api/photos/print/{id}/format              print_format_all ({format} : toute la sélection)
  POST   /api/photos/print/{id}/status              print_status ({status} : preparing, copied, printed)
  DELETE /api/photos/print/{id}/photos              print_remove ({path})
  POST   /api/photos/print/{id}/key                 print_to_key ({disk} : le dossier de la sélection sur la clé)
  interne : _ready, _paths ; _run, _body (routes/tool_helpers.py)
"""

from fastapi import APIRouter, HTTPException, Request

from routes.photos import _ready
from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from services import photos_key, photos_print

router = APIRouter()


def _paths(value):
    if not isinstance(value, list) or not value or len(value) > photos_print.MAX_ITEMS:
        raise HTTPException(400, "Photos refusées.")
    if not all(isinstance(item, str) and len(item) < 1000 for item in value):
        raise HTTPException(400, "Photos refusées.")
    return value


@router.get("/api/photos/print")
def print_lists(request: Request):
    _ready(request)
    return {"lists": photos_print.lists()}


@router.post("/api/photos/print")
async def print_create(request: Request):
    _ready(request)
    return _run(photos_print.create, (await _body(request)).get("name"))


@router.get("/api/photos/print/browse")
def print_browse(request: Request, folder: str = ""):
    _ready(request)
    return photos_print.browse(folder)


@router.get("/api/photos/print/{list_id}")
def print_detail(list_id: str, request: Request):
    _ready(request)
    return _run(photos_print.detail, list_id)


@router.patch("/api/photos/print/{list_id}")
async def print_rename(list_id: str, request: Request):
    _ready(request)
    return _run(photos_print.rename, list_id, (await _body(request)).get("name"))


@router.delete("/api/photos/print/{list_id}")
def print_delete(list_id: str, request: Request):
    _ready(request)
    _run(photos_print.delete, list_id)
    return {"ok": True}


@router.post("/api/photos/print/{list_id}/photos")
async def print_add(list_id: str, request: Request):
    _ready(request)
    return _run(photos_print.add, list_id, _paths((await _body(request)).get("paths")))


@router.patch("/api/photos/print/{list_id}/photos")
async def print_item(list_id: str, request: Request):
    _ready(request)
    body = await _body(request)
    fields = {key: body[key] for key in ("copies", "format", "focus") if key in body}
    return _run(photos_print.update_item, list_id, str(body.get("path") or ""), fields)


@router.post("/api/photos/print/{list_id}/format")
async def print_format_all(list_id: str, request: Request):
    _ready(request)
    _run(photos_print.set_format_all, list_id, (await _body(request)).get("format"))
    return {"ok": True}


@router.post("/api/photos/print/{list_id}/status")
async def print_status(list_id: str, request: Request):
    _ready(request)
    _run(photos_print.set_status, list_id, (await _body(request)).get("status"))
    return {"ok": True}


@router.delete("/api/photos/print/{list_id}/photos")
async def print_remove(list_id: str, request: Request):
    _ready(request)
    _run(photos_print.remove, list_id, str((await _body(request)).get("path") or ""))
    return {"ok": True}


@router.post("/api/photos/print/{list_id}/key")
async def print_to_key(list_id: str, request: Request):
    _ready(request)
    disk = str((await _body(request)).get("disk") or "")
    name, files = _run(photos_print.key_files, list_id)
    copied = lambda: photos_print.set_status(list_id, "copied")  # noqa: E731 (copie vérifiée : « sur la clé le … »)
    return _run(photos_key.start_print, disk, name, files, request.state.name, copied)
