"""Un dossier a-t-il pu changer depuis la dernière fois ? Répondu sans toucher au disque.

Relire un dossier (ses fichiers, leurs dates) réveille un disque endormi et l'use pour rien quand rien
n'a bougé. Linux tient pour chaque disque un compteur de ce qu'on y a écrit (/sys/dev/block/…/stat) et
la liste de ce qui est monté (/proc/self/mountinfo) : tout est en mémoire, rien n'est lu sur le disque.
- Aucune écriture depuis la dernière fois, même montage : rien n'a pu arriver, on ne relit pas.
- Disque rebranché (nouveau montage) ou écrit : on relit.
- Un dossier qu'on ne sait pas suivre (réseau, système de fichiers sans disque) : on relit, comme avant.

Sommaire :
  signature(path)        : (montage, disque, secteurs écrits) du dossier, ou None si on ne sait pas
  changed(key, path)     : vrai si le dossier a pu changer depuis le dernier appel avec cette clé
  forget(key)            : la prochaine fois, on relit (bouton « Synchroniser »)
  mount_of(path)         : (identifiant du montage, « majeur:mineur ») du dossier, lus en mémoire
  interne : _unescape, _written, _SEEN, MOUNTINFO, SYS_BLOCK
"""

import os
import threading

MOUNTINFO = "/proc/self/mountinfo"
SYS_BLOCK = "/sys/dev/block"
_SEEN = {}  # clé -> dernière signature vue
_LOCK = threading.Lock()


def _unescape(text):
    """/proc/self/mountinfo écrit les espaces et autres caractères en octal (\\040)."""
    return text.encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")


def mount_of(path):
    """Le montage qui porte ce dossier : (identifiant du montage, « majeur:mineur »), le plus précis."""
    best = None
    try:
        with open(MOUNTINFO) as file:
            lines = file.read().splitlines()
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) < 5:
            continue
        point = _unescape(fields[4])
        inside = path == point or path.startswith(point.rstrip("/") + "/")
        if inside and (best is None or len(point) >= len(best[0])):
            best = (point, fields[0], fields[2])
    return best and best[1:]


def _written(device):
    """Secteurs écrits sur ce disque (ou cette partition) depuis son branchement, ou None."""
    try:
        with open(os.path.join(SYS_BLOCK, device, "stat")) as file:
            return int(file.read().split()[6])
    except (OSError, IndexError, ValueError):
        return None


def signature(path):
    if not path:
        return None
    found = mount_of(os.path.abspath(path))
    if not found or found[1].startswith("0:"):  # 0:… : pas un disque (réseau, mémoire, superposition)
        return None
    written = _written(found[1])
    return None if written is None else (found[0], found[1], written)


def changed(key, path):
    current = signature(path)
    with _LOCK:
        before = _SEEN.get(key)
        _SEEN[key] = current
    return current is None or current != before


def forget(key):
    with _LOCK:
        _SEEN.pop(key, None)
