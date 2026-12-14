"""Comptes Nextcloud, gérés depuis Jabba (façon cloud de fichiers).

- Inscription libre (appli Nextcloud « Registration ») : le compte est créé
  désactivé et attend la validation d'un super admin dans Jabba.
- Chaque compte a un espace (quota) : 5 Go par défaut. Les admins le changent,
  sans dépasser le plafond fixé par le super admin. Tout est noté au Journal.
- Dossiers communs (appli Nextcloud « Team folders », ex-« Group folders ») :
  visibles par tous les membres ou par un groupe, en lecture seule, en dépôt
  (ajouter et modifier, sans supprimer) ou en accès complet.

Tout passe par `occ`, la commande d'administration de Nextcloud. Ce module ne
connaît que la fonction `occ(args, input_text=None, timeout=60) -> (code, sortie, erreur)`.

Sommaire :
  CloudError                   : le refus de Nextcloud, avec sa phrase
  read                         : ce que Jabba note sur les comptes (plafond, inscriptions déjà signalées, rangs)
  write                        : enregistre ces notes
  to_bytes                     : « 5 GB », « 500 MB », « none » (illimité) → octets, ou None si illimité
  space_level                  : « near » (presque plein), « full » (plein) ou None ; NEAR, NEAR_FREE, FULL_FREE
  quota_text                   : nombre de Go → texte pour Nextcloud (« 5 GB »), ou « none » si illimité
  overview                     : nextcloud joignable ? Applis installées ? Réglages en place ?
  accounts                     : tous les comptes, avec leur état (actif, en attente, suspendu), groupes et espace
  refresh_usage                : l'espace utilisé par chaque compte (une commande par compte : fait à part, en fond)
  groups                       : les groupes et leurs membres (sauf admin)
  team_folders                 : les dossiers d'équipe, leurs groupes et leurs droits
  occ_or_fail                  : une commande occ, ou CloudError si Nextcloud refuse
  set_up                       : installe les deux applis Nextcloud et pose les réglages : inscription validée par un admin, membres, 5 Go
  charter                      : la charte montrée à l'inscription
  set_charter                  : change la charte (une ligne, longueur bornée), ou la retire
  set_default_quota            : l'espace donné par défaut aux nouveaux comptes
  reserve_disks_for_admins     : les disques branchés au serveur (stockages externes de Nextcloud) sont réservés aux admins
  approve                      : accepte une inscription : compte ouvert et membre du groupe des membres
  suspend                      : suspend ou rouvre un compte
  delete                       : supprime un compte et ses fichiers
  set_quota                    : l'espace d'un compte
  add                          : compte créé par un admin (pas d'inscription) : actif tout de suite, membre de « Tous »
  set_password                 : change le mot de passe d'un compte
  occ_with_password            : une commande occ qui reçoit un mot de passe par l'entrée, jamais dans la ligne
  set_group_member             : ajoute ou retire un compte d'un groupe
  create_group                 : crée un groupe (nom vérifié)
  delete_group                 : supprime un groupe (sauf admin, membres et rangs)
  create_team_folder           : crée un dossier d'équipe et rend son numéro
  set_team_folder_access       : mode : read, drop ou full (lecture, dépôt, complet) ; ou None pour retirer l'accès au groupe
  set_team_folder_quota        : l'espace d'un dossier d'équipe (ou sans limite)
  rename_team_folder           : renomme un dossier d'équipe
  delete_team_folder           : supprime un dossier d'équipe et son contenu
  ranks_of                     : les rangs, du plus bas au plus haut : [{id, nom}]
  rank_name                    : le nom d'un rang
  wanted_groups                : groupes de rang dont `uid` doit faire partie (son rang et ceux en dessous)
  sync_ranks                   : met les groupes Nextcloud en accord avec les rangs (après un changement de rang, d'ordre, ou l'option)
  create_rank                  : crée un rang (un groupe Nextcloud caché derrière un nom)
  delete_rank                  : supprime un rang ; ses membres descendent d'un cran
  refresh_usage_in_background  : remet à jour l'espace utilisé par chacun, en fond, au plus toutes les 10 minutes
  watch_signups                : nouvelle inscription en attente : alerte aux super admins (une fois par compte)
  describe_group               : nom lisible d'un groupe pour le Journal : « tous les membres », « rang Gérant et au-dessus »…
  interne : _occ_json
"""

import json
import os
import re
import threading
import time

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "nuage.json")
MEMBERS_GROUP = "membres"
APPS = ("registration", "groupfolders")
MODES = {  # droits Nextcloud : lire 1, modifier 2, créer 4, supprimer 8, partager 16
    "read": (["read"], "Lecture seule", "Voir et télécharger."),
    "drop": (["read", "write"], "Dépôt", "Voir, ajouter et modifier, sans rien supprimer."),
    "full": (["read", "write", "share", "delete"], "Accès complet", "Tout faire, y compris supprimer et partager."),
}
MODES_BY_PERMISSIONS = {1: "read", 7: "drop", 31: "full", 15: "full", 23: "drop"}
GIGABYTE = 1024**3
# Charte affichée sur le formulaire d'inscription (modifiable dans Jabba).
CHARTER_MAX = 1500
DEFAULT_CHARTER = (
    "Ce service est hébergé par un particulier, sur son propre serveur, et chaque compte est validé à la main. "
    "L'administrateur peut techniquement accéder aux fichiers stockés ici : il s'engage à ne pas le faire, "
    "sauf à ta demande ou par obligation légale. Pour des fichiers vraiment privés, chiffre-les toi-même avec "
    "Cryptomator (cryptomator.org) : personne d'autre ne pourra les lire, l'administrateur non plus. "
    "Tout est sauvegardé chaque nuit, mais garde ta propre copie de ce qui compte. "
    "Tu peux demander à tout moment la suppression de ton compte et de tes fichiers. "
    "En créant ton compte, tu acceptes cette charte."
)
_lock = threading.RLock()
USAGE_CACHE = {"t": 0, "v": {}}  # identifiant -> octets utilisés (lu à part : une commande par compte)


class CloudError(Exception):
    pass


# ---------------------------------------------------------------- réglages de Jabba
def read():
    state = json_files.load(STATE_FILE)
    state.setdefault("cap_gb", 50)
    state.setdefault("pending_seen", [])  # inscriptions déjà signalées
    return state


def write(state):
    with _lock:
        json_files.save(STATE_FILE, state)


# ---------------------------------------------------------------- tailles
def to_bytes(quantity):
    """« 5 GB », « 500 MB », « none » (illimité) → octets, ou None si illimité."""
    quantity = str(quantity or "").strip()
    if quantity in ("", "none", "default"):
        return None
    match = re.fullmatch(r"([\d.]+)\s*([KMGT]?)i?B?", quantity, re.I)
    if not match:
        return None
    return int(float(match.group(1)) * 1024 ** "_KMGT".index((match.group(2) or "_").upper()))


NEAR, NEAR_FREE, FULL_FREE = 0.90, 500 * 1024**2, 50 * 1024**2


def space_level(used, quota):
    """None, « near » (90 %, ou moins de 500 Mo de libre) ou « full » (moins de 50 Mo) ; illimité : None."""
    if not quota or quota <= 0 or used is None:
        return None
    free = quota - used
    if free <= FULL_FREE:
        return "full"
    if used >= NEAR * quota or free <= NEAR_FREE:
        return "near"
    return None


def quota_text(gigabytes):
    """Nombre de Go → texte pour Nextcloud (« 5 GB »), ou « none » si illimité."""
    if gigabytes is None:
        return "none"
    gigabytes = float(gigabytes)
    return f"{int(gigabytes)} GB" if gigabytes == int(gigabytes) else f"{int(gigabytes * 1024)} MB"


# ---------------------------------------------------------------- lecture
def _occ_json(occ, args, timeout=60):
    code, output, error_output = occ(args + ["--output=json"], timeout=timeout)
    if code != 0:
        raise CloudError((error_output or output).strip()[-300:] or "Nextcloud ne répond pas.")
    try:
        return json.loads(output or "null")
    except ValueError:
        raise CloudError("Réponse de Nextcloud illisible.")


def overview(occ):
    """Nextcloud joignable ? Applis installées ? Réglages en place ?"""
    code, output, _ = occ(["status", "--output=json"], timeout=30)
    if code != 0:
        return {"present": False}
    try:
        status = json.loads(output)
    except ValueError:
        return {"present": False}
    apps = _occ_json(occ, ["app:list"]).get("enabled", {})
    settings = (
        {
            key: occ(["config:app:get", "registration", key])[1].strip()
            for key in ("admin_approval_required", "registered_user_group")
        }
        if "registration" in apps
        else {}
    )
    default = occ(["config:app:get", "files", "default_quota"])[1].strip() or "none"
    return {
        "present": True,
        "version": status.get("versionstring"),
        "apps": {app: app in apps for app in APPS},
        "ready": all(app in apps for app in APPS) and settings.get("admin_approval_required") == "yes",
        "default_quota": default,
    }


def accounts(occ):
    """Tous les comptes, avec leur état (actif, en attente, suspendu), groupes et espace."""
    raw = _occ_json(occ, ["user:list", "--info", "--limit=0"])
    result = []
    for user_id, user in (raw or {}).items():
        pending = False
        if not user.get("enabled"):
            code, output, _ = occ(["user:setting", user_id, "registration", "send_welcome_mail_on_enable"])
            pending = code == 0 and output.strip() == "yes"
        quota = to_bytes(user.get("quota"))
        result.append(
            {
                "id": user_id,
                "name": user.get("display_name") or user_id,
                "email": user.get("email") or "",
                "state": "active" if user.get("enabled") else ("pending" if pending else "suspended"),
                "groups": user.get("groups") or [],
                "admin": "admin" in (user.get("groups") or []),
                "quota": quota,
                "unlimited": quota is None,
                "quota_text": user.get("quota"),
                "used": USAGE_CACHE["v"].get(user_id),
                "level": space_level(USAGE_CACHE["v"].get(user_id), quota),
                "seen": None if user.get("last_seen") in (None, "never") else user.get("last_seen"),
                "created": None if user.get("first_seen") in (None, "never") else user.get("first_seen"),
            }
        )
    result.sort(key=lambda item: ({"pending": 0, "active": 1, "suspended": 2}[item["state"]], item["name"].lower()))
    return result


def refresh_usage(occ, user_ids=None):
    """L'espace utilisé par chaque compte (une commande par compte : fait à part, en fond)."""
    if user_ids is None:
        user_ids = list((_occ_json(occ, ["user:list", "--limit=0"]) or {}).keys())
    for user_id in user_ids:
        code, output, _ = occ(["user:info", user_id, "--output=json"])
        if code == 0:
            try:
                USAGE_CACHE["v"][user_id] = ((json.loads(output).get("storage") or {}).get("used")) or 0
            except ValueError:
                pass
    USAGE_CACHE["t"] = time.time()


def groups(occ):
    raw = _occ_json(occ, ["group:list", "--limit=0"]) or {}
    return [{"id": group, "members": match} for group, match in sorted(raw.items()) if group != "admin"]


def team_folders(occ):
    raw = _occ_json(occ, ["groupfolders:list"]) or []
    if isinstance(raw, dict):
        raw = list(raw.values())
    result = []
    for folder in raw:
        access = folder.get("groups_list") or {
            group: value.get("permissions") if isinstance(value, dict) else value
            for group, value in (folder.get("groups") or {}).items()
        }
        result.append(
            {
                "id": folder["id"],
                "name": folder.get("mountPoint") or folder.get("mount_point"),
                "quota": None if (folder.get("quota") or -3) < 0 else folder["quota"],
                "size": folder.get("size") or 0,
                "access": [
                    {
                        "group": group,
                        "mode": MODES_BY_PERMISSIONS.get(
                            int(permissions),
                            "full" if int(permissions) & 8 else "drop" if int(permissions) & 4 else "read",
                        ),
                    }
                    for group, permissions in sorted(access.items())
                ],
            }
        )
    result.sort(key=lambda folder: folder["name"].lower())
    return result


# ---------------------------------------------------------------- actions
def occ_or_fail(occ, args, input_text=None, timeout=60):
    code, output, error_output = occ(args, input_text=input_text, timeout=timeout)
    if code != 0:
        raise CloudError((error_output or output).strip()[-300:] or "Nextcloud a refusé.")
    return output


def set_up(occ, default_quota_gb=5):
    """Installe les deux applis Nextcloud et pose les réglages : inscription validée par un admin, membres, 5 Go."""
    for app in APPS:
        code, _, _ = occ(["app:enable", app], timeout=120)
        if code != 0:
            occ_or_fail(occ, ["app:install", app], timeout=600)
    code, _, _ = occ(["group:info", MEMBERS_GROUP])
    if code != 0:
        occ_or_fail(occ, ["group:add", "--display-name", "Tous les membres", MEMBERS_GROUP])
    settings = {
        "admin_approval_required": "yes",  # le compte attend la validation
        "registered_user_group": MEMBERS_GROUP,  # et rejoint « Tous les membres »
        "show_fullname": "yes",
        "enforce_fullname": "yes",
        # Pas encore de serveur d'e-mails : on ne vérifie pas l'adresse (à activer avec le domaine).
        "disable_email_verification": "yes",
    }
    for key, value in settings.items():
        occ_or_fail(occ, ["config:app:set", "registration", key, "--value", value])
    occ_or_fail(occ, ["config:app:set", "files", "default_quota", "--value", quota_text(default_quota_gb)])
    if not charter(occ):
        set_charter(occ, DEFAULT_CHARTER)
    reserve_disks_for_admins(occ)


def charter(occ):
    code, output, _ = occ(["config:app:get", "registration", "additional_hint"])
    return output.strip() if code == 0 else ""


def set_charter(occ, text):
    text = " ".join(str(text or "").split())  # une seule ligne : le formulaire n'affiche pas les retours
    if len(text) > CHARTER_MAX:
        raise CloudError(f"Charte trop longue ({CHARTER_MAX} caractères au plus).")
    if text:
        occ_or_fail(occ, ["config:app:set", "registration", "additional_hint", "--value", text])
    else:
        occ(["config:app:delete", "registration", "additional_hint"])


def set_default_quota(occ, gigabytes):
    occ_or_fail(occ, ["config:app:set", "files", "default_quota", "--value", quota_text(gigabytes)])


def reserve_disks_for_admins(occ):
    """Les disques branchés au serveur (stockages externes de Nextcloud) sont réservés aux admins.

    Un stockage externe sans personne de désignée est vu par TOUS les comptes : avant qu'un
    nouveau compte puisse entrer, chaque disque encore ouvert à tous est réservé au groupe admin.
    Un disque déjà réservé à des personnes ou des groupes précis n'est pas touché."""
    code, output, _ = occ(["files_external:list", "--output=json"])
    if code != 0:
        return []  # appli des stockages externes absente : aucun disque dans Nextcloud
    try:
        mounts = json.loads(output)
    except ValueError:
        raise CloudError("Nextcloud : liste des disques illisible.")
    done = []
    for match in mounts if isinstance(mounts, list) else []:
        if not match.get("applicable_users") and not match.get("applicable_groups"):
            occ_or_fail(occ, ["files_external:applicable", "--add-group=admin", str(match["mount_id"])])
            done.append(str(match.get("mount_point", "")).strip("/"))
    return done


def approve(occ, user_id):
    reserve_disks_for_admins(occ)
    occ_or_fail(occ, ["user:enable", user_id])
    occ(["group:adduser", MEMBERS_GROUP, user_id])


def suspend(occ, user_id, active):
    occ_or_fail(occ, ["user:enable" if active else "user:disable", user_id])


def delete(occ, user_id):
    occ_or_fail(occ, ["user:delete", user_id], timeout=600)
    USAGE_CACHE["v"].pop(user_id, None)


def set_quota(occ, user_id, gigabytes):
    occ_or_fail(occ, ["user:setting", user_id, "files", "quota", quota_text(gigabytes)])


def add(occ, user_id, name, email, password, gigabytes=None):
    """Compte créé par un admin (pas d'inscription) : actif tout de suite, membre de « Tous »."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,31}", user_id):
        raise CloudError("Identifiant : 2 à 32 caractères, lettres minuscules, chiffres, point, tiret.")
    reserve_disks_for_admins(occ)
    args = ["user:add", "--password-from-env", "--group", MEMBERS_GROUP]
    if name:
        args += ["--display-name", name]
    if email:
        args += ["--email", email]
    occ_with_password(occ, args + [user_id], password)
    if gigabytes is not None:
        set_quota(occ, user_id, gigabytes)


def set_password(occ, user_id, password):
    occ_with_password(occ, ["user:resetpassword", "--password-from-env", user_id], password)


def occ_with_password(occ, args, password):
    # Le mot de passe passe par l'entrée standard, jamais dans la ligne de commande.
    code, output, error_output = occ(args, input_text=password, is_password=True, timeout=60)
    if code != 0:
        raise CloudError((error_output or output).strip()[-300:] or "Nextcloud a refusé.")


def set_group_member(occ, group, user_id, member):
    occ_or_fail(occ, ["group:adduser" if member else "group:removeuser", group, user_id])


def create_group(occ, name):
    if not re.fullmatch(r"[\w .-]{2,40}", name) or name.lower() == "admin" or name.lower().startswith(RANK_PREFIX):
        raise CloudError("Nom de groupe : 2 à 40 lettres, chiffres, espaces ou tirets.")
    occ_or_fail(occ, ["group:add", name])


def delete_group(occ, name):
    if name in ("admin", MEMBERS_GROUP) or name.startswith(RANK_PREFIX):
        raise CloudError("Ce groupe ne se supprime pas.")
    occ_or_fail(occ, ["group:delete", name])


def create_team_folder(occ, name):
    name = name.strip()
    if not name or "/" in name or len(name) > 60:
        raise CloudError("Nom de dossier invalide.")
    return int(occ_or_fail(occ, ["groupfolders:create", name]).strip().splitlines()[-1])


def set_team_folder_access(occ, folder_id, group, mode):
    """mode : lecture, depot, complet ; ou None pour retirer l'accès au groupe."""
    if mode is None:
        occ_or_fail(occ, ["groupfolders:group", "--delete", str(folder_id), group])
    else:
        occ_or_fail(occ, ["groupfolders:group", str(folder_id), group] + MODES[mode][0])


def set_team_folder_quota(occ, folder_id, gigabytes):
    occ_or_fail(
        occ, ["groupfolders:quota", str(folder_id), "unlimited" if gigabytes is None else quota_text(gigabytes)]
    )


def rename_team_folder(occ, folder_id, name):
    if not name.strip() or "/" in name:
        raise CloudError("Nom de dossier invalide.")
    occ_or_fail(occ, ["groupfolders:rename", str(folder_id), name.strip()])


def delete_team_folder(occ, folder_id):
    occ_or_fail(occ, ["groupfolders:delete", "--force", str(folder_id)], timeout=600)


# ---------------------------------------------------------------- rangs
# Option : des rangs rangés du plus bas au plus haut (Adhérent < Employé < Gérant…),
# nommés librement par le compte du serveur. Chaque rang est un groupe Nextcloud ;
# une personne fait partie du groupe de son rang ET de ceux en dessous. Un dossier
# commun donné à un rang est donc vu par ce rang et ceux au-dessus, pas en dessous ;
# et si plusieurs rangs y ont accès, chacun garde le meilleur accès qui le concerne.
RANK_PREFIX = "rang-"


def ranks_of(state):
    """Les rangs, du plus bas au plus haut : [{id, nom}]."""
    return state.setdefault("ranks", [])


def rank_name(state, rank_id):
    return next((rank["name"] for rank in ranks_of(state) if rank["id"] == rank_id), None)


def wanted_groups(state, user_id):
    """Groupes de rang dont `uid` doit faire partie (son rang et ceux en dessous)."""
    if not state.get("ranks_enabled"):
        return set()
    rank_id = state.setdefault("rank_of", {}).get(user_id)
    ids = [rank["id"] for rank in ranks_of(state)]
    if rank_id not in ids:
        return set()
    return set(ids[: ids.index(rank_id) + 1])


def sync_ranks(occ, state, user_ids=None):
    """Met les groupes Nextcloud en accord avec les rangs (après un changement de rang, d'ordre, ou l'option)."""
    members = _occ_json(occ, ["group:list", "--limit=0"]) or {}
    all_ranks = {group for group in members if group.startswith(RANK_PREFIX)}
    if user_ids is None:
        user_ids = set(state.get("rank_of", {})) | {user for group in all_ranks for user in members.get(group, [])}
    for user_id in user_ids:
        wanted = wanted_groups(state, user_id)
        for group in all_ranks | wanted:
            member = user_id in members.get(group, [])
            if group in wanted and not member:
                occ(["group:adduser", group, user_id])
            elif group not in wanted and member:
                occ(["group:removeuser", group, user_id])


def create_rank(occ, state, name):
    import secrets

    name = name.strip()
    if not name or len(name) > 40:
        raise CloudError("Nom de rang : 1 à 40 caractères.")
    if any(rank["name"].lower() == name.lower() for rank in ranks_of(state)):
        raise CloudError("Ce rang existe déjà.")
    rank_id = RANK_PREFIX + secrets.token_hex(3)
    occ_or_fail(occ, ["group:add", "--display-name", name, rank_id])
    ranks_of(state).append({"id": rank_id, "name": name})  # tout en haut ; on le déplace ensuite si besoin
    return rank_id


def delete_rank(occ, state, rank_id):
    ids = [rank["id"] for rank in ranks_of(state)]
    index = ids.index(rank_id)
    below = ids[index - 1] if index > 0 else None
    # Les personnes de ce rang descendent d'un cran (ou n'ont plus de rang).
    for user_id, rank in list(state.setdefault("rank_of", {}).items()):
        if rank == rank_id:
            if below:
                state["rank_of"][user_id] = below
            else:
                del state["rank_of"][user_id]
    state["ranks"] = [rank for rank in ranks_of(state) if rank["id"] != rank_id]
    occ(["group:delete", rank_id])


# ---- ajouté au découpage de main.py
import os
import threading

from host import commands
from security import guard
from services import activity_log, json_files, notifications


def refresh_usage_in_background(user_ids=None):
    if user_ids is not None or time.time() - USAGE_CACHE["t"] > 600:
        USAGE_CACHE["t"] = time.time()
        threading.Thread(target=lambda: refresh_usage(commands.occ, user_ids), daemon=True).start()


def watch_signups():
    """Nouvelle inscription en attente : alerte aux super admins (une fois par compte)."""
    code, output, _ = commands.occ(["user:list", "--disabled", "--limit=0", "--output=json"])
    if code != 0:
        return
    try:
        disabled_accounts = json.loads(output or "{}")
    except ValueError:
        return
    state = read()
    seen = set(state["pending_seen"])
    pending = set()
    for user_id, name in disabled_accounts.items():
        item, setting, _ = commands.occ(["user:setting", user_id, "registration", "send_welcome_mail_on_enable"])
        if item == 0 and setting.strip() == "yes":
            pending.add(user_id)
            if user_id not in seen:
                notifications.send(
                    "accounts",
                    "Inscription à valider",
                    f"{name} ({user_id}) demande un compte Nextcloud.",
                    "/#/nuage",
                    family="cloud",
                    recipients=guard.super_admin_logins(),
                )
    if pending != seen:
        state["pending_seen"] = sorted(pending)
        write(state)
    # Un disque ajouté à la main dans Nextcloud (ou avant cette version) serait vu par tous les comptes.
    try:
        for name in reserve_disks_for_admins(commands.occ):
            activity_log.record(
                "cloud", f"Disque {name} réservé aux admins dans Nextcloud (il était visible par tous les comptes)"
            )
    except CloudError:
        pass


def describe_group(group):
    """Nom lisible d'un groupe pour le Journal : « tous les membres », « rang Gérant et au-dessus »…"""
    if group == MEMBERS_GROUP:
        return "tous les membres"
    rank = rank_name(read(), group)
    return f"rang {rank} et au-dessus" if rank else group
