"""API de mise à jour de l'appli (versions publiées et signées sur GitHub).

Sommaire :
  GET  /api/app/update        update_info (version installée, dernière version publiée)
  GET  /api/app/versions   version_history (ce qui a changé à chaque version)
  POST /api/app/update        install_update
  GET  /api/app/update/status   update_progress
"""

import json
import os
import time

from fastapi import APIRouter, HTTPException, Request

import config
from host import actions, commands
from security import guard
from services import activity_log, app_update
from version import VERSION

router = APIRouter()
# La démo propose toujours la version d'après (la mineure suivante), jamais une plus ancienne.
DEMO_NEXT = f"{VERSION.split('.')[0]}.{int(VERSION.split('.')[1]) + 1}.0"


@router.get("/api/app/update")
def update_info(check: int = 0):
    if config.DEMO:
        return {
            "current": VERSION,
            "repository": "exemple/jabba",
            "ready": True,
            "latest": {
                "version": DEMO_NEXT,
                "tag": "v" + DEMO_NEXT,
                "notes": "- Correctifs\n- Aperçus plus rapides",
                "date": "2026-11-20T10:00:00Z",
            },
            "available": True,
        }
    folder = app_update.app_folder()
    ready = bool(config.REPOSITORY and folder and commands.run_action("app_ready", folder=folder)[0] == 0)
    latest = app_update.latest_release(config.REPOSITORY, force=bool(check)) if config.REPOSITORY else None
    return {
        "current": VERSION,
        "repository": config.REPOSITORY or None,
        "ready": ready,
        "latest": latest,
        "available": bool(latest and app_update.is_newer(VERSION, latest["version"])),
    }


@router.get("/api/app/versions")
def version_history():
    """Historique des versions de l'appli : ce qui a changé à chaque mise à jour."""
    try:
        with open(os.path.join(config.APP_DIR, "versions.json")) as file:
            return json.load(file)
    except (OSError, ValueError):
        return []


@router.post("/api/app/update")
def install_update(request: Request):
    guard.require_admin(request, strong=True)
    if config.DEMO:
        return {"ok": True}
    latest = app_update.latest_release(config.REPOSITORY, force=True)
    folder = app_update.app_folder()
    if not (latest and folder and app_update.is_newer(VERSION, latest["version"])):
        raise HTTPException(409, "Pas de nouvelle version à installer.")
    key = app_update.publication_key()
    if not key:
        raise HTTPException(
            409,
            "Cette appli n'a pas de clé de publication (cle_publication.pub) : impossible de vérifier une nouvelle version.",
        )
    activity_log.record("app", f"Mise à jour de l'appli vers {latest['version']} lancée", request.state.name)
    # Lancée par le serveur lui-même : elle continue pendant que l'appli redémarre.
    unit = f"jabba-maj-{int(time.time())}"
    try:
        code, _, error_output = commands.run_action("install_app", folder=folder, tag=latest["tag"], unit=unit)
    except actions.ActionError as error:
        raise HTTPException(409, str(error))
    if code != 0:
        raise HTTPException(500, "Lancement impossible : " + error_output[:200])
    app_update.CURRENT_UPDATE.update(unit=unit, version=latest["version"], start=time.time(), reported=False)
    return {"ok": True, "version": latest["version"]}


@router.get("/api/app/update/status")
def update_progress(request: Request):
    guard.require_admin(request)
    if config.DEMO:
        if os.environ.get("JABBA_DEMO_MAJ", "running") == "running":
            seconds = int(time.time()) % 60
            return {
                "status": "running",
                "version": DEMO_NEXT,
                "since": seconds,
                **app_update.update_progress(
                    [f"#9 [jabba {1 + seconds // 10}/6] RUN pip install"] if seconds > 5 else []
                ),
            }
        return {
            "status": os.environ.get("JABBA_DEMO_MAJ"),
            "version": DEMO_NEXT,
            "detail": [
                "erreur : droits insuffisants pour ajouter un objet à la base de données .git/objects du dépôt",
                "fatal : failed to write object",
            ],
        }
    return app_update.update_state()
