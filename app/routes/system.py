"""API de l'accueil et de l'écran Système : état, tâches, redémarrage, journal.

Sommaire :
  GET  /api/tasks/{tid}            task_state
  GET  /api/me                     who_am_i
  GET  /api/status                    home_state
  GET  /api/health                    health (la santé du serveur en quelques lignes, Accueil)
  GET  /api/today                     today_lines (ce qui attend aujourd'hui : tâches, prêts, entretiens, Accueil)
  GET  /api/system                 system_state
  GET  /api/system/energy           energy_state (économies en place, consommation du processeur)
  GET  /api/system/restart-policy     restart_policy_state
  POST /api/system/restart-policy     set_restart_policy
  POST /api/system/restart      reboot_server
  GET  /api/log                 activity
"""

import json
import re

from fastapi import APIRouter, HTTPException, Request

import config
from host import commands
from security import accounts, guard, tool_access
from services import (
    activity_log,
    background_tasks,
    card_order,
    home_data,
    measurements,
    optional_tools,
    power,
    power_saving,
    restart_policy,
    server_health,
    today,
    tools,
)
from version import VERSION

router = APIRouter()


@router.get("/api/tasks/{tid}")
def task_state(tid: str):
    if tid not in background_tasks.TASKS:
        raise HTTPException(404, "Tâche inconnue")
    return background_tasks.TASKS[tid]


# ---------------------------------------------------------------- accueil / système
@router.get("/api/me")
def who_am_i(request: Request):
    server = "serveur-demo" if config.DEMO else commands.run_action("server_name")[1].strip()
    session = request.state.session
    return {
        "login": request.state.user,
        "name": request.state.name,
        "version": VERSION,
        "server": server,
        "password_reset": accounts.pending_reset(request.state.user),
        "mode": "admin" if session and not session.get("temporary") else "guest",
        # Le menu : les outils de l'appli ajoutés que ce compte peut ouvrir, dans l'ordre rangé.
        "tools": tool_access.visible(
            request,
            optional_tools.menu_tools(home_data.read()["favorite_tools"], card_order.read("home-tools")["order"]),
        )
        if session and not session.get("temporary")
        else [],
        "offers": tool_access.visible(request, optional_tools.menu_offers())
        if session and not session.get("temporary")
        else [],
        "admin": {
            "username": session["username"],
            "rank": session["rank"],
            "temporary": session.get("temporary", False),
        }
        if session
        else None,
    }


@router.get("/api/status")
def home_state():
    if config.DEMO:
        from services.demo_data import HOME_STATE

        return HOME_STATE
    # Pas de réveil des disques externes ici : l'Accueil s'ouvre souvent, il ne doit pas les faire tourner.
    disks = measurements.disk_space(["/", "/srv/data"])
    tools_list = tools.list_tools()
    code, _, _ = commands.run_action("restart_required")
    problems = [
        tool["name"]
        for tool in tools_list
        if tool["state"] in ("stopped", "down", "partial") and tool["id"] != "jabba-app"
    ]
    return {
        "cpu": measurements.cpu_percent(),
        "memory": measurements.memory(),
        "temperature": measurements.temperature(),
        "system": disks.get("/"),
        "data": disks.get("/srv/data"),
        "duration": measurements.uptime(),
        "restart_required": code == 0,
        "auto_restart": restart_policy.current_mode()["mode"] == "auto" if code == 0 else None,
        "active_tools": sum(1 for tool in tools_list if tool["state"] == "active"),
        "tools_total": len(tools_list),
        "issues": problems,
    }


@router.get("/api/health")
def health():
    """La santé du serveur en une liste courte (Accueil)."""
    if config.DEMO:
        from services.demo_data import HEALTH

        return {"checks": HEALTH}
    return {"checks": server_health.checks()}


@router.get("/api/today")
def today_lines(request: Request):
    """Ce qui attend aujourd'hui, pour les outils que ce compte peut ouvrir (Accueil)."""
    if config.DEMO:
        from services.demo_data import TODAY

        return {"lines": TODAY}
    return {"lines": today.lines(session=getattr(request.state, "session", None))}


@router.get("/api/system")
def system_state():
    if config.DEMO:
        from services.demo_data import SYSTEM

        return SYSTEM
    _, name, _ = commands.run_action("server_name")
    _, os_release, _ = commands.run_action("system_version")
    pretty = re.search(r'PRETTY_NAME="([^"]+)"', os_release)
    _, kernel, _ = commands.run_action("kernel")
    code, _, _ = commands.run_action("restart_required")
    _, log_text, _ = commands.run_action("update_log")
    latest = None
    for line in log_text.splitlines():
        match = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d)", line)
        if match:
            latest = match.group(1)
    devices = []
    status, tailscale_output, _ = commands.run_action("tailscale_devices")
    if status == 0:
        try:
            status_data = json.loads(tailscale_output)
            for peer in (status_data.get("Peer") or {}).values():
                devices.append(
                    {"name": peer.get("HostName"), "os": peer.get("OS"), "online": peer.get("Online", False)}
                )
        except ValueError:
            pass
    return {
        "name": name.strip(),
        "os": pretty.group(1) if pretty else "",
        "kernel": kernel.strip(),
        "duration": measurements.uptime(),
        "restart_required": code == 0,
        "restart": restart_policy.current_mode(),
        "last_auto_update": latest,
        "devices": sorted(devices, key=lambda account: (not account["online"], account["name"] or "")),
        "app_version": VERSION,
        "power": power.POWER_STATE,
        "consumption": power.read_consumption(),
    }


@router.get("/api/system/energy")
def energy_state(request: Request):
    guard.require_admin(request)
    return power_saving.summary()


@router.get("/api/system/restart-policy")
def restart_policy_state(request: Request):
    guard.require_admin(request)
    return restart_policy.current_mode()


@router.post("/api/system/restart-policy")
async def set_restart_policy(request: Request):
    """Choisit : redémarrage automatique à 4 h, ou à la main. Super admin, mot de passe récent."""
    guard.require_super_admin(request, strong=True)
    mode = str((await request.json()).get("mode") or "")
    if mode not in restart_policy.MODES:
        raise HTTPException(400, "Choix inconnu.")
    if config.DEMO:
        with open(restart_policy.DEMO_FILE, "w") as file:
            file.write(mode + "\n")
    else:
        code, _, error_output = commands.run_action("set_restart_policy", mode=mode)
        if code != 0:
            raise HTTPException(500, error_output.strip()[-200:] or "Échec du réglage.")
    activity_log.record(
        "system",
        "Redémarrage après une mise à jour : " + ("automatique à 4 h" if mode == "auto" else "à la main"),
        request.state.name,
    )
    return {"ok": True}


@router.post("/api/system/restart")
def reboot_server(request: Request):
    guard.require_admin(request, strong=True)
    if config.DEMO:
        return {"ok": True}
    activity_log.record("system", "Redémarrage du serveur demandé", request.state.name)
    # « redemarrer » (posé par le script d'installation) note le redémarrage au journal du serveur.
    commands.run_action("restart_server")
    return {"ok": True}


# ---------------------------------------------------------------- journal d'activité
@router.get("/api/log")
def activity(n: int = 100, family: str = ""):
    result = activity_log.read(min(max(n, 1), 500), family or None)
    if config.DEMO:
        from services.demo_data import ACTIVITY

        result += [events for events in ACTIVITY if not family or events["family"] == family]
    return result
