"""Qui réveille un disque, même pour une lecture très courte : pendant qu'il dort, une écoute continue (fatrace,
host/scripts/disk_watch.sh) note chaque accès au disque. Au réveil, le premier programme de la liste est celui
qui l'a réveillé ; Jabba le dit avec l'heure exacte et le dossier touché.

Sans cette écoute, un réveil pour une lecture d'une seconde était noté « inconnu » : le programme avait déjà fini
quand Jabba regardait. L'écoute ne lit aucun fichier, ne réveille pas le disque (elle ne voit que ce que les
autres programmes y font), et s'arrête au réveil (ou au bout de 2 jours, ou de 300 accès).

Sommaire :
  arm(device, path, now)   : lance l'écoute juste après la mise en veille ; vrai si elle tourne
  collect(device, path)    : au réveil : [{who, at, count, folders}], le premier arrivé d'abord ; l'écoute s'arrête
                             (relue même si elle a été lancée avant un redémarrage de Jabba)
  disarm(device, path)     : arrête l'écoute (veille refusée, disque relancé par son boîtier)
  parse(output, mount)     : la sortie de l'écoute -> la liste ci-dessus
  interne : LINE, _armed, _run
"""

import collections
import os
import re
import time

from host import commands
from services import disk_trace

# « 03:12:44.512345 jellyfin(1234): RO /srv/r2d2/Films/x.mkv »
LINE = re.compile(r"^(?P<at>\d{2}:\d{2}:\d{2})(?:\.\d+)? (?P<name>.+?)\((?P<pid>\d+)\): \S+ (?P<path>/.*)$")
_armed = set()


def _run(mode, device, path):
    return commands.run_action("disk_watch", mode=mode, device=device, path=path)


def arm(device, path, now=None):
    """Après la mise en veille. fatrace est installé la première fois (une fois par jour au plus s'il échoue)."""
    now = time.time() if now is None else now
    try:
        code = _run("start", device, path)[0]
        if code == 3 and now - disk_trace._state["install_failed"] >= disk_trace.RETRY_INSTALL:
            if commands.run_action("install_fatrace")[0] == 0:
                code = _run("start", device, path)[0]
            else:
                disk_trace._state["install_failed"] = now
    except Exception:  # noqa: BLE001 — sans écoute, le réveil est noté comme avant
        return False
    if code == 0:
        _armed.add(device)
    return code == 0


def parse(output, mount):
    """Par programme (ou outil), dans l'ordre du premier accès : l'heure, le nombre d'accès, les dossiers."""
    containers, first, counts = {}, {}, collections.Counter()
    folders = collections.defaultdict(collections.Counter)
    lines = output.splitlines()
    for line in lines:
        if line.startswith("#PID "):
            _, pid, container = (line.split(" ", 2) + ["-"])[:3]
            containers[pid] = container.strip()
    for line in lines:
        found = LINE.match(line.strip())
        if not found:
            continue
        who = disk_trace._label(found["name"], containers.get(found["pid"]))
        first.setdefault(who, found["at"])
        counts[who] += 1
        path = found["path"]
        relative = os.path.relpath(path, mount) if path.startswith(mount + "/") else path
        parts = [part for part in relative.split("/")[:-1] if part][:2]
        folders[who][" › ".join(parts) or "(racine)"] += 1
    return [
        {"who": who, "at": first[who], "count": counts[who], "folders": [n for n, _ in folders[who].most_common(3)]}
        for who in list(first)[:6]
    ]


def collect(device, path):
    """Au réveil : ce que l'écoute a noté (vide si elle ne tournait pas) ; l'écoute s'arrête."""
    # Pas de test sur _armed : après un redémarrage de Jabba (une mise à jour), l'écoute lancée avant tourne
    # encore sur le serveur ; la relire coûte peu (rien si aucune écoute).
    _armed.discard(device)
    try:
        code, output, _ = _run("read", device, path)
    except Exception:  # noqa: BLE001
        return []
    return parse(output, path) if code == 0 else []


def disarm(device, path):
    if device not in _armed:
        return
    _armed.discard(device)
    try:
        _run("stop", device, path)
    except Exception:  # noqa: BLE001 — l'écoute s'arrêtera seule au bout de 2 jours
        pass
