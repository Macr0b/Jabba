"""Outils à toi (ce que Dockge permettait) : n'importe quelle appli Docker, posée depuis l'Établi.

Un nom (le dossier /opt/stacks/<nom>), un titre et une phrase pour sa carte, son compose.yaml et son .env.
Les mêmes garde-fous qu'à la modification d'un outil (host/actions_tools.py) : rien qui donne la main sur
tout le serveur, vérification par « docker compose config », et rien ne reste si l'installation échoue.
Une fois posé, il a sa carte comme les autres : journaux, configuration, mise à jour, désinstaller.
Une pile ajoutée autrefois avec Dockge est reconnue de la même façon (« Ajouté à la main »).

Fichier : outils-perso.json → {nom: {"title", "role", "by", "created"}}

Sommaire :
  describe(pid)               : (titre, phrase) pour la carte d'une pile que Jabba ne connaît pas
  install(fields, who)        : installation en tâche longue (ActionError si refusé)
  forget(pid)                 : après la désinstallation
  interne : _read, _write
"""

import os
import time

from host import actions_tools
from services import activity_log, background_tasks, json_files, workshop

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "outils-perso.json")


def _read():
    return json_files.load(STATE_FILE, {}) or {}


def _write(state):
    json_files.save(STATE_FILE, state)


def describe(pid):
    entry = _read().get(pid, {})
    return entry.get("title") or pid, entry.get("role") or "Ajouté à la main"


def install(fields, who=None):
    name = str(fields.get("name") or "").strip().lower()
    title = workshop._text(fields.get("title"), "name") or name
    role = workshop._text(fields.get("role"), "title")
    args = {"name": name, "compose": fields.get("compose"), "env": fields.get("env") or ""}
    actions_tools.ACTIONS["custom_tool_install"](args)  # ActionError tout de suite si refusé

    def then(_output):
        state = _read()
        state[name] = {"title": title, "role": role, "by": who, "created": int(time.time())}
        _write(state)
        activity_log.record("security", f"Outil ajouté à la main : {title} ({name})", who)
        return ""

    return background_tasks.start_task(f"Installation de {title}", "custom_tool_install", args, who, name, then=then)


def forget(pid):
    state = _read()
    if state.pop(pid, None) is not None:
        _write(state)
