"""Appli Jabba : point d'entrée du serveur web.

Tourne sur le serveur (réseau de l'hôte, 127.0.0.1:8090) et n'est joignable que par
Tailscale (tailscale serve). Ce fichier ne fait que brancher les morceaux :

  1. l'application et son contrôle d'accès (security/guard.py) ;
  2. les routes de l'API, une partie par fichier dans routes/ ;
  3. le démarrage (journal de version, invités, surveillance en fond : watchers.py) ;
  4. l'interface (fichiers de static/), servie en dernier.

Sommaire :
  note_installed_version  : note au Journal chaque nouvelle version installée (une fois)
  lifespan                : au démarrage : version, état des invités, puis la surveillance en fond
  service_error           : change une ServiceError des services en réponse {"detail": …} avec son code
  service_worker          : le service worker, jamais gardé en cache (les mises à jour arrivent tout de suite)
  invitation_page         : la page d'arrivée d'un invité (/invitation), à part de l'appli
  tool_app_manifest, tool_app_page : Papiers, Vidéothèque… installés comme des applis à part (/appli/<outil>)
  page                    : la page de l'appli pour toute adresse hors API
"""

import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from interface_files import APPS, Compressed, InterfaceFiles, app_manifest, app_page, index_page

import config
import watchers
from routes import (
    accounts,
    ad_blocker,
    admin_session,
    alerts,
    antivirus,
    app_update,
    backups,
    bay_leds,
    chores,
    cloud,
    cloud_teams,
    data_lock,
    disk_health,
    disks,
    domain_access,
    expenses,
    files,
    files_batch,
    files_viewer,
    find,
    guests_admin,
    heartbeat,
    heavy_hours,
    invitations,
    my_codes,
    optional_tools,
    page_watch,
    papers,
    papers_share,
    papers_sign,
    photos,
    photos_print,
    photos_shares,
    player,
    public_mode,
    raid,
    second_factor,
    server_move,
    servers,
    shares,
    shopping,
    system,
    tool_addresses,
    tool_folders,
    tools,
    trash,
    video_library,
    workshop,
    workshop_stock,
)
from routes import guests as guest_pages
from security import guard
from services import activity_log, guests
from services.service_error import ServiceError
from version import VERSION


# ---------------------------------------------------------------- démarrage
def note_installed_version():
    """Note au Journal chaque nouvelle version installée (une fois)."""
    version_file = os.path.join(os.path.dirname(activity_log.LOG_FILE), "version.txt")
    try:
        previous = open(version_file).read().strip()
    except OSError:
        previous = None
    if previous == VERSION:
        return
    activity_log.record("app", f"Appli Jabba {VERSION} installée" + (f" (avant : {previous})" if previous else ""))
    try:
        os.makedirs(os.path.dirname(version_file), exist_ok=True)
        open(version_file, "w").write(VERSION)
    except OSError:
        pass


@asynccontextmanager
async def lifespan(_app):
    """Au démarrage : version, état des invités, puis la surveillance en fond."""
    note_installed_version()
    try:
        guests.prepare_state()
        guests.update(lambda state: state.update(server=guard.hostname()))
    except OSError as error:
        print("invités :", error, flush=True)
    threading.Thread(target=watchers.watch_forever, daemon=True, name="surveillance").start()
    yield


# ---------------------------------------------------------------- application
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.middleware("http")(guard.guard)
app.add_middleware(Compressed)  # l'interface envoyée compressée (pas l'API)


@app.exception_handler(ServiceError)
async def service_error(_request, error):
    """Change une ServiceError des services en réponse {"detail": …} avec son code."""
    return JSONResponse({"detail": error.message}, status_code=error.status)


# Pages invités : ouvertes tant qu'on n'est pas connecté en admin.
app.include_router(guest_pages.router)
for module in (
    antivirus,
    domain_access,
    tool_addresses,
    tool_folders,
    data_lock,
    my_codes,
    admin_session,
    accounts,
    system,
    tools,
    files,
    files_batch,
    files_viewer,
    optional_tools,
    trash,
    video_library,
    shopping,
    chores,
    expenses,
    papers_share,  # avant papers : /api/papers/people n'est pas un document
    papers_sign,  # avant papers : /api/papers/signature n'est pas un document
    papers,
    page_watch,
    photos_print,
    photos_shares,
    photos,
    workshop,
    workshop_stock,
    disks,
    disk_health,
    raid,
    bay_leds,
    player,
    alerts,
    cloud,
    cloud_teams,
    backups,
    heavy_hours,
    app_update,
    guests_admin,
    shares,
    second_factor,
    public_mode,
    ad_blocker,
    server_move,
    servers,
    heartbeat,
    invitations,
    find,
):
    app.include_router(module.router)


# ---------------------------------------------------------------- interface (toujours en dernier)
@app.get("/sw.js")
def service_worker():
    return FileResponse(
        os.path.join(config.STATIC_DIR, "sw.js"),
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


app.mount("/static", InterfaceFiles(directory=config.STATIC_DIR), name="static")


@app.get("/invitation")
def invitation_page():
    """La page d'arrivée d'un invité : à part de l'appli (il n'a pas encore de compte)."""
    return FileResponse(os.path.join(config.STATIC_DIR, "invitation.html"), headers={"Cache-Control": "no-cache"})


@app.get("/appli/{name}/manifest.webmanifest")
def tool_app_manifest(name: str):
    if name not in APPS:
        raise HTTPException(404)
    return app_manifest(name)


@app.get("/appli/{name}")
def tool_app_page(name: str):
    """Papiers, Vidéothèque… comme des applis à part sur l'écran d'accueil (interface_files.APPS)."""
    if name not in APPS:
        raise HTTPException(404)
    return app_page(config.STATIC_DIR, name)


@app.get("/")
@app.get("/{rest:path}")
def page(rest: str = ""):
    if rest.startswith("api/"):
        raise HTTPException(404)
    return index_page(config.STATIC_DIR)
