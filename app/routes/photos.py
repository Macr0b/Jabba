"""API de Photos (étape 1 : le socle) et de « Copier sur une clé ».

Sommaire :
  GET  /api/photos               overview (bilan par année, À ranger, sans date, écartés, abîmées, place)
  PUT  /api/photos/root          choose_root ({path} : le dossier Photos, s'il n'est pas dans « Mes dossiers »)
  POST /api/photos/arrivals      check_arrivals (regarder « À ranger » tout de suite)
  GET  /api/photos/keys          plugged_keys (clés branchées, place, dernière copie, copie en cours)
  POST /api/photos/keys/copy     copy_to_key ({disk, folders} : copie vérifiée, rien n'est effacé de la clé)
  interne : _ready ; _run, _body (routes/tool_helpers.py)
"""

from fastapi import APIRouter, HTTPException, Request

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard, tool_access
from services import photos, photos_key

router = APIRouter()


def _ready(request):
    tool_access.require(request, "photos")
    if not photos.is_enabled():
        raise HTTPException(404, "Photos n'est pas activé (Établi).")


@router.get("/api/photos")
def overview(request: Request):
    _ready(request)
    return photos.overview()


@router.put("/api/photos/root")
async def choose_root(request: Request):
    _ready(request)
    return {"root": _run(photos.set_root, (await _body(request)).get("path"))}


@router.post("/api/photos/arrivals")
def check_arrivals(request: Request):
    _ready(request)
    return {"discarded": photos.arrivals()}


@router.get("/api/photos/keys")
def plugged_keys(request: Request):
    guard.require_admin(request)
    return {"keys": photos_key.keys(), "job": photos_key.job()}


@router.post("/api/photos/keys/copy")
async def copy_to_key(request: Request):
    guard.require_admin(request)
    body = await _body(request)
    folders = body.get("folders")
    if not isinstance(folders, list) or not all(isinstance(item, str) for item in folders) or len(folders) > 20:
        raise HTTPException(400, "Dossiers refusés.")
    return _run(photos_key.start, str(body.get("disk") or ""), folders, request.state.name)
