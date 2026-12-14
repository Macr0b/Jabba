"""L'espace des comptes Nextcloud : prévenir avant que ça bloque, et dire pourquoi quand ça bloque.

Un compte plein ne peut plus rien envoyer, et l'appli Nextcloud dit seulement « synchronisation impossible ».
Nextcloud ne note pas ces refus dans son journal (il les range parmi les erreurs sans gravité) : Jabba suit donc
l'espace de chaque compte actif, toutes les 10 minutes (une commande occ par compte, rien de lu sur les disques).
- Presque plein (90 %, ou moins de 500 Mo de libre) : un gros fichier risque de ne plus passer.
- Plein (moins de 50 Mo de libre) : plus rien ne passe, ni envoi ni synchronisation.
À chaque niveau atteint, une fois : une notification Nextcloud au compte (elle s'affiche dans l'appli de
l'ordinateur, du téléphone et sur le site), qui dit pourquoi et quoi faire ; et une alerte aux super admins de
Jabba (« Plein » seulement), avec un lien vers Comptes pour lui donner plus d'espace. Repassé sous 85 %,
le compte pourra être prévenu de nouveau.

Sommaire :
  RESET                : repassé sous 85 %, un compte pourra être prévenu de nouveau
  (les niveaux : nextcloud_accounts.space_level)
  watch()              : toutes les 10 minutes (watchers.py)
  interne : FILE, _storage, _tell_account, _tell_admins, _gigabytes
"""

import json
import os

from host import commands
from security import guard
from services import activity_log, json_files, nextcloud_accounts, notifications

FILE = os.path.join(os.environ.get("JABBA_DATA", "/data"), "nuage-espace.json")
RESET = 0.85


def _gigabytes(size):
    return f"{size / 1024**3:.1f} Go".replace(".", ",")


def _storage(user_id):
    code, output, _ = commands.occ(["user:info", user_id, "--output=json"])
    if code != 0:
        return None
    try:
        storage = json.loads(output).get("storage") or {}
    except ValueError:
        return None
    used, quota = storage.get("used") or 0, storage.get("quota")
    return used, (quota if isinstance(quota, (int, float)) and quota > 0 else None)


def _tell_account(user_id, current, used, quota):
    if current == "full":
        subject = "Ton espace est plein : tes fichiers ne se synchronisent plus"
        text = (
            f"Tu utilises {_gigabytes(used)} sur {_gigabytes(quota)}. Tant qu'il n'y a pas de place, rien ne peut "
            "être envoyé : l'appli affiche « synchronisation impossible ». Supprime des fichiers (et vide la "
            "corbeille de Nextcloud), ou demande plus d'espace à l'admin du serveur."
        )
    else:
        subject = "Ton espace est presque plein"
        text = (
            f"Tu utilises {_gigabytes(used)} sur {_gigabytes(quota)}. Il reste {_gigabytes(quota - used)} : un gros "
            "fichier pourrait ne plus passer, et la synchronisation s'arrêterait. Fais de la place, ou demande plus "
            "d'espace à l'admin du serveur."
        )
    commands.occ(["notification:generate", user_id, subject, "--long-message", text])


def _tell_admins(user_id, name, used, quota):
    notifications.send(
        "accounts",
        f"Compte Nextcloud plein : {name}",
        f"{name} utilise {_gigabytes(used)} sur {_gigabytes(quota)} : ses envois et sa synchronisation échouent. "
        "Tu peux lui donner plus d'espace dans Comptes.",
        "/#/nuage",
        family="cloud",
        recipients=guard.super_admin_logins(),
    )


def watch():
    code, output, _ = commands.occ(["user:list", "--limit=0", "--output=json"])
    if code != 0:
        return  # Nextcloud absent ou arrêté
    try:
        names = json.loads(output or "{}")
    except ValueError:
        return
    told = json_files.load(FILE)
    for user_id, name in names.items():
        name = name if isinstance(name, str) else (name or {}).get("display_name") or user_id
        found = _storage(user_id)
        if not found:
            continue
        used, quota = found
        nextcloud_accounts.USAGE_CACHE["v"][user_id] = used
        current = nextcloud_accounts.space_level(used, quota)
        before = told.get(user_id)
        if current and current != before and not (current == "near" and before == "full"):
            _tell_account(user_id, current, used, quota)
            if current == "full":
                _tell_admins(user_id, name, used, quota)
                activity_log.record(
                    "cloud", f"Compte Nextcloud {user_id} plein ({_gigabytes(used)} sur {_gigabytes(quota)})"
                )
            told[user_id] = current
        elif before and (not quota or used < RESET * quota):
            told.pop(user_id)  # de nouveau de la place : il pourra être prévenu une autre fois
    json_files.save(FILE, {user: value for user, value in told.items() if user in names})
