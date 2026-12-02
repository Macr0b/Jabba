"""API des Tâches : ce qui revient à la maison et à l'atelier, qui l'a fait, à qui le tour.

Sommaire :
  GET    /api/chores                    chore_list (tâches, pièces, qui a fait quoi, comptes)
  POST   /api/chores                    add_chore ({name, zone, every_days, mode, people, due, note})
  POST   /api/chores/starter            starter (la liste de départ)
  PATCH  /api/chores/{id}               edit_chore
  DELETE /api/chores/{id}               remove_chore
  POST   /api/chores/{id}/done          chore_done (c'est fait, par ce compte)
  POST   /api/chores/{id}/undo          chore_undo (annuler le dernier « fait »)
  interne : _ready, _run, _body, _people
"""

from fastapi import APIRouter, HTTPException, Request

from security import accounts, guard, tool_access
from services import chores

router = APIRouter()


def _ready(request):
    session = tool_access.require(request, "taches")
    if not chores.is_enabled():
        raise HTTPException(404, "Les tâches ne sont pas activées (Établi).")
    return session


def _run(action, *args):
    try:
        return action(*args)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except KeyError as error:
        raise HTTPException(404, f"Introuvable : {error.args[0]}.")


async def _body(request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête illisible.")
    return body


def _people():
    """Les comptes de Jabba (et celui du serveur) : identifiant → nom affiché."""
    people = {guard.hostname(): guard.hostname()}
    for account in accounts.list_accounts()["accounts"]:
        people[account["username"]] = account.get("name") or account["username"]
    return people


@router.get("/api/chores")
def chore_list(request: Request):
    session = _ready(request)
    return {**chores.overview(_people()), "me": session.get("username")}


@router.post("/api/chores")
async def add_chore(request: Request):
    session = _ready(request)
    return _run(chores.add, await _body(request), session.get("username"))


@router.post("/api/chores/starter")
def starter(request: Request):
    session = _ready(request)
    return _run(chores.add_starter, session.get("username"))


@router.patch("/api/chores/{task_id}")
async def edit_chore(task_id: str, request: Request):
    _ready(request)
    return _run(chores.update, task_id, await _body(request))


@router.delete("/api/chores/{task_id}")
def remove_chore(task_id: str, request: Request):
    _ready(request)
    _run(chores.delete, task_id)
    return {"ok": True}


@router.post("/api/chores/{task_id}/done")
def chore_done(task_id: str, request: Request):
    session = _ready(request)
    return _run(chores.done, task_id, session.get("username"))


@router.post("/api/chores/{task_id}/undo")
def chore_undo(task_id: str, request: Request):
    _ready(request)
    return _run(chores.undo, task_id)
