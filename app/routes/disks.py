"""API des disques branchés au serveur : liste, lecture seule ou écriture, éjection.

Sommaire :
  GET  /api/disks                 list_disks
  POST /api/disks/{nom}/mode      set_disk_mode
  POST /api/disks/{nom}/sleep    set_disk_sleep ({on} : essai d'arrêt, puis arrêt quand il ne sert pas)
  POST /api/disks/{nom}/eject   eject_disk
  POST /api/disks/{nom}/forget   forget_disk
  POST /api/disks/resume       resume_disk
"""

import re
import threading
import time

from fastapi import APIRouter, HTTPException, Request

import config
from host import actions, commands
from security import guard
from services import activity_log, auto_disks, disk_inventory, disk_sleep, files_source

router = APIRouter()


# ---------------------------------------------------------------- disques
@router.get("/api/disks")
def list_disks():
    return disk_inventory.list_disks()


@router.post("/api/disks/{name}/mode")
async def set_disk_mode(name: str, request: Request):
    guard.require_admin(request)
    path = files_source.disk_path(name)
    writable = bool((await request.json()).get("writable"))
    if config.DEMO:
        return {"ok": True, "writable": writable}
    try:
        code, _, error_output = commands.run_action("disk_mode", path=path, writable=writable)
    except actions.ActionError as error:
        raise HTTPException(400, str(error))
    if code == 4:
        raise HTTPException(404, "Ce disque n'est pas déclaré sur le serveur.")
    if code != 0:
        raise HTTPException(500, "Impossible d'enregistrer le réglage : " + error_output[:200])
    # Même réglage côté Nextcloud, qui relit aussi le disque : il garde en mémoire les droits de
    # chaque fichier, et refuserait sinon de supprimer ou de renommer (« lecture seule ? »).
    threading.Thread(target=files_source.rescan_in_nextcloud, args=(path,), daemon=True).start()
    activity_log.record("disk", f"{name} : {'écriture autorisée' if writable else 'lecture seule'}", request.state.name)
    return {"ok": True, "writable": writable}


@router.post("/api/disks/{name}/sleep")
async def set_disk_sleep(name: str, request: Request):
    guard.require_admin(request)
    files_source.disk_path(name)  # disque connu, sinon 404
    if not (await request.json()).get("on"):
        disk_sleep.stop(name, request.state.name)
        return {"sleeps": False}
    try:
        disk_sleep.try_sleep(name, request.state.name)
    except ValueError as error:
        raise HTTPException(409, str(error))
    return {"sleeps": True}


@router.post("/api/disks/{name}/eject")
def eject_disk(name: str, request: Request):
    path = files_source.disk_path(name)
    if config.DEMO:
        files_source.EJECTED[name] = time.time()
        return {"ok": True}
    code, _, error_output = commands.run_action("eject", path=path)
    if code != 0 and "not mounted" not in error_output:
        raise HTTPException(
            409,
            "Le disque est en cours d'utilisation (lecture d'un film, copie…). Arrête ce qui l'utilise et réessaie.",
        )
    files_source.EJECTED[name] = time.time()
    activity_log.record("disk", f"{name} éjecté", request.state.name)
    return {"ok": True}


@router.post("/api/disks/{name}/forget")
def forget_disk(name: str, request: Request):
    guard.require_admin(request, strong=True)
    if config.DEMO:
        return {"ok": True}
    try:
        disk = auto_disks.forget(name)
    except KeyError:
        raise HTTPException(404, "Seuls les disques ajoutés automatiquement peuvent être oubliés ici.")
    except (RuntimeError, actions.ActionError) as error:
        raise HTTPException(500, "Le serveur n'a pas pu oublier ce disque : " + str(error)[:200])
    activity_log.record("disk", f"{disk['name']} oublié : il ne sera plus ajouté tout seul", request.state.name)
    return {"ok": True}


@router.post("/api/disks/resume")
async def resume_disk(request: Request):
    guard.require_admin(request)
    disk_uuid = str((await request.json()).get("uuid", ""))
    if not re.fullmatch(r"[\w-]{4,64}", disk_uuid):
        raise HTTPException(400, "Disque invalide")
    if not config.DEMO:
        auto_disks.resume(disk_uuid)
        threading.Thread(target=auto_disks.scan_disks, daemon=True).start()
    activity_log.record("disk", "Disque remis en ajout automatique", request.state.name)
    return {"ok": True}
