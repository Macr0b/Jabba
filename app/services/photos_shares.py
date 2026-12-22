"""Photos › Albums partagés : un dossier de Photos (« Famille ») donné à voir à un groupe ou un rang de
Nextcloud, en permanence. Les proches ouvrent leur Nextcloud (site ou appli) : jamais besoin d'un autre outil.

Deux façons :
- « Voir » : l'album, en lecture seule. Tu le mets à jour, ils voient les nouvelles photos.
- « Voir et ajouter » : l'album en lecture seule, plus un dossier de dépôt à eux, « Famille - ajouter des
  photos », rangé dans « À ranger » de Photos. Ce qu'ils y déposent passe par l'arrivée habituelle (doublons
  écartés), puis par Trier : c'est toi qui décides ce qui entre dans l'album.

Ce sont des partages ordinaires de Jabba (services/nextcloud_shares.py, notés dans l'état des comptes
Nextcloud), marqués « photos » pour les retrouver ici. Arrêter le partage retire l'accès, rien n'est effacé ;
le dossier de dépôt reste dans « À ranger » tant qu'il n'est pas vide.
Quand le dossier Photos déménage (Réglages › Dossiers des outils), les partages le suivent (follow_root).

Sommaire :
  MODES, DEPOSIT_SUFFIX
  albums(state, root)                     : les albums partagés, avec leurs groupes, façon et dossier de dépôt
  share_album(occ, ocs, state, album, group, mode) : partage un album (ValueError / CloudError si impossible)
  stop_album(occ, ocs, state, pair)       : arrête le partage d'un album (album et dépôt)
  follow_root(occ, ocs, state, old, new)  : les partages suivent le dossier Photos qui a déménagé
  move_root(new)                          : Photos change de dossier (services/tool_folders.py), ses partages suivent
  interne : _album_path, _fichiers_path, _deposit_folder, _members
"""

import os
import secrets

from host import commands
from services import disk_browser, nextcloud_accounts, nextcloud_shares, notifications, photos, photos_deposits

MODES = {"view": "Voir", "contribute": "Voir et ajouter des photos"}
DEPOSIT_SUFFIX = photos_deposits.SUFFIX


def _album_path(album):
    """Un dossier de Photos, propre ; ni la racine, ni « À ranger » ou dedans."""
    parts = [part for part in str(album or "").split("/") if part and part != "."]
    if not parts or ".." in parts:
        raise ValueError("Choisis un dossier de Photos.")
    if parts[0] == photos.INBOX:
        raise ValueError("« À ranger » ne se partage pas : choisis un album.")
    return "/".join(parts)


def _fichiers_path(root, relative):
    """Le chemin vu par Nextcloud (celui de l'écran Fichiers) : « /Mes dossiers/Photos/Famille »."""
    return "/" + "/".join(part for part in f"{root}/{relative}".split("/") if part)


def _deposit_folder(album):
    return f"{photos.INBOX}/{album.rsplit('/', 1)[-1]}{DEPOSIT_SUFFIX}"


def _members(state, pair):
    return [share for share in state.get("shares", []) if (share.get("photos") or {}).get("pair") == pair]


def albums(state, root):
    """[{pair, album, group, mode, deposits, missing}] : un élément par album partagé avec un groupe."""
    real = photos.root_real()
    found = {}
    for share in state.get("shares", []):
        mark = share.get("photos")
        if not mark:
            continue
        entry = found.setdefault(
            mark["pair"],
            {"pair": mark["pair"], "album": mark["album"], "group": share["group"], "mode": "view", "deposits": None},
        )
        if mark.get("deposits"):
            entry["mode"] = "contribute"
            entry["deposits"] = mark["deposits"]
    for entry in found.values():
        entry["missing"] = not (real and os.path.isdir(os.path.join(real, entry["album"])))
    return sorted(found.values(), key=lambda entry: entry["album"].casefold())


def share_album(occ, ocs, state, album, group, mode):
    if mode not in MODES:
        raise ValueError("Façon de partager inconnue.")
    album = _album_path(album)
    root, real = photos.root_path(), photos.root_real()
    if not root or not real or not os.path.isdir(os.path.join(real, album)):
        raise ValueError("Ce dossier n'est pas dans Photos.")
    if any(entry["album"] == album and entry["group"] == group for entry in albums(state, root)):
        raise ValueError("Cet album est déjà partagé avec eux.")
    pair = secrets.token_hex(4)
    shared = nextcloud_shares.share_folder(occ, ocs, state, _fichiers_path(root, album), group, "read")
    shared["photos"] = {"pair": pair, "album": album}
    if mode == "contribute":
        deposits = _deposit_folder(album)
        try:
            os.makedirs(os.path.join(real, deposits), exist_ok=True)
            disk_browser.finish_upload(os.path.join(real, deposits))
            dropped = nextcloud_shares.share_folder(occ, ocs, state, _fichiers_path(root, deposits), group, "write")
        except (OSError, nextcloud_accounts.CloudError):
            nextcloud_shares.stop_sharing(occ, ocs, state, shared["id"])  # jamais un partage à moitié fait
            raise nextcloud_accounts.CloudError("Le dossier de dépôt n'a pas pu être partagé.")
        dropped["photos"] = {"pair": pair, "album": album, "deposits": deposits}
    return next(entry for entry in albums(state, root) if entry["pair"] == pair)


def stop_album(occ, ocs, state, pair):
    members = _members(state, pair)
    if not members:
        raise nextcloud_accounts.CloudError("Partage introuvable.")
    for share in members:
        nextcloud_shares.stop_sharing(occ, ocs, state, share["id"])
    real = photos.root_real()
    deposits = next((share["photos"].get("deposits") for share in members if share["photos"].get("deposits")), None)
    if real and deposits:
        try:
            os.rmdir(os.path.join(real, deposits))  # vide : il part ; sinon il reste à trier
        except OSError:
            pass
    return members[0]["photos"]["album"]


def follow_root(occ, ocs, state, old, new):
    """Le dossier Photos a déménagé : chaque partage d'album est refait au nouvel endroit, même groupe, même
    droit. Renvoie les albums qui n'ont pas pu suivre (leur partage est arrêté plutôt que laissé vers le vide)."""
    failed = []
    old_prefix = _fichiers_path(old, "") + "/"
    for share in [share for share in state.get("shares", []) if share.get("photos")]:
        if not (share["path"] + "/").startswith(old_prefix):
            continue
        relative = share["path"][len(old_prefix) :]
        mark, group, mode = share["photos"], share["group"], share["mode"]
        try:
            nextcloud_shares.stop_sharing(occ, ocs, state, share["id"])
            again = nextcloud_shares.share_folder(occ, ocs, state, _fichiers_path(new, relative), group, mode)
            again["photos"] = mark
        except nextcloud_accounts.CloudError:
            failed.append(mark["album"])
    return sorted(set(failed))


def move_root(new):
    old = photos.root_path()
    photos.rebase_root(new)
    state = nextcloud_accounts.read()
    if not old or not any(share.get("photos") for share in state.get("shares", [])):
        return
    failed = follow_root(commands.occ, nextcloud_shares.nextcloud_ocs, state, old, new)
    nextcloud_accounts.write(state)
    if failed:
        notifications.send(
            "files",
            "Albums partagés à refaire",
            f"Après le déménagement de Photos, ces partages ont été arrêtés : {', '.join(failed)}.",
            "/#/photos",
            family="file",
        )
