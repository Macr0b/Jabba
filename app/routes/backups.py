"""API des sauvegardes (restic, sur un disque branché au serveur).

Sommaire :
  GET  /api/backups              backup_state
  POST /api/backups/enable      enable_backups
  POST /api/backups/settings     backup_settings
  POST /api/backups/launch       start_backup
  POST /api/backups/drill        start_drill (l'exercice de restauration, maintenant)
  GET  /api/backups/history   backup_history
  GET  /api/backups/browse    browse_backup
  POST /api/backups/restore    restore_from_backup
  POST /api/backups/passphrase       show_passphrase
"""

import re

from fastapi import APIRouter, HTTPException, Request

import config
from host import commands
from security import guard
from services import activity_log, backup_drill, backups, files_source, notifications

router = APIRouter()


@router.get("/api/backups")
def backup_state(request: Request):
    guard.require_admin(request)
    settings = backups.follow_backup()
    running = backups.is_running(settings)
    disks = [{"name": name, "path": disk_path} for name, disk_path in sorted(files_source.known_disks().items())]
    return {
        "active": settings["active"],
        "ready": bool(settings["path"] and backups.passphrase()),
        "disk": settings["disk"],
        "path": settings["path"],
        "plugged": backups.disk_is_present(settings) if settings["path"] else None,
        "hour": settings["hour"],
        "starts": backups.start_hour(settings),  # décalée au début d'une plage des heures de travail si besoin
        "next": backups.next_run(settings) if settings["active"] else None,
        "sources": [
            {"id": key, "name": name, "detail": label, "active": settings["sources"].get(key, True)}
            for key, (name, label) in backups.SOURCES.items()
        ],
        "keep": backups.KEEP,
        "in_progress": running,
        "since": settings["launched"] if running else None,
        "last": settings.get("last"),
        "last_success": settings.get("last_success"),
        "disks": disks,
        "drill": backup_drill.read_result(),
    }


@router.post("/api/backups/enable")
async def enable_backups(request: Request):
    """Met en route les sauvegardes vers un disque : installe restic si besoin et crée la phrase de passe (montrée une fois)."""
    session = guard.require_admin(request, "super", strong=True)
    body = await request.json()
    name = body.get("disk")
    path = files_source.known_disks().get(name)
    if not path:
        raise HTTPException(400, "Disque inconnu.")
    settings = backups.read()
    if backups.is_running(settings):
        raise HTTPException(409, "Une sauvegarde est en cours.")
    if not config.DEMO:
        code, _, _ = commands.run_action("restic_installed")
        if code != 0:
            code, _, error_output = commands.run_action("install_restic")
            if code != 0:
                raise HTTPException(500, "Installation de restic impossible : " + error_output[-200:])
    new_value = None
    if not backups.passphrase():
        new_value = backups.new_passphrase()
        backups.set_passphrase(new_value)
    settings.update(active=True, disk=name, path=path)
    backups.write(settings)
    activity_log.record("backups", f"Sauvegardes mises en route vers {name}", request.state.name)
    return {"ok": True, "phrase": new_value, "who": session["username"]}


@router.post("/api/backups/settings")
async def backup_settings(request: Request):
    guard.require_admin(request, "super")
    body = await request.json()
    settings = backups.read()
    changed = []
    if "active" in body:
        settings["active"] = bool(body["active"]) and bool(settings["path"])
        changed.append("activées" if settings["active"] else "mises en pause")
    if "hour" in body:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(body["hour"])):
            raise HTTPException(400, "Heure invalide.")
        settings["hour"] = body["hour"]
        changed.append(f"chaque nuit à {settings['hour']}")
    if isinstance(body.get("sources"), dict):
        for key, value in body["sources"].items():
            if key in backups.SOURCES:
                settings["sources"][key] = bool(value)
        if not any(settings["sources"].values()):
            raise HTTPException(400, "Garde au moins une chose à sauvegarder.")
        changed.append(
            "contenu : " + ", ".join(backups.SOURCES[key][0] for key, value in settings["sources"].items() if value)
        )
    backups.write(settings)
    if changed:
        activity_log.record("backups", "Sauvegardes " + " ; ".join(changed), request.state.name)
    return {"ok": True}


@router.post("/api/backups/launch")
def start_backup(request: Request):
    guard.require_admin(request)
    backups.start_backup(request.state.name)
    return {"ok": True}


@router.post("/api/backups/drill")
def start_drill(request: Request):
    guard.require_admin(request)
    backup_drill.start(request.state.name)  # ServiceError : réponse claire (main.py)
    return {"ok": True}


@router.get("/api/backups/history")
def backup_history(request: Request):
    guard.require_admin(request)
    settings = backups.read()
    backups.require_readable(settings)
    try:
        return {"copies": backups.snapshots(settings, backups.host_data_dir())}
    except RuntimeError as error:
        if "does not exist" in str(error) or "unable to open config" in str(error):
            return {"copies": []}
        raise HTTPException(500, str(error))


@router.get("/api/backups/browse")
def browse_backup(request: Request, id: str, path: str = "/"):
    guard.require_admin(request)
    if not re.fullmatch(r"[0-9a-f]{8,64}", id):
        raise HTTPException(400, "Copie inconnue.")
    settings = backups.read()
    backups.require_readable(settings)
    try:
        return {"items": backups.browse(settings, backups.host_data_dir(), id, path)}
    except RuntimeError as error:
        raise HTTPException(500, str(error))


@router.post("/api/backups/restore")
async def restore_from_backup(request: Request):
    """Remet un fichier ou un dossier tel qu'il était, à côté (Restaurations), sans rien écraser."""
    guard.require_admin(request, strong=True)
    body = await request.json()
    identifier, path = str(body.get("id", "")), str(body.get("path", ""))
    if not re.fullmatch(r"[0-9a-f]{8,64}", identifier) or not path.strip("/") or ".." in path.split("/"):
        raise HTTPException(400, "Demande invalide.")
    settings = backups.read()
    backups.require_readable(settings)
    try:
        target = backups.restore(settings, backups.host_data_dir(), identifier, path)
    except RuntimeError as error:
        raise HTTPException(500, str(error))
    activity_log.record("backups", f"Restauré : {path} (copie {identifier}) → {target}", request.state.name)
    return {"ok": True, "target": target}


@router.post("/api/backups/passphrase")
def show_passphrase(request: Request):
    """La phrase de passe, pour la recopier (super admin, mot de passe redemandé, noté au Journal)."""
    guard.require_admin(request, "super", strong=True)
    phrase = backups.passphrase()
    if not phrase:
        raise HTTPException(404, "Pas encore de phrase de passe.")
    activity_log.record("backups", "Phrase de passe des sauvegardes affichée", request.state.name)
    notifications.send(
        "security",
        "Phrase des sauvegardes affichée",
        f"{request.state.name} a affiché la phrase de passe des sauvegardes.",
        "/#/journal",
        family="admin",
        log=False,
    )
    return {"phrase": phrase}
