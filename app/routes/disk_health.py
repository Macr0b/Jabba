"""API de la santé des disques (lecture SMART).

Sommaire :
  GET  /api/disks/health            health_summary
  POST /api/disks/health/enable    enable_health_checks (installe smartmontools : clic d'un super admin)
  POST /api/disks/health/check   check_now
  GET  /api/disks/maintenance        maintenance_summary (TRIM du SSD, fragmentation)
  POST /api/disks/maintenance/trim   enable_trim (super admin)
  POST /api/disks/maintenance/measure measure_fragmentation
  POST /api/disks/maintenance/defragment defragment_disk
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request

import config
from host import actions, commands
from security import guard
from services import activity_log, disk_health, disk_maintenance

router = APIRouter()


@router.get("/api/disks/health")
def health_summary(request: Request):
    guard.require_admin(request)
    return disk_health.summary()


@router.post("/api/disks/health/enable")
async def enable_health_checks(request: Request):
    guard.require_admin(request, "super", strong=True)
    if not config.DEMO and not disk_health.installed():
        code, _, error_output = await asyncio.to_thread(commands.run_action, "install_smartmontools")
        if code != 0:
            raise HTTPException(500, "Installation de smartmontools impossible : " + error_output[-200:])
    activity_log.record("disque", "Surveillance de la santé des disques activée", request.state.nom)
    await asyncio.to_thread(disk_health.check_all)
    return disk_health.summary()


@router.post("/api/disks/health/check")
async def check_now(request: Request):
    guard.require_admin(request)
    if not disk_health.installed():
        raise HTTPException(409, "Active d'abord la surveillance.")
    await asyncio.to_thread(disk_health.check_all)
    return disk_health.summary()


@router.get("/api/disks/maintenance")
async def maintenance_summary(request: Request):
    guard.require_admin(request)
    return await asyncio.to_thread(disk_maintenance.summary)


@router.post("/api/disks/maintenance/trim")
async def enable_trim(request: Request):
    guard.require_admin(request, "super", strong=True)
    if not await asyncio.to_thread(disk_maintenance.enable_trim):
        raise HTTPException(500, "Activation du TRIM impossible.")
    activity_log.record("disque", "TRIM hebdomadaire du SSD activé", request.state.nom)
    return await asyncio.to_thread(disk_maintenance.summary)


@router.post("/api/disks/maintenance/measure")
def measure_fragmentation(request: Request):
    guard.require_admin(request)
    if not disk_maintenance.start_measure():
        raise HTTPException(409, "Une mesure ou une défragmentation est déjà en cours.")
    return {"ok": True}


@router.post("/api/disks/maintenance/defragment")
async def defragment_disk(request: Request):
    guard.require_admin(request, strong=True)
    path = str((await request.json()).get("path", ""))
    known = {disk["path"] for disk in disk_maintenance.summary()["disks"]}
    if path not in known:
        raise HTTPException(400, "Disque inconnu ou pas en ext4 à plateaux.")
    try:
        started = disk_maintenance.start_defragment(path, request.state.nom)
    except actions.ActionError as error:
        raise HTTPException(400, str(error))
    if not started:
        raise HTTPException(409, "Une mesure ou une défragmentation est déjà en cours.")
    activity_log.record("disque", f"Défragmentation de {path} lancée", request.state.nom)
    return {"ok": True}
