"""Qui réveille un disque, même pour une lecture très courte : pendant qu'il dort, le noyau note chaque demande
envoyée à ce disque, avec le programme qui la fait (host/scripts/disk_watch.sh, événement block_rq_issue). Au
réveil, Jabba relit ces notes : le premier programme de la liste est celui qui l'a réveillé, à la seconde près.

Ça marche quel que soit le format du disque (exFAT compris, que fatrace ne sait pas écouter), sans rien installer
et sans programme qui tourne pendant la veille. Aucun fichier n'est lu ; on ne voit pas le dossier touché, mais
on voit ce qui a vraiment fait tourner le disque (une lecture servie depuis la mémoire ne compte pas).

Sommaire :
  OWN, CHECKS, HINTS, LINE
  arm(device, path, now)   : commence à noter, juste après la mise en veille ; vrai si le noyau le permet
  collect(device, path)    : au réveil : [{who, at, count}], le premier arrivé d'abord (at : secondes epoch) ;
                             l'écoute s'arrête (relue même si elle a été lancée avant un redémarrage de Jabba)
  disarm(device, path)     : arrête l'écoute (veille refusée, disque relancé par son boîtier)
  parse(output)            : la sortie de la lecture -> la liste ci-dessus (les simples contrôles en dernier)
  interne : _armed, _run, _label
"""

import re

from host import commands
from services import disk_trace

# Les ordres de Jabba lui-même (mise en veille, « dort-il ? ») : jamais le réveilleur.
OWN = {"hdparm", "smartctl", "sg_start", "sdparm", "sg_raw"}
# Ceux qui demandent seulement « dors-tu ? » ou l'état de santé (sans faire tourner le disque, et sans compter
# comme une lecture) : jamais le réveilleur quand un autre programme suit ; mis en fin de liste.
CHECKS = {"smartd": "le contrôle de santé (smartd)"}
# Un programme sûr -> son outil, quand son conteneur n'est plus là pour le dire.
HINTS = {"restic": "Sauvegarde", "clamd": "Antivirus", "clamscan": "Antivirus", "smbd": "Partage réseau"}
# « dd-1901713 [000] ..... 556179.406545: block_rq_issue: 8,32 RS 4096 () 0 + 8 be,0,4 [dd] »
LINE = re.compile(
    r"^\s*(?P<task>.+?)-(?P<pid>\d+)\s+\[\d+\]\s+\S+\s+(?P<ts>\d+\.\d+): block_rq_issue: .*\[(?P<comm>[^\]]*)\]\s*$"
)
_armed = set()


def _run(mode, device, path):
    return commands.run_action("disk_watch", mode=mode, device=device, path=path)


def _label(comm, container):
    if comm in CHECKS:
        return CHECKS[comm]
    if comm.startswith("kworker"):
        return "le système (écriture en attente)"
    if container not in ("", "-", None):
        return disk_trace._label(comm, container)
    return HINTS.get(comm, comm)


def arm(device, path, now=None):
    """Après la mise en veille. Faux si le noyau ne le permet pas (le réveil est alors noté comme avant)."""
    try:
        code = _run("start", device, path)[0]
    except Exception:  # noqa: BLE001 — sans écoute, le réveil est noté comme avant
        return False
    if code == 0:
        _armed.add(device)
    return code == 0


def parse(output):
    """Par programme (ou outil), dans l'ordre de sa première demande : l'heure (epoch) et le nombre de demandes."""
    clock = None  # (secondes depuis le démarrage, secondes epoch) au moment de la lecture
    containers = {}
    events = []
    for line in output.splitlines():
        if line.startswith("#NOW "):
            parts = line.split()
            clock = (float(parts[1]), float(parts[2]))
        elif line.startswith("#PID "):
            _, pid, container = (line.split(" ", 2) + ["-"])[:3]
            containers[pid] = container.strip()
        else:
            found = LINE.match(line)
            if found and found["comm"] not in OWN:
                events.append(found)
    found_by = {}
    for event in events:
        who = _label(event["comm"], containers.get(event["pid"]))
        entry = found_by.setdefault(who, {"who": who, "at": None, "count": 0})
        entry["count"] += 1
        if entry["at"] is None and clock:
            entry["at"] = int(clock[1] - (clock[0] - float(event["ts"])))
    checks = set(CHECKS.values())
    return sorted(found_by.values(), key=lambda entry: entry["who"] in checks)[:6]


def collect(device, path):
    """Au réveil : ce que le noyau a noté (vide si rien ne l'écoutait) ; l'écoute s'arrête."""
    _armed.discard(device)
    try:
        code, output, _ = _run("read", device, path)
    except Exception:  # noqa: BLE001
        return []
    return parse(output) if code == 0 else []


def disarm(device, path):
    if device not in _armed:
        return
    _armed.discard(device)
    try:
        _run("stop", device, path)
    except Exception:  # noqa: BLE001 — l'écoute se refera à la prochaine mise en veille
        pass
