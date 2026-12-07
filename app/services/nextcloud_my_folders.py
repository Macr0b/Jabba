"""« Mes dossiers » visible dans Nextcloud, donc dans l'écran Fichiers quand Nextcloud le sert.

Sans ça, deux mondes : les outils de Jabba (Papiers, ses dossiers, ses exports…) écrivent dans « Mes dossiers »,
mais l'écran Fichiers, passé par Nextcloud, ne montrait que les fichiers de Nextcloud, les films, les
téléchargements et les disques. Ce qu'on rangeait ne se retrouvait pas, et un dossier choisi dans Fichiers
n'était pas utilisable par les outils.

Ici : le dossier du serveur est donné à Nextcloud (une ligne de plus dans son compose, avec la même vérification
et le même retour arrière qu'une modification depuis l'Établi), puis montré comme un stockage externe nommé
« Mes dossiers », réservé au compte relié à Jabba, sans partage possible — vérifié chaque heure, et retiré
plutôt que laissé ouvert à d'autres comptes. Les papiers réservés n'y sont pas (papers_access : rangés à
part). Nextcloud regarde le dossier à chaque
ouverture, donc ce que Jabba y écrit apparaît tout seul. Fait une fois, puis vérifié toutes les heures.

Sommaire :
  NAME, VOLUME, MOUNTED_AT
  with_volume(compose)  : le compose avec le dossier en plus (None s'il y est déjà ou si on ne sait pas où le mettre)
  open_to_nextcloud(root) : le groupe de Nextcloud (www-data) peut écrire partout dans ce dossier (une fois)
  watch()               : met en place ce qui manque, referme ce qui serait ouvert (rien en démo, ni sans Nextcloud relié)
  interne : _open_one, _group_readable, _mounts, _give_volume, _ours, _restricted, _restrict, _add_storage, _watch
"""

import json
import os
import re
import stat
import threading

import config
from host import commands
from services import activity_log, files_source, tool_logs
from services.service_error import ServiceError

NAME = "Mes dossiers"
MOUNTED_AT = "/mnt/dossiers"
VOLUME = f"/srv/data/dossiers:{MOUNTED_AT}"
FOLDER = "/srv/data/dossiers"
NEXTCLOUD_GROUP = 33  # www-data, comme pour les films et les téléchargements (host/catalog.py, DATA_FOLDERS)
_busy = threading.Lock()
ANCHOR = re.compile(r"^(\s*)-\s*/srv/data/downloads:/mnt/downloads\s*$", re.M)


def with_volume(compose):
    if MOUNTED_AT in compose:
        return None
    match = ANCHOR.search(compose)
    if not match:
        return None
    line = f"\n{match.group(1)}- {VOLUME}"
    return compose[: match.end()] + line + compose[match.end() :]


def _open_one(name, is_dir, folder_fd):
    """Un fichier ou dossier ouvert depuis son dossier parent déjà ouvert (dir_fd), sans suivre de lien
    (O_NOFOLLOW), puis changé par son descripteur : ni un lien, ni un dossier remplacé en route ne font
    sortir de « Mes dossiers »."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_DIRECTORY if is_dir else 0) | getattr(os, "O_NONBLOCK", 0)
    handle = os.open(name, flags, dir_fd=folder_fd)
    try:
        info = os.fstat(handle)
        if not is_dir and (not stat.S_ISREG(info.st_mode) or info.st_nlink > 1):
            return  # pas un fichier ordinaire, ou un lien dur vers un fichier d'ailleurs : on n'y touche pas
        mode = stat.S_IMODE(info.st_mode)
        if not mode & stat.S_IRGRP:
            return  # gardé privé exprès (0600, 0700…) : il le reste
        os.fchown(handle, info.st_uid, NEXTCLOUD_GROUP)
        extra = stat.S_IRGRP | stat.S_IWGRP | ((stat.S_IXGRP | stat.S_ISGID) if is_dir else 0)
        os.fchmod(handle, mode | extra)
    finally:
        os.close(handle)


def _group_readable(name, folder_fd):
    try:
        info = os.stat(name, dir_fd=folder_fd, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and bool(info.st_mode & stat.S_IRGRP)


def open_to_nextcloud(root=FOLDER):
    """Groupe www-data, droit d'écriture pour le groupe, et dossiers « setgid » (ce qui s'y crée garde le
    groupe) : Nextcloud peut alors renommer, déplacer et supprimer ce que Jabba a rangé, et inversement.
    Rien n'est rendu lisible par les autres comptes du serveur, ni par le groupe ce qui était privé.
    Parcours par descripteurs (os.fwalk) : aucun lien n'est suivi, ni symbolique, ni dur."""
    info = os.lstat(root)
    if info.st_gid == NEXTCLOUD_GROUP and info.st_mode & stat.S_ISGID:
        return False
    parent = os.open(os.path.dirname(os.path.abspath(root)), os.O_RDONLY | os.O_DIRECTORY)
    try:
        _open_one(os.path.basename(os.path.abspath(root)), True, parent)
    except OSError:
        pass
    finally:
        os.close(parent)
    for _, folders, files, folder_fd in os.fwalk(root, follow_symlinks=False):
        folders[:] = [f for f in folders if _group_readable(f, folder_fd)]  # un dossier privé : on n'y entre pas
        for name, is_dir in [*((f, True) for f in folders), *((f, False) for f in files)]:
            try:
                _open_one(name, is_dir, folder_fd)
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


def _ours(mount):
    return (mount.get("configuration") or {}).get("datadir", "").rstrip("/") == MOUNTED_AT


def _restricted(mount):
    """Le montage n'est visible que du compte relié, et ne se partage pas."""
    options = mount.get("options") or {}
    return (
        mount.get("applicable_users") == [config.NC_USER]
        and not mount.get("applicable_groups")
        and options.get("enable_sharing") in (False, "false", 0)
    )


def _restrict(mount_id):
    """Réservé au compte relié à Jabba, sans partage. Faux si Nextcloud a refusé une étape."""
    steps = (
        ["files_external:applicable", "--remove-all", mount_id],
        ["files_external:applicable", f"--add-user={config.NC_USER}", mount_id],
        ["files_external:option", mount_id, "enable_sharing", "false"],
    )
    return all(commands.occ(step)[0] == 0 for step in steps)


def _add_storage(mounts):
    """Le stockage « Mes dossiers », réservé au compte relié. S'il est là mais ouvert à d'autres (une étape
    ratée, un changement à la main), il est refermé ; si on n'y arrive pas, il est retiré : jamais ouvert à tous."""
    ours = [m for m in mounts if _ours(m)]
    for extra in ours[1:]:  # un seul montage « Mes dossiers » : les doublons sont retirés
        if str(extra.get("mount_id", "")).isdigit():
            commands.occ(["files_external:delete", "-y", str(extra["mount_id"])])
    mount = ours[0] if ours else None
    if mount is None:
        code, output, _ = commands.occ(
            ["files_external:create", NAME, "local", "null::null", "-c", f"datadir={MOUNTED_AT}"]
        )
        found = re.search(r"(\d+)\s*$", output.strip()) if code == 0 else None
        if not found:
            return
        mount_id, fresh = found.group(1), True
    elif _restricted(mount):
        return
    else:
        mount_id, fresh = str(mount.get("mount_id")), False
    if not mount_id.isdigit():
        return
    if _restrict(mount_id):
        if fresh:
            activity_log.record("tool", "Nextcloud montre maintenant « Mes dossiers » dans Fichiers")
        return
    commands.occ(["files_external:delete", "-y", mount_id])
    activity_log.record("tool", "« Mes dossiers » retiré de Nextcloud : impossible de le réserver à ton compte")


def watch():
    if config.DEMO or not config.NC_USER or files_source.files_source() != "nextcloud":
        return
    if not _busy.acquire(blocking=False):
        return  # déjà en cours (l'installation de Nextcloud et la ronde horaire peuvent se croiser)
    try:
        _watch()
    finally:
        _busy.release()


def _watch():
    mounts = _mounts()
    if mounts is None:
        return
    open_to_nextcloud()
    if not _give_volume():
        return
    mounts = _mounts()  # Nextcloud vient peut-être de redémarrer
    if mounts is not None:
        _add_storage(mounts)
