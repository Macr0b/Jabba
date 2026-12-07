"""API des liens d'invitation (Admins de Jabba › Inviter quelqu'un) et de la page d'arrivée de l'invité.

Sommaire :
  GET    /api/invitations              list_invitations (en attente)
  POST   /api/invitations              create_invitation ({rank, label, tools}) : liens Jabba et Tailscale (serveur
                                       et outils choisis), une fois
  GET    /api/invitations/tools        shareable_tools (les outils qu'on peut ouvrir aussi à la personne)
  DELETE /api/invitations/{iid}        cancel_invitation
  GET    /api/invitation?code=…        invitation_info (public : qui invite, jusqu'à quand)
  POST   /api/invitation               accept_invitation ({code, username, name, password}) : compte créé, connecté
  interne : _refusal, _installed
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request

from routes.admin_session import open_admin_session
from security import accounts, guard, invitations
from services import activity_log, notifications, tailscale_share
from services import tools as tools_service

router = APIRouter()


def _refusal(action):
    try:
        return action()
    except accounts.Refusal as refusal:
        raise HTTPException(refusal.code, refusal.message)


@router.get("/api/invitations")
def list_invitations(request: Request):
    guard.require_admin_space(request)
    return {"invitations": invitations.pending()}


@router.post("/api/invitations")
async def create_invitation(request: Request):
    session = guard.require_admin_space(request)
    body = await request.json()
    rank = body.get("rank") or "admin"
    made = _refusal(lambda: invitations.create(rank, body.get("label"), session["username"], session["rank"]))
    link = str(request.base_url).rstrip("/") + "/invitation?code=" + made["code"]
    activity_log.record(
        "admin",
        f"Invitation créée ({'super admin' if rank == 'super' else 'admin'}"
        + (f", pour {body.get('label')}" if body.get("label") else "")
        + f"), par {session['username']}",
        request.state.name,
    )
    installed = await asyncio.to_thread(_installed)
    tools = await asyncio.to_thread(tailscale_share.tool_links, body.get("tools"), installed)
    return {"link": link, "exp": made["exp"], "tailscale": tailscale_share.share_link(), "tools": tools}


@router.get("/api/invitations/tools")
async def shareable_tools(request: Request):
    """Les outils à ouvrir aussi à la personne invitée (ceux qui ont leur propre adresse Tailscale)."""
    guard.require_admin_space(request)
    return {"tools": tailscale_share.shareable_tools(await asyncio.to_thread(_installed))}


def _installed():
    return {tool["id"] for tool in tools_service.list_tools()}


@router.delete("/api/invitations/{iid}")
def cancel_invitation(iid: str, request: Request):
    session = guard.require_admin_space(request)
    _refusal(lambda: invitations.cancel(iid))
    activity_log.record("admin", f"Invitation annulée, par {session['username']}", request.state.name)
    return {"ok": True}


@router.get("/api/invitation")
def invitation_info(code: str = ""):
    found = invitations.describe(code)
    if not found:
        raise HTTPException(410, "Ce lien d'invitation n'est plus valable : demande-en un nouveau.")
    return found


@router.post("/api/invitation")
async def accept_invitation(request: Request):
    body = await request.json()
    account, entry = _refusal(
        lambda: invitations.redeem(
            body.get("code"),
            body.get("username"),
            body.get("name"),
            str(body.get("password") or ""),
            getattr(request.state, "user", None),
            guard.server_identifiers(),
        )
    )
    activity_log.record(
        "admin", f"Compte créé par invitation : {account['username']} (invité par {entry['by']})", request.state.name
    )
    notifications.send(
        "accounts",
        "Invitation acceptée",
        f"{account['name']} ({account['username']}) a créé son compte.",
        "/#/utilisateurs",
        family="admin",
        recipients=guard.super_admin_logins(),
        log=False,
    )
    guard.allowed_logins(fresh=True)  # son compte Tailscale ouvre l'appli tout de suite
    return open_admin_session(request, accounts.find(account["username"]))
