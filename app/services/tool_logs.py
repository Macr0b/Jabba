"""Journaux et configuration d'un outil, depuis sa carte de l'Établi (ce que Dockge faisait).

Les journaux : les dernières lignes de chacun de ses conteneurs, horodatées. La configuration : son
fichier compose et son .env, la valeur des secrets cachée (host/scripts/tool_config.sh). Elle se modifie
avec des garde-fous (host/actions_tools.py) : jamais Jabba ni ses rouages, rien qui donne la main sur
tout le serveur, une copie avant, une vérification, et l'ancienne remise si l'outil ne repart pas.

Sommaire :
  logs(pid, lines)             : le texte des journaux (ServiceError si l'outil est inconnu ou la lecture échoue)
  config_text(pid)             : le texte de la configuration
  config_parts(pid)            : {"text", "file", "compose", "env"} pour la lire et la modifier (secrets cachés)
  save_config(pid, compose, env, who) : vérifie, enregistre, relance (ServiceError avec la raison sinon)
  restore_config(pid, who)     : remet la configuration d'avant
  interne : _folder, _run, _split
"""

import re

import config
from host import commands
from host.action_common import ActionError
from services import activity_log, notifications, tools
from services.service_error import ServiceError

DEMO_LOGS = (
    "2026-12-02T10:00:00Z  outil  | Démarrage terminé\n2026-12-02T10:00:01Z  outil  | En écoute sur le port 8080\n"
)


def _folder(pid):
    for tool in tools.list_tools():
        if tool["id"] == pid and tool.get("folder"):
            return tool["folder"]
    raise ServiceError(404, "Outil inconnu")


def _run(action, **args):
    try:
        code, output, error = commands.run_action(action, **args)
    except ActionError as refused:
        raise ServiceError(400, str(refused))
    if code != 0:
        raise ServiceError(500, (error or output or "Lecture impossible.").strip()[-500:])
    return output


def logs(pid, lines=200):
    folder = _folder(pid)
    if config.DEMO:
        return DEMO_LOGS
    return _run("tool_logs", folder=folder, lines=lines)


def config_text(pid):
    folder = _folder(pid)
    if config.DEMO:
        return "=== compose.yaml ===\nservices:\n  outil:\n    image: exemple/outil:latest\n=== .env ===\nMOT_DE_PASSE=••••••\n"
    return _run("tool_config", folder=folder)


def _split(text):
    """« === compose.yaml === … === .env === … » → {nom: contenu}."""
    parts, name = {}, None
    for line in text.splitlines():
        found = re.fullmatch(r"=== (.+) ===", line)
        if found:
            name = found.group(1)
            parts[name] = []
        elif name:
            parts[name].append(line)
    return {key: "\n".join(lines).rstrip("\n") for key, lines in parts.items()}


def config_parts(pid):
    text = config_text(pid)
    parts = _split(text)
    file = next((name for name in parts if name != ".env"), "compose.yaml")
    return {"text": text, "file": file, "compose": parts.get(file, ""), "env": parts.get(".env")}


def save_config(pid, compose, env, who=None):
    folder = _folder(pid)
    if config.DEMO:
        return "OK"
    output = _run("tool_config_save", folder=folder, compose=compose, env=env)
    activity_log.record("security", f"Configuration de {pid} modifiée", who)
    notifications.send(
        "security", f"Configuration de {pid} modifiée", f"Par {who or '?'}, depuis l'Établi.", "/#/outils", log=False
    )
    return output.strip().splitlines()[-1] if output.strip() else "OK"


def restore_config(pid, who=None):
    folder = _folder(pid)
    if config.DEMO:
        return "OK"
    output = _run("tool_config_restore", folder=folder)
    activity_log.record("security", f"Configuration de {pid} remise comme avant", who)
    return output.strip().splitlines()[-1] if output.strip() else "OK"
