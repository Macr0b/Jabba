"""Les réglages simples de quelques outils, sans passer par leur configuration (menu ••• › Réglages, super admin) :

- Vaultwarden : les inscriptions. Ouvertes pour créer son coffre, puis à fermer : sinon toute personne qui atteint
  le serveur par Tailscale (un admin invité, par exemple) peut s'en créer un.
- Time Machine : la place maximale des sauvegardes des ordinateurs. Sans limite, elles finiraient par remplir tout le
  disque de données (Nextcloud, Papiers, Photos s'arrêteraient alors). À l'installation : la moitié de la place libre.

Les deux passent par la configuration de l'outil (services/tool_logs.py : copie avant, vérification, et l'ancienne
remise si l'outil ne repart pas).

Sommaire :
  TOOLS, MIN_GB, MAX_GB
  read(pid)                 : {kind, signups_open} ou {kind, limit_gb, free_gb}
  save(pid, body, who)      : applique {signups_open} ou {limit_gb} (ValueError si refusé)
  default_time_machine(who) : à l'installation de Time Machine : la moitié de la place libre
  interne : SIGNUPS, LIMIT, _free_gb, _limit_text
"""

import re

from services import activity_log, measurements, tool_logs

TOOLS = ("vaultwarden", "time-machine")
SIGNUPS = re.compile(r'SIGNUPS_ALLOWED: "(true|false)"')
LIMIT = re.compile(r"^VOLUME_SIZE_LIMIT=(.*)$", re.M)
MIN_GB = 50
MAX_GB = 100_000


def _free_gb():
    space = measurements.disk_space(["/srv/data"]).get("/srv/data") or {}
    return max(0, int((space.get("total", 0) - space.get("used", 0)) / 1e9))


def _limit_text(env):
    """« 500 G » → 500 ; « 0 » ou absent → 0 (sans limite)."""
    found = LIMIT.search(env or "")
    value = (found.group(1) if found else "0").strip().strip("'\"").upper().replace(" ", "")
    match = re.fullmatch(r"(\d+)(G|T)?", value)
    if not match:
        return 0
    return int(match.group(1)) * (1000 if match.group(2) == "T" else 1) if match.group(2) else 0


def read(pid):
    if pid not in TOOLS:
        raise ValueError("Pas de réglages simples pour cet outil.")
    parts = tool_logs.config_parts(pid)
    if pid == "vaultwarden":
        found = SIGNUPS.search(parts["compose"])
        return {"kind": pid, "signups_open": not found or found.group(1) == "true"}
    return {"kind": pid, "limit_gb": _limit_text(parts["env"]), "free_gb": _free_gb()}


def save(pid, body, who=None):
    if pid not in TOOLS:
        raise ValueError("Pas de réglages simples pour cet outil.")
    parts = tool_logs.config_parts(pid)
    if pid == "vaultwarden":
        opened = body.get("signups_open")
        if not isinstance(opened, bool):
            raise ValueError("Réglage refusé.")
        if not SIGNUPS.search(parts["compose"]):
            raise ValueError("La configuration de Vaultwarden ne dit pas où sont ses inscriptions.")
        compose = SIGNUPS.sub(f'SIGNUPS_ALLOWED: "{str(opened).lower()}"', parts["compose"])
        tool_logs.save_config(pid, compose, parts["env"], who)
        activity_log.record("tool", f"Vaultwarden : inscriptions {'ouvertes' if opened else 'fermées'}", who)
        return read(pid)
    limit = body.get("limit_gb")
    if not isinstance(limit, int) or isinstance(limit, bool) or not (limit == 0 or MIN_GB <= limit <= MAX_GB):
        raise ValueError(f"Taille refusée : 0 (sans limite) ou de {MIN_GB} à {MAX_GB} Go.")
    env = parts["env"] or ""
    line = f"VOLUME_SIZE_LIMIT={limit} G" if limit else "VOLUME_SIZE_LIMIT=0"  # la forme de l'image (« 1 T »)
    env = LIMIT.sub(line, env) if LIMIT.search(env) else (env.rstrip("\n") + "\n" + line).lstrip("\n")
    tool_logs.save_config(pid, parts["compose"], env, who)
    activity_log.record("tool", f"Time Machine : {f'{limit} Go au plus' if limit else 'sans limite'}", who)
    return read(pid)


def default_time_machine(who=None):
    """La moitié de la place libre du disque de données (au moins MIN_GB, arrondie à la dizaine)."""
    limit = max(MIN_GB, (_free_gb() // 2) // 10 * 10)
    try:
        save("time-machine", {"limit_gb": limit}, who)
    except Exception:  # noqa: BLE001 — la limite se règlera à la main (menu ••• › Réglages)
        return ""
    return f"Time Machine limité à {limit} Go (la moitié de la place libre), réglable dans son menu ••• › Réglages."
