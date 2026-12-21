"""API des voyants des baies (Disques), seulement sur un NAS reconnu (série DX/DXP) (services/bay_leds.py).

Sommaire :
  GET  /api/bay-leds            leds_state   (reconnu ? activé ? l'état de chaque baie)
  POST /api/bay-leds            set_enabled  ({enabled}) : l'interrupteur (super admin)
  POST /api/bay-leds/locate     locate       ({bay}) : fait clignoter une baie 2 minutes, pour la trouver
"""

from fastapi import APIRouter, Request

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard
from services import bay_leds

router = APIRouter()


@router.get("/api/bay-leds")
def leds_state(request: Request):
    guard.require_admin(request)
    return bay_leds.status()


@router.post("/api/bay-leds")
async def set_enabled(request: Request):
    guard.require_super_admin(request)
    body = await _body(request)
    bay_leds.set_enabled(bool(body.get("enabled")), request.state.name)
    return bay_leds.status()


@router.post("/api/bay-leds/locate")
async def locate(request: Request):
    guard.require_admin(request)
    bay = (await _body(request)).get("bay")
    if not isinstance(bay, int) or isinstance(bay, bool):
        bay = -1
    _run(bay_leds.locate, bay, request.state.name)
    return {"ok": True}
