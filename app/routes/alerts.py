"""API des alertes (notifications sur le téléphone et l'ordinateur).

Sommaire :
  GET  /api/alerts                     alert_settings
  POST /api/alerts/subscription          subscribe
  POST /api/alerts/subscription/remove  unsubscribe
  POST /api/alerts/subscription/status     this_device_state
  POST /api/alerts/types               set_alert_types (super admin)
  POST /api/alerts/test               send_test_alert
  POST /api/alerts/morning            send_morning_now (le résumé du matin, tout de suite, pour le voir)
"""

from fastapi import APIRouter, HTTPException, Request

from security import guard
from services import activity_log, measurements, morning, notifications

router = APIRouter()


# ---------------------------------------------------------------- alertes (notifications)
@router.get("/api/alerts")
def alert_settings():
    current_settings = notifications.settings()
    current_settings.pop("endpoints")
    return current_settings


@router.post("/api/alerts/subscription")
async def subscribe(request: Request):
    body = await request.json()
    origin = request.headers.get("origin") or ""
    contact = origin if origin.startswith("https://") else "mailto:jabba@example.org"
    try:
        notifications.subscribe(body.get("subscription"), contact, str(body.get("device", "")), request.state.user)
    except ValueError as error:
        raise HTTPException(400, str(error))
    activity_log.record("alert", "Alertes activées sur un appareil", request.state.name)
    return {"ok": True}


@router.post("/api/alerts/subscription/remove")
async def unsubscribe(request: Request):
    notifications.unsubscribe(str((await request.json()).get("endpoint", "")))
    return {"ok": True}


@router.post("/api/alerts/subscription/status")
async def this_device_state(request: Request):
    endpoint = str((await request.json()).get("endpoint", ""))
    return {"subscribed": endpoint in notifications.settings()["endpoints"]}


@router.post("/api/alerts/types")
async def set_alert_types(request: Request):
    # Les types valent pour tous les appareils : réservé au super admin (un admin ne peut pas couper, par
    # exemple, les alertes de sécurité des autres).
    guard.require_super_admin(request)
    body = await request.json()
    try:
        notifications.set_types(body.get("type"), body.get("active"))
    except ValueError as error:
        raise HTTPException(400, str(error))
    return {"ok": True}


@router.post("/api/alerts/test")
def send_test_alert(request: Request):
    sent_count = notifications.send(
        "test",
        "Alerte d'essai",
        f"Tout marche : {measurements.server_name()} peut te prévenir.",
        "/#/systeme",
        force=True,
    )
    return {"ok": True, "devices": sent_count}


@router.post("/api/alerts/morning")
def send_morning_now(request: Request):
    report = morning.summary()
    text = " · ".join(report["lines"]) or "Rien à faire aujourd'hui."
    sent_count = notifications.send("morning", report["title"], text, report["url"], force=True, log=False)
    return {"ok": True, "devices": sent_count, **report}
