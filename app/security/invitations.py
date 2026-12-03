"""Liens d'invitation : un lien à copier et envoyer, et la personne crée elle-même son compte Jabba.

Comme les invitations des services en ligne : un lien par personne, valable 7 jours, qui ne sert qu'une fois.
Plus de mot de passe provisoire à transmettre : la personne choisit le sien (règles habituelles).
Le lien porte un code tiré au hasard (256 bits) ; Jabba n'en garde que l'empreinte : même avec ses
fichiers, on ne peut pas refaire un lien. Le rang est choisi par celui qui invite (admin ; super admin
seulement par un super admin), et la personne arrive avec ce rang-là.

Sommaire :
  LIFETIME, LIMIT                     : 7 jours ; 20 invitations en attente au plus
  create(rank, label, by, actor_role) : nouvelle invitation ; renvoie {id, code, exp} (le code, une seule fois)
  pending()                           : les invitations pas encore servies, pas expirées
  describe(code)                      : {by, rank, exp} d'un lien valable, sinon None
  redeem(code, username, name, password, tailscale, forbidden) : crée le compte ; le lien est usé
  cancel(iid)                         : annule une invitation
  interne : _hash, _read, _write, _find, _lock, FILE, CODE
"""

import hashlib
import os
import re
import secrets
import threading
import time

from security import accounts
from services import json_files

FILE = os.path.join(os.environ.get("JABBA_DATA", "/data"), "invitations.json")
LIFETIME = 7 * 86400
LIMIT = 20
CODE = re.compile(r"[A-Za-z0-9_-]{43}")
_lock = threading.Lock()


def _hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


def _read():
    now = time.time()
    entries = json_files.load(FILE, {}).get("invitations", [])
    return [entry for entry in entries if entry["exp"] > now and not entry.get("used")]


def _write(entries):
    json_files.save(FILE, {"invitations": entries}, private=True)


def create(rank, label, by, actor_role):
    if rank not in accounts.ROLES:
        raise accounts.Refusal(400, "Rang inconnu.")
    if rank == "super" and actor_role != "super":
        raise accounts.Refusal(403, "Seul un super admin peut inviter un super admin.")
    code = secrets.token_urlsafe(32)
    entry = {
        "id": secrets.token_hex(4),
        "hash": _hash(code),
        "rank": rank,
        "label": str(label or "").strip()[:60],
        "by": by,
        "created": int(time.time()),
        "exp": int(time.time() + LIFETIME),
    }
    with _lock:
        entries = _read()
        if len(entries) >= LIMIT:
            raise accounts.Refusal(409, f"Déjà {LIMIT} invitations en attente : annule celles qui ne servent plus.")
        _write([*entries, entry])
    return {"id": entry["id"], "code": code, "exp": entry["exp"]}


def pending():
    return [{key: entry[key] for key in ("id", "rank", "label", "by", "created", "exp")} for entry in _read()]


def _find(entries, code):
    if not isinstance(code, str) or not CODE.fullmatch(code):
        return None
    wanted = _hash(code)
    return next((entry for entry in entries if secrets.compare_digest(entry["hash"], wanted)), None)


def describe(code):
    entry = _find(_read(), code)
    return entry and {"by": entry["by"], "rank": entry["rank"], "exp": entry["exp"]}


def redeem(code, username, name, password, tailscale, forbidden):
    with _lock:
        entries = _read()
        entry = _find(entries, code)
        if not entry:
            raise accounts.Refusal(410, "Ce lien d'invitation n'est plus valable : demande-en un nouveau.")
        account, _ = accounts.create(
            username, name, entry["rank"], tailscale, f"invitation de {entry['by']}", "super", forbidden, password
        )
        _write([other for other in entries if other is not entry])  # le lien ne sert qu'une fois
    return account, entry


def cancel(iid):
    with _lock:
        entries = _read()
        kept = [entry for entry in entries if entry["id"] != iid]
        if len(kept) == len(entries):
            raise accounts.Refusal(404, "Invitation introuvable.")
        _write(kept)
