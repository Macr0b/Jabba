"""Qui a accès à quel outil : par statut (super admins, admins) et/ou compte par compte.

Sans règle, un outil est ouvert à tous les comptes de l'appli. Une règle dit qui le garde :
les statuts cochés, plus les comptes cochés un par un. Le compte du serveur (super admin
principal) a toujours accès à tout : on ne peut pas s'enfermer dehors.

Ce que la règle change :
  - les outils de l'appli (Mémoire d'atelier, Vidéothèque) : le serveur refuse leurs données ;
  - tous les outils : ils disparaissent de l'Établi, des Favoris et de l'accueil.
Un outil à part (Immich, Jellyfin…) a sa propre adresse et son propre compte : c'est sa page de
connexion qui le ferme vraiment ; Jabba, lui, ne le montre plus et ne donne plus ses identifiants.

Fichier : acces-outils.json → {outil: {"ranks": ["super", "admin"], "accounts": ["identifiant", …]}}

Sommaire :
  RANKS                     : les statuts qu'on peut cocher
  rules()                   : toutes les règles
  can_use(session, tool)    : vrai si ce compte peut ouvrir cet outil
  require(request, tool)    : à appeler au début des routes d'un outil (403 sinon)
  visible(request, items)   : garde seulement les outils (dicts avec "id") que ce compte peut ouvrir
  set_rule(tool, everyone, ranks, accounts, who) : enregistre (ou retire) la règle d'un outil
  interne : _path, _read, _write
"""

import os
import threading

from fastapi import HTTPException

from security import accounts, guard
from services import activity_log, json_files

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
RANKS = {"super": "Super admins", "admin": "Admins"}
_lock = threading.Lock()


def _path():
    return os.path.join(DATA_DIR, "acces-outils.json")


def _read():
    return json_files.load(_path(), {}) or {}


def _write(data):
    json_files.save(_path(), data)


def rules():
    return _read()


def can_use(session, tool):
    if not session:
        return False
    rule = _read().get(tool)
    if rule is None or session.get("username") == guard.hostname():
        return True
    return session.get("rank") in rule.get("ranks", []) or session.get("username") in rule.get("accounts", [])


def require(request, tool):
    session = guard.require_admin(request)
    if not can_use(session, tool):
        raise HTTPException(403, "Tu n'as pas accès à cet outil : demande à un super admin.")
    return session


def visible(request, items):
    session = getattr(request.state, "session", None)
    data = _read()
    if not data:
        return items
    return [item for item in items if item.get("id") not in data or can_use(session, item["id"])]


def set_rule(tool, everyone, ranks=(), accounts_list=(), who=None):
    """`everyone` : plus de règle. Sinon, statuts et comptes vérifiés ; ValueError si l'un est inconnu."""
    if not isinstance(tool, str) or not tool or len(tool) > 60:
        raise ValueError("Outil inconnu")
    ranks = sorted(set(ranks or []))
    names = sorted({str(name).strip().lower() for name in accounts_list or []})
    if any(rank not in RANKS for rank in ranks):
        raise ValueError("Statut inconnu")
    if any(accounts.find(name) is None for name in names):
        raise ValueError("Compte inconnu")
    with _lock:
        data = _read()
        if everyone:
            data.pop(tool, None)
        else:
            data[tool] = {"ranks": ranks, "accounts": names}
        _write(data)
    summary = "tout le monde" if everyone else ", ".join([RANKS[rank] for rank in ranks] + names) or "personne"
    activity_log.record("tool", f"Accès à {tool} : {summary}", who)
    return data.get(tool)
