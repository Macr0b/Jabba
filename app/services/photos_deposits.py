"""Photos : les dossiers de dépôt des albums partagés (services/photos_shares.py), où des proches proposent des
photos. Un dossier de dépôt vit dans « À ranger » : « À ranger/Famille - ajouter des photos ».
- Ce qui y arrive passe par l'arrivée habituelle (doublons écartés) ; tu es prévenu (une alerte par dépôt).
- Trier peut ne montrer qu'un dépôt (« ?depuis=… »).
- Une photo non retenue n'est pas jetée : elle retourne à son auteur, dans « Non retenues » de son dossier de
  dépôt, que Trier ne montre plus.

Sommaire :
  SUFFIX, REJECTED
  deposit_of(relative)   : le dossier de dépôt d'un chemin de Photos (« Famille - ajouter des photos »), ou None
  is_rejected(relative)  : vrai pour une photo rendue (« Non retenues » d'un dépôt)
  is_waiting(relative)   : vrai pour une photo de « À ranger » qui attend d'être triée
  rejected_folder(name)  : le dossier « Non retenues » d'un dépôt (chemin dans Photos)
  notify(paths)          : une alerte par dépôt où des photos viennent d'arriver
  interne : _parts
"""

import collections
import os

from services import notifications

SUFFIX = " - ajouter des photos"
REJECTED = "Non retenues"


def _parts(relative):
    return relative.replace(os.sep, "/").split("/")


def deposit_of(relative):
    from services import photos

    parts = _parts(relative)
    if len(parts) >= 3 and parts[0] == photos.INBOX and parts[1].endswith(SUFFIX):
        return parts[1]
    return None


def is_rejected(relative):
    parts = _parts(relative)
    return deposit_of(relative) is not None and len(parts) >= 4 and parts[2] == REJECTED


def is_waiting(relative):
    from services import photos

    return _parts(relative)[0] == photos.INBOX and not is_rejected(relative)


def rejected_folder(name):
    from services import photos

    return f"{photos.INBOX}/{name}/{REJECTED}"


def notify(paths):
    counts = collections.Counter(deposit_of(path) for path in paths if not is_rejected(path))
    counts.pop(None, None)
    for name, count in counts.items():
        album = name[: -len(SUFFIX)]
        notifications.send(
            "files",
            "Photos proposées",
            f"{count} photo(s) proposée(s) pour « {album} » : à trier.",
            "/#/trier?depuis=" + name.replace(" ", "%20"),
            family="file",
        )
