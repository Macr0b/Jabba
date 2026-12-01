"""API des outils en option de l'Établi et de la mémoire du serveur.

Sommaire :
  GET  /api/workbench/catalog            optional_catalog (outils en option + mémoire)
  POST /api/workbench/{outil}/install    install_optional (super admin ; rien à taper)
  POST /api/workbench/{outil}/remove      remove_optional (super admin ; données gardées)
  POST /api/workbench/{outil}/remove-leftover remove_leftover (super admin ; un outil retiré du catalogue, en entier)
  GET  /api/workbench/{outil}/credentials tool_login (super admin qui vient de redonner son mot de passe ; le compte créé par Jabba, ou noté par toi)
  PUT  /api/workbench/{outil}/credentials save_tool_login (super admin ; noter l'identifiant et le mot de passe)
  DELETE /api/workbench/{outil}/credentials forget_tool_login (super admin)
  GET  /api/arrangement/{ecran}           cards_order (admin) : l'ordre et les cartes masquées (« Ranger »)
  PUT  /api/arrangement/{ecran}           save_cards_order (admin)
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request

from host import actions
from security import guard
from services import activity_log, card_order, optional_tools, tool_credentials, tool_usage, tools

router = APIRouter()


@router.get("/api/workbench/catalog")
async def optional_catalog(request: Request):
    guard.require_admin(request)
    installed = {tool["id"] for tool in await asyncio.to_thread(tools.list_tools)}
    usage = await asyncio.to_thread(tool_usage.read_usage)
    return {
        "tools": optional_tools.catalog(installed),
        "memory": await asyncio.to_thread(optional_tools.memory_budget, usage),
    }


@router.post("/api/workbench/{tool}/install")
async def install_optional(tool: str, request: Request):
    guard.require_super_admin(request)
    try:
        return optional_tools.install(tool, request.state.name)
    except actions.ActionError as error:
        raise HTTPException(400, str(error))


@router.post("/api/workbench/{tool}/remove")
async def remove_optional(tool: str, request: Request):
    guard.require_super_admin(request)
    try:
        return optional_tools.remove(tool, request.state.name)
    except actions.ActionError as error:
        raise HTTPException(400, str(error))


@router.post("/api/workbench/{tool}/remove-leftover")
async def remove_leftover(tool: str, request: Request):
    guard.require_super_admin(request)
    try:
        return optional_tools.remove_leftover(tool, request.state.name)
    except actions.ActionError as error:
        raise HTTPException(400, str(error))


@router.get("/api/workbench/{tool}/credentials")
def tool_login(tool: str, request: Request):
    guard.require_super_admin(
        request, strong=True
    )  # un code ne s'affiche qu'après le mot de passe, redemandé après 10 min
    login = tool_credentials.read(tool)
    if not login:
        if tool_credentials.created_by_jabba(tool):
            raise HTTPException(
                404,
                "Pas de compte créé par Jabba : l'outil a été installé avant que Jabba s'en charge, avec le mot de passe choisi à ce moment-là.",
            )
        raise HTTPException(404, "Rien de noté pour l'instant.")
    activity_log.record("tool", f"Identifiants de {tool} affichés", request.state.name)
    return login


@router.put("/api/workbench/{tool}/credentials")
async def save_tool_login(tool: str, request: Request):
    guard.require_super_admin(request)
    body = await request.json()
    try:
        tool_credentials.save(tool, body.get("username"), body.get("password"))
    except ValueError as error:
        raise HTTPException(400, str(error))
    activity_log.record("tool", f"Identifiants de {tool} notés dans Jabba", request.state.name)
    return tool_credentials.read(tool)


@router.delete("/api/workbench/{tool}/credentials")
def forget_tool_login(tool: str, request: Request):
    guard.require_super_admin(request)
    try:
        tool_credentials.forget(tool)
    except ValueError as error:
        raise HTTPException(400, str(error))
    activity_log.record("tool", f"Identifiants de {tool} oubliés par Jabba", request.state.name)
    return {"ok": True}


@router.get("/api/arrangement/{screen}")
def cards_order(screen: str, request: Request):
    guard.require_admin(request)
    try:
        return card_order.read(screen)
    except ValueError as error:
        raise HTTPException(404, str(error))


@router.put("/api/arrangement/{screen}")
async def save_cards_order(screen: str, request: Request):
    guard.require_admin(request)
    body = await request.json()
    try:
        return card_order.save(screen, body.get("order"), body.get("hidden_items"))
    except ValueError as error:
        raise HTTPException(400, str(error))
