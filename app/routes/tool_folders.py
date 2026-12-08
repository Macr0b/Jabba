"""API des dossiers des outils (Réglages › Serveur › Dossiers des outils) : où ils sont, et les déménager.

Sommaire :
  GET    /api/tool-folders                 folders  ({folders: [{id, name, path, job…}]})
  POST   /api/tool-folders/{id}/move       move     ({parent}) : tout le dossier part dans `parent`
  interne : _allowed
"""

from fastapi import APIRouter, HTTPException, Request

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard, tool_access
from services import tool_folders

router = APIRouter()


def _allowed(request, entry):
    """Admin, et accès à l'outil dont c'est le dossier (Établi › Accès)."""
    return tool_access.can_use(request.state.session, entry["tool"])


@router.get("/api/tool-folders")
def folders(request: Request):
    guard.require_admin(request)
    return {"folders": [entry for entry in tool_folders.listing() if _allowed(request, entry)]}


@router.post("/api/tool-folders/{folder_id}/move")
async def move(folder_id: str, request: Request):
    guard.require_admin(request)
    entry = tool_folders.FOLDERS.get(folder_id)
    if entry is None or not _allowed(request, entry):
        raise HTTPException(404, "Dossier inconnu.")
    parent = (await _body(request)).get("parent")
    return _run(tool_folders.start, folder_id, str(parent or ""), request.state.name)
