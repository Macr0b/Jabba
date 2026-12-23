"""API des outils (conteneurs Docker) : liste, icônes, démarrer, arrêter, mettre à jour.

Sommaire :
  GET  /api/tools                       list_tools
  GET  /api/icon/{pid}                  tool_icon
  POST /api/tools/{pid}/restart      restart_tool
  POST /api/tools/{pid}/start        start_tool
  POST /api/tools/{pid}/stop         stop_tool
  POST /api/tools/{pid}/upgrade   update_tool
  GET  /api/tools/{pid}/logs?lines=…     tool_logs_text (les journaux de ses conteneurs)
  GET  /api/tools/{pid}/config          tool_config_text (super admin : compose et .env, secrets cachés)
  PUT  /api/tools/{pid}/config          tool_config_save (super admin, mot de passe récent : {compose, env})
  POST /api/tools/{pid}/config/restore  tool_config_restore (super admin : la configuration d'avant)
  GET  /api/tools/{pid}/settings        tool_settings (super admin : mise à jour automatique de l'outil, et pour
                                        Vaultwarden et Time Machine leurs réglages simples)
  PUT  /api/tools/{pid}/settings        save_tool_settings (super admin : {auto_update}, inscriptions, place maximale)
  GET  /api/tools-auto-update           auto_update_state (les outils se mettent-ils à jour tout seuls ?)
  POST /api/tools-auto-update           set_auto_update (super admin : {enabled})
  GET  /api/tools-usage                 usage_per_tool (mémoire et processeur de chaque outil)
  GET  /api/tools-versions              tool_versions (mise à jour disponible ?)
  POST /api/tools-versions/check     check_tool_versions
  GET  /api/tools-favorites               favorite_tools (les outils marqués d'une étoile, dans l'ordre)
  POST /api/tools-favorites               set_favorite_tool ({id, favorite})
  interne : _tool_task, _settings
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

import config
from host import actions
from security import guard, tool_access
from services import (
    background_tasks,
    frame_check,
    home_data,
    tool_auto_settings,
    tool_auto_update,
    tool_logs,
    tool_switches,
    tool_updates,
    tool_usage,
    tools,
)
from services.service_error import ServiceError

router = APIRouter()


@router.get("/api/tools")
def list_tools(request: Request):
    return tool_access.visible(request, tools.list_tools())  # sans les outils fermés à ce compte


@router.get("/api/icon/{pid}")
def tool_icon(pid: str):
    if pid not in tools.PORTS or config.DEMO:
        raise HTTPException(404)
    if pid not in tools.ICONS_CACHE:
        tools.ICONS_CACHE[pid] = tools.find_icon(pid)
    found = tools.ICONS_CACHE[pid]
    if not found:
        tools.ICONS_CACHE.pop(pid, None)
        raise HTTPException(404)
    return Response(content=found[0], media_type=found[1], headers={"Cache-Control": "max-age=86400"})


TOOL_TASKS = {
    "restart": "Redémarrage de {}",
    "start": "Activation de {}",
    "stop": "Désactivation de {}",
    "update": "Mise à jour de {}",
}


def _tool_task(request, pid, gesture):
    """Un geste sur un outil, par la liste fermée (action « outil »), suivi comme tâche longue. Seulement pour
    qui a accès à cet outil (Accès, menu ••• de sa carte) : sinon, on pourrait arrêter un outil qu'on ne voit pas."""
    tool_access.require(request, pid)
    tool = tools.find_tool(pid)
    args = {"folder": tool["folder"], "gesture": gesture, "address": tools.ADRESSES.get(pid, "")}
    frame_check.forget()  # après un redémarrage ou une mise à jour, l'outil peut répondre autrement
    try:
        actions.build("tool", args)  # refusé tout de suite si le dossier n'est pas celui d'un outil
    except actions.ActionError as error:
        raise HTTPException(400, str(error))
    # une mise à jour peut être remise en arrière (host/scripts/tool_update.sh) : la suite le dit
    after = None
    if gesture == "update":
        after = lambda code, output: tool_auto_update.finished(tool, [], code, output, auto=False)  # noqa: E731
    title = TOOL_TASKS[gesture].format(tool["name"])
    return background_tasks.start_task(title, "tool", args, request.state.name, pid, after=after)


@router.post("/api/tools/{pid}/restart")
def restart_tool(pid: str, request: Request):
    return _tool_task(request, pid, "restart")


@router.post("/api/tools/{pid}/start")
def start_tool(pid: str, request: Request):
    return _tool_task(request, pid, "start")


@router.post("/api/tools/{pid}/stop")
def stop_tool(pid: str, request: Request):
    if pid in tools.SYSTEM_TOOLS:
        raise HTTPException(400, "Cet outil fait partie du système.")
    return _tool_task(request, pid, "stop")


@router.post("/api/tools/{pid}/upgrade")
def update_tool(pid: str, request: Request):
    tool_updates.forget(pid)
    return _tool_task(request, pid, "update")


@router.get("/api/tools-usage")
async def usage_per_tool(request: Request):
    guard.require_admin(request)
    return await asyncio.to_thread(tool_usage.read_usage)


@router.get("/api/tools-versions")
def tool_versions(request: Request):
    guard.require_admin(request)
    return tool_updates.summary()


@router.post("/api/tools-versions/check")
async def check_tool_versions(request: Request):
    guard.require_admin(request)
    if config.DEMO:
        return tool_updates.summary()
    return await asyncio.to_thread(tool_updates.check_all)


@router.get("/api/tools-favorites")
def favorite_tools(request: Request):
    favorites = [{"id": tool} for tool in home_data.read()["favorite_tools"]]
    return {"tools": [item["id"] for item in tool_access.visible(request, favorites)]}


@router.post("/api/tools-favorites")
async def set_favorite_tool(request: Request):
    body = await request.json()
    try:
        favorites = await asyncio.to_thread(home_data.set_favorite_tool, body.get("id"), body.get("favorite") is True)
    except ValueError:
        raise HTTPException(400, "Outil inconnu")
    return {"tools": favorites}


@router.get("/api/tools/{pid}/logs")
def tool_logs_text(pid: str, request: Request, lines: int = 200):
    tool_access.require(request, pid)  # les journaux d'un outil réservé restent à ceux qui y ont accès
    return {"text": tool_logs.logs(pid, max(10, min(lines, 2000)))}


@router.get("/api/tools/{pid}/config")
def tool_config_text(pid: str, request: Request):
    guard.require_super_admin(request)
    return tool_logs.config_parts(pid)


@router.put("/api/tools/{pid}/config")
async def tool_config_save(pid: str, request: Request):
    guard.require_super_admin(request, strong=True)  # le mot de passe, redemandé après 10 min
    body = await request.json()
    compose, env = body.get("compose"), body.get("env")
    result = await asyncio.to_thread(tool_logs.save_config, pid, compose, env, request.state.name)
    return {"result": result}


@router.post("/api/tools/{pid}/config/restore")
def tool_config_restore(pid: str, request: Request):
    guard.require_super_admin(request, strong=True)
    return {"result": tool_logs.restore_config(pid, request.state.name)}


def _settings(pid):
    """Pour tout outil : sa mise à jour automatique ; pour Vaultwarden et Time Machine, leurs réglages simples."""
    tools.find_tool(pid)
    auto = tool_auto_settings.read()
    found = {"kind": "basic", "auto_update": pid not in auto["off"], "auto_global": auto["enabled"]}
    if pid in tool_switches.TOOLS:
        found.update(tool_switches.read(pid))
    return found


@router.get("/api/tools/{pid}/settings")
def tool_settings(pid: str, request: Request):
    guard.require_super_admin(request)
    try:
        return _settings(pid)
    except ValueError as error:
        raise HTTPException(404, str(error))
    except ServiceError as error:
        raise HTTPException(error.status, error.message)


@router.put("/api/tools/{pid}/settings")
async def save_tool_settings(pid: str, request: Request):
    guard.require_super_admin(request)
    body = await request.json()
    try:
        if "auto_update" in body:
            tools.find_tool(pid)
            tool_auto_settings.set_tool(pid, body["auto_update"], request.state.name)
        else:
            tool_switches.save(pid, body, request.state.name)
        return _settings(pid)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except ServiceError as error:
        raise HTTPException(error.status, error.message)


@router.get("/api/tools-auto-update")
def auto_update_state(request: Request):
    return {"enabled": tool_auto_settings.read()["enabled"]}


@router.post("/api/tools-auto-update")
async def set_auto_update(request: Request):
    guard.require_super_admin(request)
    body = await request.json()
    try:
        return {"enabled": tool_auto_settings.set_enabled(body.get("enabled"), request.state.name)["enabled"]}
    except ValueError as error:
        raise HTTPException(400, str(error))
