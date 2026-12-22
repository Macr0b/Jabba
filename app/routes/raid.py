"""API des miroirs de disques (Disques › Miroir), réservée au super admin : remplacer un disque touche aux données.

Sommaire :
  GET  /api/raid                     raid_state  (les miroirs, la vérification du mois, les disques libres, les baies,
                                                 la proposition de passer en RAID 6)
  POST /api/raid/{array}/add         add_disk    ({device}) : le disque neuf rejoint le miroir
  POST /api/raid/{array}/retire      retire      ({partition}) : retirer un disque qui faiblit
  POST /api/raid/{array}/raid6       to_raid6    : passer en RAID 6 avec les deux disques libres (mot de passe redemandé)
"""

from fastapi import APIRouter, Request

from routes.tool_helpers import json_body as _body
from security import guard
from services import bay_leds, raid, raid_grow, raid_watch

router = APIRouter()


@router.get("/api/raid")
def raid_state(request: Request):
    guard.require_admin(request)
    arrays = raid.arrays(fresh=True)
    candidates = raid.replacement_candidates() if arrays else []
    return {
        "arrays": [{**array, "check": raid_watch.check_state(array["name"])} for array in arrays],
        "candidates": candidates,
        "bays": bay_leds.bay_of_disks() if arrays else {},
        "raid6": raid_grow.offer(arrays, candidates),
    }


@router.post("/api/raid/{array}/add")
async def add_disk(array: str, request: Request):
    guard.require_super_admin(request)
    device = str((await _body(request)).get("device") or "")
    return raid.add_disk(array, device, request.state.name)


@router.post("/api/raid/{array}/retire")
async def retire(array: str, request: Request):
    guard.require_super_admin(request)
    partition = str((await _body(request)).get("partition") or "")
    return raid.retire(array, partition, request.state.name)


@router.post("/api/raid/{array}/raid6")
def to_raid6(array: str, request: Request):
    guard.require_super_admin(request, strong=True)
    return raid_grow.start(array, request.state.name)
