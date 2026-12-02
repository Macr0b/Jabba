"""Heures de travail, côté Jellyfin : la relecture complète de sa médiathèque et ses tâches lourdes
(aperçus de la barre de lecture, images des chapitres, segments, volume audio, personnes) ne partent que pendant les heures de travail, et s'arrêtent à
leur fin (« durée maximale » d'un déclencheur Jellyfin).

Jellyfin garde son propre planning : Jabba y remplace les déclencheurs de ces tâches par un par plage.
Ceux d'origine sont gardés ; sans plage choisie, Jellyfin les retrouve. Il faut ses identifiants
(créés par Jabba, ou notés dans le menu ••• › Identifiants de sa carte).

Sommaire :
  HEAVY              : les tâches lourdes de Jellyfin (clés de son planning)
  triggers(ranges)   : un déclencheur quotidien par plage, arrêté à la fin de la plage
  apply()            : recale le planning de Jellyfin sur les heures de travail (ou rend celui d'origine)
  watch()            : chaque passage : recale si les plages ont changé depuis (Jellyfin installé après…)
  status()           : où en est Jellyfin, pour la carte
  token()            : une session admin de Jellyfin (aussi pour services/tool_energy.py), ou (None, raison)
  interne : _remember
"""

import json
import os
import time

import httpx

import config
from services import heavy_hours, json_files, tool_credentials

FILE = os.path.join(heavy_hours.DATA_DIR, "heures-travail-jellyfin.json")
JELLYFIN = "http://127.0.0.1:8096"
CLIENT = 'MediaBrowser Client="Jabba", Device="Jabba", DeviceId="jabba-installation", Version="1"'
HEAVY = {
    "RefreshLibrary",  # il voit déjà les nouveaux films arriver ; la relecture complète attend, et un disque
    # rebranché est relu tout de suite (services/tool_energy.refresh_jellyfin)
    "RefreshTrickplayImages",
    "RefreshChapterImages",
    "TaskExtractMediaSegments",
    "AudioNormalization",
    "RefreshPeople",
}
TICKS_PER_MINUTE = 60 * 10**7
RETRY = 3600


def triggers(ranges):
    return [
        {
            "Type": "DailyTrigger",
            "TimeOfDayTicks": heavy_hours.minutes(span["start"]) * TICKS_PER_MINUTE,
            "MaxRuntimeTicks": heavy_hours.length(span) * TICKS_PER_MINUTE,
        }
        for span in ranges
    ]


def token():
    """Une session admin de Jellyfin, ou (None, raison)."""
    login = tool_credentials.read("jellyfin")
    if not login:
        return None, "no_login"
    try:
        session = httpx.post(
            JELLYFIN + "/Users/AuthenticateByName",
            json={"Username": login["username"], "Pw": login["password"]},
            headers={"Authorization": CLIENT},
            timeout=20,
        )
    except httpx.HTTPError:
        return None, "absent"
    if session.status_code != 200:
        return None, "refused"
    return session.json()["AccessToken"], ""


def _remember(data, state, signature=None):
    data.update({"state": state, "at": int(time.time()), "signature": signature})
    json_files.save(FILE, data)


def apply():
    if config.DEMO:
        return
    current = heavy_hours.read()
    chosen = current["ranges"] if current["chosen"] else []
    signature = json.dumps(chosen)
    data = json_files.load(FILE)
    originals = data.setdefault("originals", {})
    session, reason = token()
    if not session:
        return _remember(data, reason)
    headers = {"Authorization": CLIENT + f', Token="{session}"'}
    try:
        tasks = httpx.get(JELLYFIN + "/ScheduledTasks", headers=headers, timeout=20).json()
        for task in tasks:
            key = task.get("Key")
            if key not in HEAVY or (not chosen and key not in originals):
                continue
            originals.setdefault(key, task.get("Triggers") or [])
            wanted = triggers(chosen) if chosen else originals.pop(key)
            httpx.post(
                f"{JELLYFIN}/ScheduledTasks/{task['Id']}/Triggers", json=wanted, headers=headers, timeout=20
            ).raise_for_status()
    except (httpx.HTTPError, ValueError, KeyError):
        return _remember(data, "error")
    _remember(data, "done", signature)


def watch():
    current = heavy_hours.read()
    signature = json.dumps(current["ranges"] if current["chosen"] else [])
    data = json_files.load(FILE)
    if data.get("signature") == signature and data.get("state") == "done":
        return
    if not current["chosen"] and not data.get("originals"):
        return  # rien de choisi, rien de changé chez Jellyfin
    if time.time() - (data.get("at") or 0) >= RETRY:
        apply()


def status():
    data = json_files.load(FILE)
    return {"state": data.get("state") or "", "at": data.get("at") or 0}
