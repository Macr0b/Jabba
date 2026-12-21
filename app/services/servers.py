"""Mes serveurs : passer d'un serveur Jabba à l'autre depuis la même appli (le serveur de la maison, celui d'un fablab…).

Chaque serveur reste à part : ses comptes, ses connexions, ses données. La liste n'est qu'un raccourci : choisir un
autre serveur ouvre son adresse (la connexion se fait chez lui, comme d'habitude). Rien ne passe d'un serveur à
l'autre. Chaque serveur a sa couleur, montrée à côté de son nom, pour toujours savoir où l'on est.

Trouver les autres : Jabba liste les appareils de ton réseau Tailscale (y compris ceux qu'on t'a partagés) ; ton
navigateur demande à chacun s'il est un Jabba (/api/hello, sans rien d'autre que son nom et sa couleur).

Sommaire :
  COLORS, LIMIT
  listing(own_name)          : {own: {name, color}, servers: [{name, url, color}]}
  add(url, name, color, who) : ajoute un serveur (adresse https vérifiée), 10 au plus
  remove(url, who)           : le retire de la liste
  set_color(color, who)      : la couleur de ce serveur-ci
  peers()                    : les appareils du réseau Tailscale où chercher un Jabba : [{name, url}]
  clean_url(text)            : l'adresse https d'un serveur (sans chemin), sinon ValueError
  interne : FILE, _read, _write
"""

import json
import os
import re

import config
from host import commands
from services import activity_log, json_files

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "serveurs.json")
COLORS = ("vert", "bleu", "orange", "violet", "rose", "gris")
LIMIT = 10
HOST = re.compile(r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+")


def _read():
    data = json_files.load(FILE, {}) or {}
    return {"color": "vert", "servers": [], **data}


def _write(data):
    json_files.save(FILE, data)


def clean_url(text):
    value = str(text or "").strip().lower().rstrip("/")
    value = value if value.startswith("https://") else "https://" + value.removeprefix("http://")
    host = value.removeprefix("https://")
    if not HOST.fullmatch(host):
        raise ValueError("Adresse refusée : colle l'adresse du serveur, par exemple https://serveur.exemple.ts.net")
    return value


def listing(own_name):
    data = _read()
    return {"own": {"name": own_name, "color": data["color"]}, "servers": data["servers"]}


def add(url, name, color, who):
    data = _read()
    url = clean_url(url)
    if any(server["url"] == url for server in data["servers"]):
        raise ValueError("Ce serveur est déjà dans la liste.")
    if len(data["servers"]) >= LIMIT:
        raise ValueError(f"{LIMIT} serveurs au plus.")
    label = str(name or "").strip()[:40] or url.removeprefix("https://").split(".")[0]
    data["servers"].append({"name": label, "url": url, "color": color if color in COLORS else "gris"})
    _write(data)
    activity_log.record("system", f"Mes serveurs : {label} ajouté", who)
    return data["servers"]


def remove(url, who):
    data = _read()
    data["servers"] = [server for server in data["servers"] if server["url"] != url]
    _write(data)
    activity_log.record("system", "Mes serveurs : un serveur retiré de la liste", who)
    return data["servers"]


def set_color(color, who):
    if color not in COLORS:
        raise ValueError("Couleur inconnue.")
    _write({**_read(), "color": color})
    activity_log.record("system", f"Couleur de ce serveur : {color}", who)


def peers():
    if config.DEMO:
        return [{"name": "serveur-fablab", "url": "https://serveur-fablab.exemple.ts.net"}]
    code, output, _ = commands.run_action("tailscale_devices")
    if code != 0:
        return []
    found = []
    for peer in (json.loads(output).get("Peer") or {}).values():
        dns = (peer.get("DNSName") or "").rstrip(".")
        if dns and peer.get("Online") and (peer.get("OS") or "").lower() == "linux":
            found.append({"name": peer.get("HostName") or dns.split(".")[0], "url": "https://" + dns})
    return found
