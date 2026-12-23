"""API du disque de données chiffré (Disques › Chiffrement, et l'Accueil quand il est fermé).

Sommaire :
  GET    /api/data-lock            data_state   (chiffré ? fermé ? chiffrable ? avancement)
  POST   /api/data-lock/unlock     unlock       ({phrase}) : rouvre le disque, relance les outils
  POST   /api/data-lock/encrypt    encrypt      ({phrase, confirm}) : lance le chiffrement (des heures, super admin)
"""

from fastapi import APIRouter, HTTPException, Request

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import guard
from services import data_lock

router = APIRouter()


@router.get("/api/data-lock")
def data_state(request: Request):
    session = guard.require_admin(request)
    found = data_lock.state()
    if session["rank"] != "super" and found["can_encrypt"]:
        # Chiffrer touche tout le serveur (une phrase perdue = des données perdues) : c'est l'affaire du super admin.
        found.update(can_encrypt=False, reason="Seul un super admin peut le chiffrer.")
    return found


@router.post("/api/data-lock/unlock")
async def unlock(request: Request):
    guard.require_admin(request)
    phrase = (await _body(request)).get("phrase")
    return _run(data_lock.unlock, str(phrase or ""), request.state.name)


@router.post("/api/data-lock/encrypt")
async def encrypt(request: Request):
    guard.require_super_admin(request, strong=True)
    body = await _body(request)
    phrase = str(body.get("phrase") or "")
    if body.get("confirm") != phrase:
        raise HTTPException(400, "Les deux phrases ne sont pas les mêmes.")
    if len(phrase) < 8:
        raise HTTPException(400, "8 caractères au moins.")
    return _run(data_lock.encrypt, phrase, request.state.name)
