"""API de « Mes serveurs » (le sélecteur de serveurs du menu), et /api/hello : un autre Jabba demande « es-tu un
Jabba ? » depuis ton navigateur (il ne reçoit que le nom et la couleur de ce serveur).

Sommaire :
  GET    /api/hello              hello        (public, lisible depuis un autre serveur : nom et couleur)
  GET    /api/servers            servers_list (ce serveur et les autres)
  POST   /api/servers            add_server   ({url, name, color}) super admin
  DELETE /api/servers            remove_server ({url}) super admin
  POST   /api/servers/color      set_color    ({color}) super admin
  GET    /api/servers/peers      peers        (les appareils Tailscale où chercher un Jabba) super admin
  interne : _own_name
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import config
from host import commands
from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard
from services import servers

router = APIRouter()


def _own_name():
    return "serveur-demo" if config.DEMO else commands.run_action("server_name")[1].strip()


@router.get("/api/hello")
def hello():
    own = servers.listing(_own_name())["own"]
    return JSONResponse({"jabba": True, **own}, headers={"Access-Control-Allow-Origin": "*"})


@router.get("/api/servers")
def servers_list(request: Request):
    guard.require_admin(request)
    return servers.listing(_own_name())


@router.post("/api/servers")
async def add_server(request: Request):
    guard.require_super_admin(request)
    body = await _body(request)
    return _run(servers.add, body.get("url"), body.get("name"), body.get("color"), request.state.name)


@router.delete("/api/servers")
async def remove_server(request: Request):
    guard.require_super_admin(request)
    return servers.remove(str((await _body(request)).get("url") or ""), request.state.name)


@router.post("/api/servers/color")
async def set_color(request: Request):
    guard.require_super_admin(request)
    _run(servers.set_color, (await _body(request)).get("color"), request.state.name)
    return servers.listing(_own_name())


@router.get("/api/servers/peers")
def peers(request: Request):
    guard.require_super_admin(request)
    return servers.peers()
