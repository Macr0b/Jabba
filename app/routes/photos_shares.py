"""API de Photos › Albums partagés : un dossier de Photos donné à voir (ou à compléter) à un groupe de Nextcloud.

Sommaire :
  GET  /api/photos/albums               photo_albums (les albums partagés, les façons de partager)
  POST /api/photos/albums               share_photo_album ({album, group, mode} ; mot de passe redemandé)
  POST /api/photos/albums/{pair}/stop   stop_photo_album
  POST /api/photos/links                share_photo_link ({album, days, password} : un lien public qui expire)
  POST /api/photos/links/{id}/stop      stop_photo_link
  interne : _ready, _ocs, _guarded
"""

from fastapi import APIRouter, HTTPException, Request

import config
from host import commands
from routes.photos import _ready
from routes.tool_helpers import json_body as _body
from security import guard
from services import (
    activity_log,
    domain_access,
    nextcloud_accounts,
    nextcloud_shares,
    photos,
    photos_links,
    photos_shares,
)

router = APIRouter()


def _ocs(method, url_path, data):
    return nextcloud_shares.nextcloud_ocs(method, url_path, data)


def _guarded(function, *args):
    """Lit l'état des comptes Nextcloud, fait le partage, l'écrit ; une erreur devient un 400 lisible."""
    if config.DEMO and not commands.DEMO_OCC:
        raise HTTPException(409, "Nextcloud absent (démo).")
    state = nextcloud_accounts.read()
    try:
        result = function(commands.occ, _ocs, state, *args)
    except (ValueError, nextcloud_accounts.CloudError) as error:
        raise HTTPException(400, str(error))
    nextcloud_accounts.write(state)
    return result


@router.get("/api/photos/albums")
def photo_albums(request: Request):
    _ready(request)
    state = nextcloud_accounts.read()
    return {
        "albums": photos_shares.albums(state, photos.root_path()),
        "modes": photos_shares.MODES,
        "links": photos_links.links(state),
        "days": photos_links.DAYS,
        "public": domain_access.read()["active"],  # sans domaine, un lien ne sert qu'aux appareils de Tailscale
    }


@router.post("/api/photos/albums")
async def share_photo_album(request: Request):
    _ready(request)
    guard.require_admin(request, strong=True)
    body = await _body(request)
    album, group, mode = str(body.get("album") or ""), str(body.get("group") or ""), str(body.get("mode") or "")
    shared = _guarded(photos_shares.share_album, album, group, mode)
    activity_log.record(
        "cloud",
        f"Album partagé : {album} avec {nextcloud_accounts.describe_group(group)}"
        f" ({photos_shares.MODES[mode].lower()})",
        request.state.name,
    )
    return shared


@router.post("/api/photos/albums/{pair}/stop")
def stop_photo_album(pair: str, request: Request):
    _ready(request)
    album = _guarded(photos_shares.stop_album, pair)
    activity_log.record("cloud", f"Partage de l'album arrêté : {album}", request.state.name)
    return {"ok": True}


@router.post("/api/photos/links")
async def share_photo_link(request: Request):
    _ready(request)
    guard.require_admin(request, strong=True)
    body = await _body(request)
    album, days = str(body.get("album") or ""), body.get("days")
    link = _guarded(photos_links.create_link, album, days, bool(body.get("password")))
    activity_log.record("cloud", f"Lien public vers l'album {album} ({days} jours)", request.state.name)
    return link


@router.post("/api/photos/links/{link_id}/stop")
def stop_photo_link(link_id: str, request: Request):
    _ready(request)
    album = _guarded(photos_links.stop_link, link_id)
    activity_log.record("cloud", f"Lien public vers l'album {album} arrêté", request.state.name)
    return {"ok": True}
