"""Les outils de l'Établi, côté énergie : chacun fait le gros de son travail quand il le faut, et avec la
bonne pièce du serveur.

- Jellyfin convertit une vidéo (pour une télé qui ne lit pas le format) avec la puce graphique plutôt
  qu'avec le processeur : beaucoup moins de courant. Jabba l'active une fois, seulement si Jellyfin voit
  la puce et que personne n'a déjà choisi autre chose dans ses réglages.
- Un disque rebranché : Jellyfin le relit tout de suite (sa relecture complète attend les heures de
  travail : services/heavy_hours_jellyfin.py).
- Immich : l'analyse des photos (visages, recherche, doublons, texte, vidéos à convertir) est en pause
  en dehors des heures de travail ; les miniatures et les dates continuent, pour voir ses photos tout de
  suite. Il faut ses identifiants (menu ••• › Identifiants de sa carte).

Sommaire :
  IMMICH_QUEUES          : les analyses d'Immich mises en pause hors des heures de travail
  jellyfin_hardware()    : active la puce graphique dans Jellyfin (une fois) ; renvoie ce qui s'est passé
  refresh_jellyfin()     : Jellyfin relit sa médiathèque (disque rebranché)
  immich_follow(now)     : met en pause ou relance les analyses d'Immich selon les heures de travail
  watch_immich()         : chaque minute (rien à faire hors des changements d'heure) — appelé par watchers.py
  watch_jellyfin()       : chaque heure, tant que la puce n'est pas activée — appelé par watchers.py
  interne : _jellyfin_headers, _immich_session, _immich_queue, FILE, STATE
"""

import os
import time

import httpx

import config
from host import commands
from services import heavy_hours, heavy_hours_jellyfin, json_files, tool_credentials

FILE = os.path.join(heavy_hours.DATA_DIR, "outils-energie.json")
JELLYFIN = heavy_hours_jellyfin.JELLYFIN
IMMICH = "http://127.0.0.1:2283/api"
IMMICH_QUEUES = ("smartSearch", "faceDetection", "facialRecognition", "duplicateDetection", "videoConversion", "ocr")
DECODING = ["h264", "hevc", "mpeg2video", "vp9"]  # ce que décodent toutes les puces Intel et AMD récentes
STATE = {"immich_paused": None, "tried": 0.0}
RETRY = 3600


def _jellyfin_headers():
    session, _ = heavy_hours_jellyfin.token()
    return session and {"Authorization": heavy_hours_jellyfin.CLIENT + f', Token="{session}"'}


def jellyfin_hardware():
    data = json_files.load(FILE)
    if data.get("jellyfin_hardware") in ("done", "kept", "no_gpu"):
        return data["jellyfin_hardware"]
    if commands.run_action("jellyfin_gpu")[0] != 0:
        json_files.save(FILE, {**data, "jellyfin_hardware": "no_gpu"})  # pas de puce : on ne redemande pas
        return "no_gpu"
    headers = _jellyfin_headers()
    if not headers:
        return "no_login"
    url = JELLYFIN + "/System/Configuration/encoding"
    try:
        options = httpx.get(url, headers=headers, timeout=20).json()
        if str(options.get("HardwareAccelerationType") or "none").lower() != "none":
            result = "kept"  # déjà choisi dans Jellyfin : on n'y touche pas
        else:
            options.update(
                HardwareAccelerationType="vaapi",
                VaapiDevice="/dev/dri/renderD128",
                EnableHardwareEncoding=True,
                HardwareDecodingCodecs=DECODING,
            )
            httpx.post(url, json=options, headers=headers, timeout=20).raise_for_status()
            result = "done"
    except (httpx.HTTPError, ValueError):
        return "error"
    data["jellyfin_hardware"] = result
    json_files.save(FILE, data)
    return result


def refresh_jellyfin():
    if config.DEMO:
        return
    headers = _jellyfin_headers()
    if headers:
        try:
            httpx.post(JELLYFIN + "/Library/Refresh", headers=headers, timeout=20)
        except httpx.HTTPError:
            pass


def _immich_session():
    login = tool_credentials.read("immich")
    if not login:
        return None
    try:
        response = httpx.post(
            IMMICH + "/auth/login", json={"email": login["username"], "password": login["password"]}, timeout=20
        )
        return response.json().get("accessToken") if response.status_code in (200, 201) else None
    except (httpx.HTTPError, ValueError):
        return None


def _immich_queue(name, paused, headers):
    """Immich récent : /queues/{nom} ; plus ancien : /jobs/{nom} avec une commande."""
    response = httpx.put(f"{IMMICH}/queues/{name}", json={"isPaused": paused}, headers=headers, timeout=20)
    if response.status_code == 404:
        command = "pause" if paused else "resume"
        response = httpx.put(f"{IMMICH}/jobs/{name}", json={"command": command, "force": False}, headers=headers)
    return response.status_code < 300


def immich_follow(now=None):
    now = time.time() if now is None else now
    paused = not heavy_hours.is_now(now)
    if STATE["immich_paused"] is paused or now - STATE["tried"] < RETRY:
        return None
    STATE["tried"] = now  # Immich absent ou sans identifiants : on réessaie dans une heure
    session = _immich_session()
    if not session:
        return None
    headers = {"Authorization": f"Bearer {session}"}
    try:
        done = [_immich_queue(name, paused, headers) for name in IMMICH_QUEUES]
    except httpx.HTTPError:
        return None
    if any(done):
        STATE.update(immich_paused=paused, tried=0.0)
    return paused


def watch_immich():
    if not config.DEMO:
        immich_follow()


def watch_jellyfin():
    if not config.DEMO and commands.run_action("container_running", name="jellyfin")[1].strip() == "true":
        jellyfin_hardware()
