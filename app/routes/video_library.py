"""API de la vidéothèque : films et séries, affiches, où en est chaque compte.

Sommaire :
  GET  /api/videos                       videos_overview (continuer, ajoutés récemment, films, séries)
  GET  /api/videos/movie/{id}            one_movie
  GET  /api/videos/show?name=…           one_show (saisons, épisodes, épisode suivant)
  GET  /api/videos/poster?key=…          video_poster (affiche gardée sur le serveur)
  POST /api/videos/{id}/progress         save_progress ({"position", "duration"})
  POST /api/videos/{id}/watched          mark_watched ({"watched": true|false})
  POST /api/videos/list                  in_list ({"list": "favorites"|"later", "key": id ou « show:Nom », "on"})
  PUT  /api/videos/folders               choose_folders (super admin)
  POST /api/videos/scan                  rescan (relire les dossiers, puis chercher les fiches)
  POST /api/videos/fix/search            fix_search ({movie: id | show: nom, words}) : pages Wikipédia à choisir
  GET  /api/videos/fix/image?url=…       fix_image (vignette Wikimedia relayée : le navigateur n'ouvre que Jabba)
  POST /api/videos/fix/choose            fix_choose ({movie | show, language, page} ou {…, none: true})
  interne : _ready, _target ; _run, _body (routes/tool_helpers.py)
"""

import threading

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard, tool_access
from services import video_fix, video_library, wikipedia_info

router = APIRouter()


def _ready(request):
    tool_access.require(request, "videotheque")
    if not video_library.is_enabled():
        raise HTTPException(404, "La vidéothèque n'est pas activée (Établi).")


@router.get("/api/videos")
def videos_overview(request: Request):
    _ready(request)
    return video_library.overview(request.state.name)


@router.get("/api/videos/movie/{item_id}")
def one_movie(item_id: str, request: Request):
    _ready(request)
    return _run(video_library.movie, request.state.name, item_id)


@router.get("/api/videos/show")
def one_show(request: Request, name: str = ""):
    _ready(request)
    return _run(video_library.show, request.state.name, name)


@router.get("/api/videos/poster")
def video_poster(request: Request, key: str = "", v: str = ""):  # v : version de la fiche (cache)
    _ready(request)
    path, kind = _run(video_library.poster, key)
    return FileResponse(path, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@router.post("/api/videos/{item_id}/progress")
async def save_progress(item_id: str, request: Request):
    _ready(request)
    body = await _body(request)
    try:
        position, duration = float(body.get("position")), float(body.get("duration") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "Position illisible.")
    _run(video_library.save_progress, request.state.name, item_id, position, duration)
    return {"ok": True}


@router.post("/api/videos/{item_id}/watched")
async def mark_watched(item_id: str, request: Request):
    _ready(request)
    _run(video_library.set_watched, request.state.name, item_id, bool((await _body(request)).get("watched")))
    return {"ok": True}


@router.post("/api/videos/list")
async def in_list(request: Request):
    _ready(request)
    body = await _body(request)
    _run(
        video_library.set_in_list,
        request.state.name,
        str(body.get("list", "")),
        str(body.get("key", "")),
        bool(body.get("on")),
    )
    return {"ok": True}


@router.put("/api/videos/folders")
async def choose_folders(request: Request):
    guard.require_super_admin(request)
    if not video_library.is_enabled():
        raise HTTPException(404, "La vidéothèque n'est pas activée (Établi).")
    folders = _run(video_library.set_folders, (await _body(request)).get("folders"))
    threading.Thread(target=lambda: (video_library.scan(), video_library.enrich(30)), daemon=True).start()
    return {"folders": folders}


@router.post("/api/videos/scan")
def rescan(request: Request):
    _ready(request)
    count = video_library.scan()
    threading.Thread(target=video_library.enrich, args=(30,), daemon=True).start()
    return {"videos": count}


def _target(body):
    return {"movie": body.get("movie")} if body.get("movie") else {"show": body.get("show")}


@router.post("/api/videos/fix/search")
async def fix_search(request: Request):
    _ready(request)
    guard.require_admin(request)
    body = await _body(request)
    return {"pages": _run(video_fix.matches, _target(body), str(body.get("words") or ""))}


@router.post("/api/videos/fix/choose")
async def fix_choose(request: Request):
    _ready(request)
    guard.require_admin(request)
    body = await _body(request)
    if body.get("none"):
        return _run(video_fix.clear, _target(body))
    return _run(video_fix.choose, _target(body), str(body.get("language") or ""), str(body.get("page") or ""))


@router.get("/api/videos/fix/image")
def fix_image(request: Request, url: str = ""):
    _ready(request)
    found = wikipedia_info.fetch_image(url)
    if not found:
        raise HTTPException(404, "Introuvable : image.")
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=86400"})
