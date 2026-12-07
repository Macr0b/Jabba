"""Papiers : qui voit quel document. Par défaut, tous ceux qui ont accès à Papiers (Établi › Accès) ;
un document peut être réservé à certaines personnes (« Moi seulement », « Moi et Camille ») : les autres ne
le voient nulle part — ni dans la liste, ni dans la recherche, ni par son adresse, ni dans les documents
semblables ou les envois groupés. Celui qui réserve est toujours dans la liste : on ne s'enferme pas dehors.

Sommaire :
  can_see(document, login)        : vrai si ce compte voit ce document
  clean_visible(value, login)     : la liste vérifiée (None : tout le monde) ; ValueError sinon
  people(login)                   : les comptes qui ont Papiers, pour choisir (lui en premier)
"""

from security import accounts, guard, tool_access

MAX_PEOPLE = 20


def can_see(document, login):
    visible = document.get("visible_to")
    return not visible or login in visible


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
