"""API de la mémoire d'atelier (outil de l'appli, à activer dans l'Établi).

Sommaire :
  GET    /api/workshop                                  workshop_list (machines ; 404 si l'outil n'est pas activé)
  POST   /api/workshop/machines                         add_machine
  GET    /api/workshop/machines/{id}                    show_machine (journal et rappels)
  PATCH  /api/workshop/machines/{id}                    edit_machine
  DELETE /api/workshop/machines/{id}                    remove_machine
  POST   /api/workshop/machines/{id}/log            add_entry
  PATCH  /api/workshop/machines/{id}/log/{entree}   edit_entry (corriger une note)
  DELETE /api/workshop/machines/{id}/log/{entree}   remove_entry
  POST   /api/workshop/machines/{id}/reminders            add_reminder
  POST   /api/workshop/reminders/{rappel}/done            reminder_done
  DELETE /api/workshop/reminders/{rappel}                 remove_reminder
  GET    /api/workshop/tools                              tools_board (Mes outils : état, prêté ou pas)
  POST   /api/workshop/tools/{machine|item}/{id}/condition set_tool_condition {condition}
  GET    /api/workshop/prices                             price_list (veille des prix : chaque lien fournisseur)
  POST   /api/workshop/prices/{article}/check             price_check_now (relire ses liens maintenant)
  interne : _ready, _run
"""

from fastapi import APIRouter, HTTPException, Request

from security import tool_access
from services import activity_log, price_watch, workshop, workshop_tools

router = APIRouter()


def _ready(request):
    tool_access.require(request, "atelier")
    if not workshop.is_enabled():
        raise HTTPException(404, "La mémoire d'atelier n'est pas activée (Établi).")


def _run(action, *args):
    try:
        return action(*args)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except KeyError as error:
        raise HTTPException(404, f"Introuvable : {error.args[0]}.")


@router.get("/api/workshop")
def workshop_list(request: Request):
    _ready(request)
    return {"machines": workshop.machines(), "types": workshop.ENTRY_TYPES}


@router.post("/api/workshop/machines")
async def add_machine(request: Request):
    _ready(request)
    item = _run(workshop.add_machine, await request.json(), request.state.name)
    activity_log.record("workshop", f"Machine ajoutée : {item['name']}", request.state.name)
    return item


@router.get("/api/workshop/machines/{machine_id}")
def show_machine(machine_id: str, request: Request):
    _ready(request)
    return _run(workshop.machine, machine_id)


@router.patch("/api/workshop/machines/{machine_id}")
async def edit_machine(machine_id: str, request: Request):
    _ready(request)
    return _run(workshop.update_machine, machine_id, await request.json())


@router.delete("/api/workshop/machines/{machine_id}")
def remove_machine(machine_id: str, request: Request):
    _ready(request)
    name = _run(workshop.machine, machine_id)["name"]
    _run(workshop.delete_machine, machine_id)
    activity_log.record("workshop", f"Machine retirée : {name}", request.state.name)
    return {"ok": True}


@router.post("/api/workshop/machines/{machine_id}/log")
async def add_entry(machine_id: str, request: Request):
    _ready(request)
    return _run(workshop.add_entry, machine_id, await request.json(), request.state.name)


@router.patch("/api/workshop/machines/{machine_id}/log/{entry_id}")
async def edit_entry(machine_id: str, entry_id: str, request: Request):
    _ready(request)
    return _run(workshop.update_entry, machine_id, entry_id, await request.json())


@router.delete("/api/workshop/machines/{machine_id}/log/{entry_id}")
def remove_entry(machine_id: str, entry_id: str, request: Request):
    _ready(request)
    _run(workshop.delete_entry, machine_id, entry_id)
    return {"ok": True}


@router.post("/api/workshop/machines/{machine_id}/reminders")
async def add_reminder(machine_id: str, request: Request):
    _ready(request)
    return _run(workshop.add_reminder, machine_id, await request.json())


@router.post("/api/workshop/reminders/{reminder_id}/done")
def reminder_done(reminder_id: str, request: Request):
    _ready(request)
    return _run(workshop.reminder_done, reminder_id, request.state.name)


@router.delete("/api/workshop/reminders/{reminder_id}")
def remove_reminder(reminder_id: str, request: Request):
    _ready(request)
    _run(workshop.delete_reminder, reminder_id)
    return {"ok": True}


@router.get("/api/workshop/tools")
def tools_board(request: Request):
    _ready(request)
    return workshop_tools.board()


@router.post("/api/workshop/tools/{kind}/{tool_id}/condition")
async def set_tool_condition(kind: str, tool_id: str, request: Request):
    _ready(request)
    body = await request.json()
    _run(workshop_tools.set_condition, kind, tool_id, body.get("condition"))
    return workshop_tools.board()


@router.get("/api/workshop/prices")
def price_list(request: Request):
    _ready(request)
    return price_watch.summary()


@router.post("/api/workshop/prices/{item_id}/check")
def price_check_now(item_id: str, request: Request):
    _ready(request)  # route « def » : la lecture des pages se fait hors de la boucle du serveur
    return _run(price_watch.check_item, item_id)
