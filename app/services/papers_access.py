"""Papiers : qui voit quel document. Par défaut, tous ceux qui ont accès à Papiers (Établi › Accès) ;
un document peut être réservé à certaines personnes (« Moi seulement », « Moi et Camille »).

Les personnes sont des comptes Jabba (le nom de connexion), pas des appareils : deux comptes sur un même
téléphone ne voient pas les mêmes papiers. Celui qui réserve devient le propriétaire : lui seul (ou le
compte du serveur) peut changer la liste, et il y reste toujours.
Un document réservé quitte « Mes dossiers » : son fichier est rangé dans les données privées de Jabba
(PRIVATE_DIR, sauvegardé avec elles), hors de Fichiers et de Nextcloud. Les autres ne le voient nulle part :
liste, recherche, adresse, semblables, export, envois groupés, rappels, journal.

Sommaire :
  PRIVATE_DIR, PRIVATE_PREFIX
  who(request)                    : le compte Jabba de la requête (nom de connexion)
  can_see(document, login)        : vrai si ce compte voit ce document
  can_change(document, login)     : vrai s'il peut changer la liste (propriétaire, ou compte du serveur)
  clean_visible(value, login)     : la liste vérifiée (None : tout le monde) ; ValueError sinon
  combined(documents)             : la liste d'un document fait à partir d'autres (copie, fusion, morceaux)
  people(login)                   : les comptes qui ont Papiers, pour choisir (lui en premier)
  devices(logins)                 : leurs connexions Tailscale (pour leur envoyer une alerte)
  in_guest_folder(real)           : un dossier lu par les invités du Wi-Fi (refusé pour les papiers)
  is_private(document) / private_path(document) : rangé à part ? où ?
"""

import os

from security import accounts, guard, tool_access

MAX_PEOPLE = 20
PRIVATE_DIR = os.path.join(os.environ.get("JABBA_DATA", "/data"), "papiers-reserves")
PRIVATE_PREFIX = "@réservé/"


def who(request):
    session = getattr(request.state, "session", None) or {}
    return session.get("username") or ""


def can_see(document, login):
    """Le compte du serveur voit tout (comme pour les accès aux outils) : personne ne peut cacher un papier
    au propriétaire du serveur, ni l'en exclure pour de bon."""
    visible = document.get("visible_to")
    return not visible or login in visible or (bool(login) and login == guard.hostname())


def can_change(document, login):
    if not document.get("visible_to"):
        return True
    return login in (document.get("owner"), guard.hostname())


def people(login):
    found = []
    for account in accounts.list_accounts()["accounts"]:
        session = {"username": account["username"], "rank": account["rank"]}
        if tool_access.can_use(session, "papiers"):
            found.append({"login": account["username"], "name": account.get("name") or account["username"]})
    owner = guard.hostname()
    if owner and all(person["login"] != owner for person in found):
        found.append({"login": owner, "name": owner})
    found.sort(key=lambda person: (person["login"] != login, person["name"].lower()))
    return found


def clean_visible(value, login):
    if value in (None, "", []):
        return None
    if not isinstance(value, list) or len(value) > MAX_PEOPLE or not all(isinstance(v, str) for v in value):
        raise ValueError("Liste de personnes invalide.")
    known = {person["login"] for person in people(login)}
    chosen = sorted({login, *value})
    if any(person not in known and person != login for person in chosen):
        raise ValueError("Cette personne n'a pas accès à Papiers.")
    return chosen


def combined(documents):
    """Un document fait d'autres : réservé à ceux qui voyaient chacun des réservés (aucun : à tous)."""
    lists = [set(d["visible_to"]) for d in documents if d.get("visible_to")]
    return sorted(set.intersection(*lists)) if lists else None


def devices(logins):
    """Les connexions Tailscale de ces comptes : c'est par elles que les alertes arrivent aux appareils."""
    wanted = set(logins)
    return {
        account["tailscale"]
        for account in accounts.list_accounts()["accounts"]
        if account["username"] in wanted and account.get("tailscale")
    }


def in_guest_folder(real):
    """Vrai si ce dossier est (ou est dans) le dossier que lisent les invités du Wi-Fi : on n'y range ni n'y
    copie aucun papier."""
    from services import guests

    folders = [guests.GUEST_FOLDER] + [f.get("path", "") for f in guests.read().get("folders", [])]
    real = os.path.realpath(real)
    return any(
        folder and (real == os.path.realpath(folder) or real.startswith(os.path.realpath(folder) + os.sep))
        for folder in folders
    )


def is_private(document):
    return str(document.get("path", "")).startswith(PRIVATE_PREFIX)


def private_path(document):
    """Le fichier d'un document réservé, toujours sous PRIVATE_DIR (le nom vient de Jabba, jamais d'ailleurs)."""
    relative = str(document["path"])[len(PRIVATE_PREFIX) :]
    path = os.path.realpath(os.path.join(PRIVATE_DIR, relative))
    if not path.startswith(os.path.realpath(PRIVATE_DIR) + os.sep):
        raise KeyError("fichier du document")
    return path
