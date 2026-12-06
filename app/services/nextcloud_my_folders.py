"""« Mes dossiers » visible dans Nextcloud, donc dans l'écran Fichiers quand Nextcloud le sert.

Sans ça, deux mondes : les outils de Jabba (Papiers, ses dossiers, ses exports…) écrivent dans « Mes dossiers »,
mais l'écran Fichiers, passé par Nextcloud, ne montrait que les fichiers de Nextcloud, les films, les
téléchargements et les disques. Ce qu'on rangeait ne se retrouvait pas, et un dossier choisi dans Fichiers
n'était pas utilisable par les outils.

Ici : le dossier du serveur est donné à Nextcloud (une ligne de plus dans son compose, avec la même vérification
et le même retour arrière qu'une modification depuis l'Établi), puis montré comme un stockage externe nommé
« Mes dossiers », réservé au compte relié à Jabba, sans partage possible. Nextcloud regarde le dossier à chaque
ouverture, donc ce que Jabba y écrit apparaît tout seul. Fait une fois, puis vérifié toutes les heures.

Sommaire :
  NAME, VOLUME, MOUNTED_AT
  with_volume(compose)  : le compose avec le dossier en plus (None s'il y est déjà ou si on ne sait pas où le mettre)
  open_to_nextcloud(root) : le groupe de Nextcloud (www-data) peut écrire partout dans ce dossier (une fois)
  watch()               : met en place ce qui manque (rien en démo, ni sans Nextcloud relié)
  interne : _mounts, _give_volume, _add_storage
"""

import json
import os
import re
import stat

import config
from host import commands
from services import activity_log, files_source, tool_logs
from services.service_error import ServiceError

NAME = "Mes dossiers"
MOUNTED_AT = "/mnt/dossiers"
VOLUME = f"/srv/data/dossiers:{MOUNTED_AT}"
FOLDER = "/srv/data/dossiers"
NEXTCLOUD_GROUP = 33  # www-data, comme pour les films et les téléchargements (host/catalog.py, DATA_FOLDERS)
ANCHOR = re.compile(r"^(\s*)-\s*/srv/data/downloads:/mnt/downloads\s*$", re.M)


def with_volume(compose):
    if MOUNTED_AT in compose:
        return None
    match = ANCHOR.search(compose)
    if not match:
        return None
    line = f"\n{match.group(1)}- {VOLUME}"
    return compose[: match.end()] + line + compose[match.end() :]


def open_to_nextcloud(root=FOLDER):
    """Groupe www-data, droit d'écriture pour le groupe, et dossiers « setgid » (ce qui s'y crée garde le
    groupe) : Nextcloud peut alors renommer, déplacer et supprimer ce que Jabba a rangé, et inversement.
    Rien n'est rendu lisible par les autres comptes du serveur. Les liens ne sont pas suivis."""
    info = os.lstat(root)
    if info.st_gid == NEXTCLOUD_GROUP and info.st_mode & stat.S_ISGID:
        return False
    for current, folders, files in os.walk(root):
        for name in [None, *folders, *files]:
            path = current if name is None else os.path.join(current, name)
            try:
                info = os.lstat(path)
                if stat.S_ISLNK(info.st_mode) or (name is not None and name in folders):
                    continue  # un sous-dossier est traité quand on y entre
                os.chown(path, info.st_uid, NEXTCLOUD_GROUP)
                extra = stat.S_IRGRP | stat.S_IWGRP
                if stat.S_ISDIR(info.st_mode):
                    extra |= stat.S_IXGRP | stat.S_ISGID
                os.chmod(path, stat.S_IMODE(info.st_mode) | extra)
            except OSError:
                continue
    return True


def _mounts():
    code, output, _ = commands.occ(["files_external:list", "--output=json"])
    if code != 0:
        return None
    try:
        mounts = json.loads(output)
    except ValueError:
        return None
    return mounts if isinstance(mounts, list) else None


def _give_volume():
    """Ajoute le dossier au compose de Nextcloud (relancé ensuite). Vrai s'il y est."""
    try:
        compose = tool_logs.config_parts("nextcloud")["compose"]
    except ServiceError:
        return False  # Nextcloud installé hors de Jabba : rien à modifier d'ici
    if MOUNTED_AT in compose:
        return True
    changed = with_volume(compose)
    if changed is None:
        return False  # compose modifié à la main : on n'y touche pas
    tool_logs.save_config("nextcloud", changed, None, who="Jabba (Mes dossiers dans Fichiers)")
    return True


def _add_storage(mounts):
    if any((mount.get("configuration") or {}).get("datadir", "").rstrip("/") == MOUNTED_AT for mount in mounts):
        return
    code, output, _ = commands.occ(
        ["files_external:create", NAME, "local", "null::null", "-c", f"datadir={MOUNTED_AT}"]
    )
    match = re.search(r"(\d+)\s*$", output.strip()) if code == 0 else None
    if not match:
        return
    mount_id = match.group(1)
    # Réservé au compte relié à Jabba : les autres comptes Nextcloud ne le voient pas.
    commands.occ(["files_external:applicable", f"--add-user={config.NC_USER}", mount_id])
    commands.occ(["files_external:option", mount_id, "enable_sharing", "false"])
    activity_log.record("tool", "Nextcloud montre maintenant « Mes dossiers » dans Fichiers")


def watch():
    if config.DEMO or not config.NC_USER or files_source.files_source() != "nextcloud":
        return
    mounts = _mounts()
    if mounts is None:
        return
    open_to_nextcloud()
    if not _give_volume():
        return
    mounts = _mounts()  # Nextcloud vient peut-être de redémarrer
    if mounts is not None:
        _add_storage(mounts)
