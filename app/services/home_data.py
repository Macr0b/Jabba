"""Données de l'accueil : favoris (dossiers et outils) et dossiers souvent ouverts (suggestions).

Sommaire :
  read / write : le fichier accueil.json
  record_visit : note l'ouverture d'un dossier (pour les suggestions)
  set_favorite_tool(tool_id, favorite) : l'étoile d'un outil dans l'Établi -> les outils favoris
"""

import os
import re
import threading
import time

from services import json_files

# ---------------------------------------------------------------- accueil : essentiels, favoris, suggestions
HOME_FILE = os.environ.get("JABBA_DONNEES", "/data/accueil.json")
LOCK = threading.Lock()
SUGGESTION_THRESHOLD = 5  # ouvertures…
SUGGESTION_WINDOW = 30 * 86400  # …sur 30 jours


def read():
    data = json_files.load(HOME_FILE)
    data.setdefault("favorites", [])
    data.setdefault("visits", {})
    data.setdefault("ignored", [])
    data.setdefault("favorite_tools", [])
    return data


def write(data):
    json_files.save(HOME_FILE, data)


def record_visit(path):
    with LOCK:
        data = read()
        cutoff = time.time() - SUGGESTION_WINDOW
        data["visits"] = {
            folder: [timestamp for timestamp in timestamps if timestamp > cutoff]
            for folder, timestamps in data["visits"].items()
            if any(timestamp > cutoff for timestamp in timestamps)
        }
        data["visits"].setdefault(path, []).append(int(time.time()))
        data["visits"][path] = data["visits"][path][-50:]
        write(data)


TOOL_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")


def set_favorite_tool(tool_id, favorite):
    """Ajouté à la fin (l'ordre est celui des étoiles), ou retiré. -> la liste des outils favoris."""
    if not TOOL_ID.fullmatch(str(tool_id)):
        raise ValueError(tool_id)
    with LOCK:
        data = read()
        tools = [item for item in data["favorite_tools"] if item != tool_id]
        data["favorite_tools"] = tools + [tool_id] if favorite else tools
        write(data)
    return data["favorite_tools"]
