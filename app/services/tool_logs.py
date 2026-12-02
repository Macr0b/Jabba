"""Journaux et configuration d'un outil, lus depuis sa carte de l'Établi (ce que Dockge montrait).

Les journaux : les dernières lignes de chacun de ses conteneurs, horodatées. La configuration : son
fichier compose et son .env, à lire seulement, la valeur des secrets cachée (host/scripts/tool_config.sh).
Rien ne se modifie d'ici : un outil se règle dans sa propre page, ou se réinstalle.

Sommaire :
  logs(pid, lines)   : le texte des journaux (ServiceError si l'outil est inconnu ou la lecture échoue)
  config_text(pid)   : le texte de la configuration
  interne : _folder, _run
"""

import config
from host import commands
from services import tools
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
    code, output, error = commands.run_action(action, **args)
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
