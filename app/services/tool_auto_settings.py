"""Le réglage « Mettre à jour les outils tout seul » (Réglages › Serveur), et ses exceptions outil par outil
(menu ••• › Réglages de la carte de l'outil). Activé d'office : un serveur neuf garde ses outils à jour sans
qu'on y pense ; on peut l'éteindre pour tous, ou seulement pour un outil (Nextcloud, par exemple).

Sommaire :
  FILE                       : le fichier du réglage ({"enabled": bool, "off": [outils], "failed": {outil: images}})
  read()                     : {"enabled", "off", "failed"} (activé d'office)
  applies(pid)               : cet outil se met-il à jour tout seul ?
  set_enabled(on, who)       : le réglage pour tous les outils
  set_tool(pid, on, who)     : l'exception d'un outil
  remember_failure(pid, images), forget_failure(pid) : une version qui n'a pas pris n'est pas retentée
  interne : _write
"""

import os

from services import activity_log, json_files

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "mises-a-jour-auto.json")


def read():
    data = json_files.load(FILE, {})
    return {"enabled": data.get("enabled", True), "off": list(data.get("off", [])), "failed": data.get("failed", {})}


def _write(data):
    json_files.save(FILE, data)


def applies(pid):
    data = read()
    return data["enabled"] and pid not in data["off"]


def set_enabled(on, who=None):
    if not isinstance(on, bool):
        raise ValueError("Réglage refusé.")
    data = read()
    data["enabled"] = on
    _write(data)
    activity_log.record("tool", f"Mises à jour des outils : {'tout seul' if on else 'à la main'}", who)
    return read()


def set_tool(pid, on, who=None):
    if not isinstance(on, bool):
        raise ValueError("Réglage refusé.")
    data = read()
    data["off"] = sorted({*data["off"], pid} - ({pid} if on else set()))
    _write(data)
    activity_log.record("tool", f"Mise à jour automatique de {pid} : {'oui' if on else 'non'}", who)
    return read()


def remember_failure(pid, images):
    data = read()
    data["failed"][pid] = sorted(images)
    _write(data)


def forget_failure(pid):
    data = read()
    if data["failed"].pop(pid, None) is not None:
        _write(data)
