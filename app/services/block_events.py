"""Branchements de disques : Linux prévient, Jabba n'a plus à demander toutes les 15 secondes.

Le noyau annonce chaque disque branché, débranché ou changé (un message « uevent », celui qu'écoute
udev). Jabba écoute ces annonces : la recherche des disques (services/auto_disks.scan_disks) ne tourne
plus qu'après un branchement, plus une fois toutes les 10 minutes par sécurité. Entre deux, aucun
programme lancé, aucun disque lu. Si l'écoute n'est pas possible, Jabba revient à l'ancienne façon.

Sommaire :
  start()          : lance l'écoute (une fois), dans un fil à part
  parse(message)   : les champs d'une annonce du noyau ({"ACTION": "add", "SUBSYSTEM": "block"…})
  concerns(fields) : l'annonce parle-t-elle d'un disque ?
  due(now)         : faut-il chercher les disques à ce tour-ci ?
  noticed(now)     : une annonce vient d'arriver (aussi appelé par les tests)
  interne : _listen, STATE, SETTLE, AGAIN, SAFETY
"""

import socket
import threading
import time

NETLINK_KOBJECT_UEVENT = 15
SETTLE = 3  # udev finit de décrire le disque (étiquette, identifiant) juste après l'annonce
AGAIN = 20  # un second passage : un disque lent à s'annoncer en entier
SAFETY = 600
STATE = {"listening": False, "started": False, "event": None, "again": None, "last": 0.0}
_LOCK = threading.Lock()


def parse(message):
    fields = {}
    for part in message.split(b"\0")[1:]:
        key, _, value = part.partition(b"=")
        if key:
            fields[key.decode("ascii", "replace")] = value.decode("utf-8", "replace")
    return fields


def concerns(fields):
    return fields.get("SUBSYSTEM") == "block" and fields.get("ACTION") in ("add", "remove", "change")


def noticed(now=None):
    now = time.time() if now is None else now
    with _LOCK:
        STATE["event"] = now
        STATE["again"] = now + AGAIN


def _listen(sock):
    while True:
        try:
            message = sock.recv(65536)
        except OSError:
            STATE["listening"] = False
            return
        if concerns(parse(message)):
            noticed()


def start():
    if STATE["started"]:
        return
    STATE["started"] = True
    try:
        sock = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, NETLINK_KOBJECT_UEVENT)
        sock.bind((0, 1))  # groupe 1 : les annonces du noyau
    except (OSError, AttributeError):
        return  # pas d'écoute possible : due() revient à chaque tour
    STATE["listening"] = True
    threading.Thread(target=_listen, args=(sock,), daemon=True, name="branchements").start()


def due(now=None):
    now = time.time() if now is None else now
    with _LOCK:
        if not STATE["listening"]:
            STATE["last"] = now
            return True
        for key in ("event", "again"):
            if STATE[key] is not None and now >= STATE[key] + (SETTLE if key == "event" else 0):
                STATE[key] = None
                STATE["last"] = now
                return True
        if now - STATE["last"] >= SAFETY:
            STATE["last"] = now
            return True
    return False
