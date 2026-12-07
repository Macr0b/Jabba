"""Un papier déplacé ou renommé depuis Fichiers (ou Nextcloud) est retrouvé, au lieu de « fichier introuvable ».

Depuis que « Mes dossiers » est aussi modifiable par Nextcloud, on peut ranger un papier à la main. Papiers
garde l'empreinte (sha256) de chaque fichier : quand le chemin noté ne mène plus à rien, on cherche dans le
dossier des papiers un fichier de même taille (le même nom d'abord) et on vérifie son empreinte. Rien n'est
lu sur le disque tant qu'un document n'est pas demandé.

Sommaire :
  find(root, document) : le chemin réel où il est maintenant, ou None
  interne : _candidates, _same
"""

import hashlib
import os


def _candidates(root, document):
    """Les fichiers de même taille, ceux qui portent le même nom en premier. Les liens ne sont pas suivis."""
    same_name, others = [], []
    for folder, folders, files in os.walk(root):
        folders[:] = [name for name in folders if not name.startswith(".")]
        for name in files:
            path = os.path.join(folder, name)
            try:
                if os.path.islink(path) or os.path.getsize(path) != document.get("size"):
                    continue
            except OSError:
                continue
            (same_name if name == document.get("name") else others).append(path)
    return same_name + others


def _same(path, digest):
    try:
        with open(path, "rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == digest
    except OSError:
        return False


def find(root, document):
    if not root or not document.get("sha256") or not os.path.isdir(root):
        return None
    return next((path for path in _candidates(root, document) if _same(path, document["sha256"])), None)
