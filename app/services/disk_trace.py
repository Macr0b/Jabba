"""Qui se sert d'un disque USB : une écoute de 60 secondes de ses accès, avec fatrace (l'outil Linux qui liste
chaque fichier lu ou écrit sur un disque, avec le programme qui l'a fait). Écran Disques, à côté de « Qui réveille
ce disque ? », qui ne voit que les programmes encore là une minute après (une lecture courte est déjà finie).

- Juste après un réveil : ce qui continue de s'en servir (souvent celui qui l'a réveillé).
- Disque qui devrait dormir et reste allumé : une écoute par heure, pour voir qui le garde éveillé.
Le résumé : par outil (ou programme), le nombre d'accès et les dossiers touchés (3 au plus). Aucun contenu de
fichier n'est lu ; fatrace est installé la première fois qu'il sert.

Sommaire :
  SECONDS, KEEP, TOOLS
  start(name, path, kind, now) : lance une écoute en fond (une à la fois par disque) ; kind « wake » ou « awake »
  results(name)                : les dernières écoutes, la plus récente d'abord
  summarize(output, mount)     : la sortie de l'écoute -> [{who, count, folders}] (sans dossiers pour un disque
                                 que fatrace refuse, comme l'exFAT : les demandes notées par le noyau)
  interne : FILE, _running, _state, _listen, _label, _save
"""

import collections
import os
import re
import threading
import time

from host import commands
from services import json_files

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "disques-ecoutes.json")
SECONDS = 60
KEEP = 12
RETRY_INSTALL = 86400
# Le nom d'un conteneur -> l'outil, pour une phrase lisible (« Jellyfin », pas « jellyfin-1 »).
TOOLS = {
    "jellyfin": "Jellyfin",
    "nextcloud": "Nextcloud",
    "immich": "Immich",
    "jabba": "Jabba",
    "qbittorrent": "Téléchargements",
    "transmission": "Téléchargements",
    "clamav": "Antivirus",
    "restic": "Sauvegarde",
}
EVENT = re.compile(r"^(?P<name>.+?)\((?P<pid>\d+)\): \S+ (?P<path>/.*)$")
_running = set()
_state = {"install_failed": 0.0}
_lock = threading.Lock()


def _label(program, container):
    tool = next((label for key, label in TOOLS.items() if key in (container or "").lower()), None)
    return tool or (program if container in ("", "-", None) else f"{program} ({container})")


def summarize(output, mount):
    """Les lignes « programme(pid): R /chemin » et « #PID pid conteneur » -> par outil : accès et dossiers."""
    if "block_rq_issue" in output:  # disque que fatrace refuse (exFAT) : les demandes notées par le noyau
        from services import disk_wake_watch  # import ici : disk_wake_watch se sert de _label

        return [{**item, "folders": []} for item in disk_wake_watch.parse(output)]
    containers, events = {}, []
    for line in output.splitlines():
        if line.startswith("#PID "):
            _, pid, container = (line.split(" ", 2) + ["-"])[:3]
            containers[pid] = container.strip()
            continue
        found = EVENT.match(line.strip())
        if found:
            events.append(found.groupdict())
    counts, folders = collections.Counter(), collections.defaultdict(collections.Counter)
    for event in events:
        who = _label(event["name"], containers.get(event["pid"]))
        counts[who] += 1
        relative = os.path.relpath(event["path"], mount) if event["path"].startswith(mount + "/") else event["path"]
        parts = [part for part in relative.split("/")[:-1] if part][:2]
        folders[who][" › ".join(parts) or "(racine)"] += 1
    return [
        {"who": who, "count": count, "folders": [name for name, _ in folders[who].most_common(3)]}
        for who, count in counts.most_common(6)
    ]


def _save(name, entry):
    with _lock:
        data = json_files.load(FILE)
        data[name] = (data.get(name, []) + [entry])[-KEEP:]
        json_files.save(FILE, data)


def _listen(name, path, kind, now):
    try:
        if commands.run_action("disk_trace", path=path, seconds=SECONDS)[0] == 3:  # fatrace pas encore là
            if time.time() - _state["install_failed"] < RETRY_INSTALL:
                return
            if commands.run_action("install_fatrace")[0] != 0:
                _state["install_failed"] = time.time()
                _save(
                    name, {"t": int(now), "kind": kind, "error": "L'outil d'écoute (fatrace) n'a pas pu être installé."}
                )
                return
        code, output, error_output = commands.run_action("disk_trace", path=path, seconds=SECONDS)
        if code != 0:
            _save(name, {"t": int(now), "kind": kind, "error": (error_output or "écoute impossible")[-200:]})
        else:
            _save(name, {"t": int(now), "kind": kind, "seconds": SECONDS, "by": summarize(output, path)})
    except Exception as error:  # noqa: BLE001 — une écoute ratée ne doit pas arrêter la surveillance
        _save(name, {"t": int(now), "kind": kind, "error": str(error)[:200]})
    finally:
        with _lock:
            _running.discard(name)


def start(name, path, kind, now=None):
    """En fond (60 s) ; rien si une écoute de ce disque tourne déjà. Renvoie vrai si elle est lancée."""
    with _lock:
        if name in _running:
            return False
        _running.add(name)
    threading.Thread(target=_listen, args=(name, path, kind, now or time.time()), daemon=True).start()
    return True


def results(name):
    return json_files.load(FILE).get(name, [])[::-1]
