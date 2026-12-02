"""API des créneaux des gros travaux (Réglages › Serveur) : quand le serveur fait ses tâches gourmandes.

Sommaire :
  GET  /api/heavy-hours   heavy_hours_state (créneaux, et ce qui les suit : sauvegarde, antivirus, Jellyfin)
  POST /api/heavy-hours   set_heavy_hours ({ranges: [{start, end}]} ; liste vide : la nuit, de 2 h à 6 h)
  interne : _installed ; _run, _body (routes/tool_helpers.py)
"""

from fastapi import APIRouter, Request

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard
from services import antivirus, backups, heavy_hours, heavy_hours_jellyfin, tool_credentials, tools
from services.service_error import ServiceError

router = APIRouter()


def _installed():
    try:
        return {tool["id"] for tool in tools.list_tools()}
    except ServiceError:
        return set()


@router.get("/api/heavy-hours")
def heavy_hours_state(request: Request):
    guard.require_admin(request)
    settings = backups.read()
    installed = _installed()
    return {
        **heavy_hours.read(),
        "backup": {"active": settings["active"], "hour": settings["hour"], "starts": backups.start_hour(settings)},
        "antivirus": antivirus.installed(),
        "jellyfin": {
            **heavy_hours_jellyfin.status(),
            "installed": "jellyfin" in installed,
            "login": bool(tool_credentials.read("jellyfin")),
        },
    }


@router.post("/api/heavy-hours")
async def set_heavy_hours(request: Request):
    guard.require_super_admin(request)
    body = await _body(request)
    return _run(heavy_hours.save, body.get("ranges"), request.state.name)
