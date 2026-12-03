"""API des liens d'invitation (Admins de Jabba › Inviter quelqu'un) et de la page d'arrivée de l'invité.

Sommaire :
  GET    /api/invitations              list_invitations (en attente)
  POST   /api/invitations              create_invitation ({rank, label}) : liens Jabba et Tailscale, une fois
  DELETE /api/invitations/{iid}        cancel_invitation
  GET    /api/invitation?code=…        invitation_info (public : qui invite, jusqu'à quand)
  POST   /api/invitation               accept_invitation ({code, username, name, password}) : compte créé, connecté
  interne : _refusal
"""

from fastapi import APIRouter, HTTPException, Request

from routes.admin_session import open_admin_session
from security import accounts, guard, invitations
from services import activity_log, notifications, tailscale_share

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
    return {"link": link, "exp": made["exp"], "tailscale": tailscale_share.share_link()}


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
