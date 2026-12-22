"""API de Photos (étape 1 : le socle) et de « Copier sur une clé ».

Sommaire :
  GET  /api/photos               overview (bilan par année, À ranger, sans date, écartés, abîmées, place)
  PUT  /api/photos/root          choose_root ({path} : le dossier Photos, s'il n'est pas dans « Mes dossiers »)
  POST /api/photos/arrivals      check_arrivals (regarder « À ranger » tout de suite)
  GET  /api/photos/cleanup       cleanup_groups (Ménage : doublons exacts et quasi-doublons, la version gardée)
  POST /api/photos/cleanup       cleanup_merge ({choices: [{id, keep}]} : le reste à la corbeille, 30 jours)
  POST /api/photos/prepare       prepare_now (index et empreintes d'image tout de suite)
  GET  /api/photos/thumb         thumb (?path=&size= : l'aperçu d'une photo du dossier, HEIC compris, 320 ou 1280 px)
  GET  /api/photos/sort          sort_queue (Trier : la file de « À ranger », ?depuis= un dépôt ; les dossiers, récents d'abord)
  POST /api/photos/sort          sort_act ({keep, folder, trash} : un geste ; ranger et/ou corbeille)
  POST /api/photos/sort/undo     sort_undo (annule le dernier geste)
  GET  /api/photos/showcase      showcase (Immich en vitrine : installé ?, relié ?, dernier passage, albums)
  POST /api/photos/showcase/plug   showcase_plug (super admin : (ré)installe Immich, qui se branche ensuite)
  POST /api/photos/showcase/login  showcase_login (super admin : {email, password} du compte Immich, une fois)
  POST /api/photos/showcase/sync   showcase_sync (un passage tout de suite)
  POST /api/photos/showcase/unplug showcase_unplug (super admin : débrancher ; les fichiers ne bougent pas)
  GET  /api/photos/keys          plugged_keys (clés branchées, place, dernière copie, copie en cours)
  POST /api/photos/keys/copy     copy_to_key ({disk, folders} : copie vérifiée, rien n'est effacé de la clé)
  interne : _ready, _ids ; _run, _body (routes/tool_helpers.py)
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from host import actions
from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard, tool_access
from services import (
    disk_browser,
    immich_api,
    optional_tools,
    photos,
    photos_cleanup,
    photos_key,
    photos_showcase,
    photos_sort,
    tools,
)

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


@router.get("/api/photos/cleanup")
def cleanup_groups(request: Request):
    _ready(request)
    return photos_cleanup.groups(photos._index()) | {"running": photos.preparing()}


@router.post("/api/photos/cleanup")
async def cleanup_merge(request: Request):
    _ready(request)
    choices = (await _body(request)).get("choices")
    if not isinstance(choices, list) or len(choices) > 5000 or not all(isinstance(item, dict) for item in choices):
        raise HTTPException(400, "Choix refusés.")
    return photos_cleanup.merge(choices, request.state.name)


@router.post("/api/photos/prepare")
def prepare_now(request: Request):
    _ready(request)
    return photos.prepare_now()


@router.get("/api/photos/thumb")
def thumb(path: str, request: Request, size: int = 320):
    _ready(request)
    try:
        return FileResponse(
            photos_cleanup.thumbnail(path, size),
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=86400"},
        )
    except disk_browser.Refusal as error:
        raise HTTPException(error.code, error.message)


def _ids(value):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 5000 or not all(isinstance(item, str) for item in value):
        raise HTTPException(400, "Photos refusées.")
    return value


@router.get("/api/photos/sort")
def sort_queue(request: Request, depuis: str = ""):
    _ready(request)
    return photos_sort.queue(depuis[:200] or None)


@router.post("/api/photos/sort")
async def sort_act(request: Request):
    _ready(request)
    body = await _body(request)
    keep, trash = _ids(body.get("keep")), _ids(body.get("trash"))
    try:
        return _run(photos_sort.act, keep, body.get("folder"), trash, request.state.name)
    except disk_browser.Refusal as error:
        raise HTTPException(error.code, error.message)


@router.post("/api/photos/sort/undo")
def sort_undo(request: Request):
    _ready(request)
    return photos_sort.undo(request.state.name)


@router.get("/api/photos/showcase")
async def showcase(request: Request):
    _ready(request)
    immich = next((tool for tool in await asyncio.to_thread(tools.list_tools) if tool["id"] == "immich"), None)
    return {**photos_showcase.status(), "installed": bool(immich), "address": (immich or {}).get("link")}


@router.post("/api/photos/showcase/plug")
def showcase_plug(request: Request):
    _ready(request)
    guard.require_super_admin(request)
    try:
        return optional_tools.install("immich", request.state.name)
    except actions.ActionError as error:
        raise HTTPException(400, str(error))


@router.post("/api/photos/showcase/login")
async def showcase_login(request: Request):
    _ready(request)
    guard.require_super_admin(request)
    body = await _body(request)
    email, password = body.get("email"), body.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        raise HTTPException(400, "E-mail et mot de passe d'Immich, s'il te plaît.")
    try:
        await asyncio.to_thread(photos_showcase.connect, email, password, request.state.name)
    except (ValueError, immich_api.ImmichError) as error:
        raise HTTPException(400, str(error))
    return photos_showcase.status()


@router.post("/api/photos/showcase/sync")
def showcase_sync(request: Request):
    _ready(request)
    return photos_showcase.sync_now(request.state.name)


@router.post("/api/photos/showcase/unplug")
def showcase_unplug(request: Request):
    _ready(request)
    guard.require_super_admin(request)
    photos_showcase.disconnect(request.state.name)
    return photos_showcase.status()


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
