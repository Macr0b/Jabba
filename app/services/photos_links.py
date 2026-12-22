"""Photos › Albums partagés : un lien public vers un album, pour quelqu'un sans compte (une tante, un ami de
passage). Il expire tout seul (7, 30 ou 90 jours) ; un mot de passe en option, fabriqué par Jabba et montré une
seule fois. En lecture seule : on regarde et on télécharge, rien d'autre.

Comment : un stockage de Nextcloud qui ne montre que cet album, visible du seul compte relié à Jabba, avec le
partage permis (les partages de Jabba l'interdisent d'habitude) ; puis un lien public de Nextcloud dessus.
Arrêter le lien efface les deux ; un lien expiré est rangé tout seul (watch). Le lien ne sert que si Nextcloud
est joignable depuis Internet (Réglages › Accès par un domaine).

Sommaire :
  DAYS
  links(state)                                  : les liens en cours (sans les expirés)
  create_link(occ, ocs, state, album, days, with_password) : le lien (et son mot de passe, montré une fois)
  stop_link(occ, ocs, state, link_id)           : le lien et son stockage disparaissent
  watch()                                       : range les liens expirés (chaque heure)
  interne : _mount, _expired
"""

import datetime
import os
import re
import secrets
import time

import config
from host import commands
from services import nextcloud_accounts, nextcloud_shares, photos, photos_shares

DAYS = (7, 30, 90)


def _expired(link, now=None):
    return (now or time.time()) > link["expires"]


def links(state):
    return [
        {key: link[key] for key in ("id", "album", "url", "expires", "password")}
        for link in state.get("links", [])
        if not _expired(link)
    ]


def _mount(occ, album):
    """Un stockage en lecture seule qui ne montre que l'album, pour le seul compte relié à Jabba. (id, nom)"""
    parts = nextcloud_shares._clean_parts(photos_shares._fichiers_path(photos.root_path(), album))
    mounts = nextcloud_shares.external_mounts(occ)
    disk = next((mount for mount in mounts if str(mount.get("mount_point", "")).strip("/") == parts[0]), None)
    datadir = str(((disk or {}).get("configuration") or {}).get("datadir", "")).rstrip("/")
    if not datadir.startswith("/"):
        raise nextcloud_accounts.CloudError("Ce dossier ne se partage pas par lien depuis Jabba.")
    name = nextcloud_shares._free_mount_point(mounts, f"{parts[-1]} (lien)")
    output = nextcloud_accounts.occ_or_fail(
        occ, ["files_external:create", name, "local", "null::null", "-c", "datadir=" + "/".join([datadir] + parts[1:])]
    )
    match = re.search(r"(\d+)\s*$", output.strip())
    if not match:
        raise nextcloud_accounts.CloudError("Nextcloud n'a pas créé le lien.")
    mount_id = match.group(1)
    try:
        nextcloud_accounts.occ_or_fail(occ, ["files_external:applicable", f"--add-user={config.NC_USER}", mount_id])
        nextcloud_accounts.occ_or_fail(occ, ["files_external:option", mount_id, "readonly", "true"])
        nextcloud_accounts.occ_or_fail(occ, ["files_external:option", mount_id, "enable_sharing", "true"])
    except nextcloud_accounts.CloudError:
        occ(["files_external:delete", "-y", mount_id])
        raise
    return mount_id, name


def create_link(occ, ocs, state, album, days, with_password):
    if days not in DAYS:
        raise ValueError("Durée du lien refusée.")
    album = photos_shares._album_path(album)
    real = photos.root_real()
    if not real or not os.path.isdir(os.path.join(real, album)):
        raise ValueError("Ce dossier n'est pas dans Photos.")
    mount_id, name = _mount(occ, album)
    expires = datetime.date.today() + datetime.timedelta(days=days)
    password = secrets.token_urlsafe(9) if with_password else None
    data = {"path": "/" + name, "shareType": 3, "permissions": 1, "expireDate": expires.isoformat()}
    if password:
        data["password"] = password
    try:
        shared = ocs("POST", "", data)
    except nextcloud_accounts.CloudError:
        occ(["files_external:delete", "-y", mount_id])  # jamais un stockage ouvert au partage sans lien
        raise
    link = {
        "id": secrets.token_hex(4),
        "album": album,
        "url": shared.get("url", ""),
        "share_id": str(shared.get("id", "")),
        "mount_id": mount_id,
        "expires": int(time.mktime((expires + datetime.timedelta(days=1)).timetuple())),
        "password": bool(password),
    }
    state.setdefault("links", []).append(link)
    return {key: link[key] for key in ("id", "album", "url", "expires", "password")} | {"secret": password}


def stop_link(occ, ocs, state, link_id):
    link = next((link for link in state.get("links", []) if link["id"] == link_id), None)
    if not link:
        raise nextcloud_accounts.CloudError("Lien introuvable.")
    if link.get("share_id"):
        try:
            ocs("DELETE", "/" + link["share_id"], None)
        except nextcloud_accounts.CloudError:
            pass  # déjà expiré chez Nextcloud : le stockage part quand même
    occ(["files_external:delete", "-y", str(link["mount_id"])])
    state["links"].remove(link)
    return link["album"]


def watch():
    state = nextcloud_accounts.read()
    expired = [link for link in state.get("links", []) if _expired(link)]
    if not expired or config.DEMO:
        return
    for link in expired:
        stop_link(commands.occ, nextcloud_shares.nextcloud_ocs, state, link["id"])
    nextcloud_accounts.write(state)
