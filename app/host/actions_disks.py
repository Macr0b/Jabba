"""Les actions sur les disques : place, santé SMART, éjection, TRIM et fragmentation ; puis l'ajout
des disques (fstab), leur mode (lecture ou écriture) et leur oubli.

Chaque action : un nom, des paramètres vérifiés, une commande construite ici (host/actions.py
les rassemble). Sommaire : ACTIONS, le nom de chaque action et sa fonction.
  comment_line  : le commentaire posé au-dessus de la ligne d'un disque ajouté par l'appli
  fstab_line : la ligne /etc/fstab d'un disque (lecture seule, sans bloquer le démarrage s'il manque)
  interne : _server_name, _disk_space, _smartctl_installed, _disk_health, _is_mounted, _read_fstab, _eject, _partitions, _trim_state, _enable_trim, _measure_fragmentation, _defragment, _uuid, _disk_name, _auto_disk_path, _disk_tree, _disk_present, _disk_standby, _disk_users, _disk_power, _disk_trace, _disk_watch, _install_fatrace, _install_sdparm, _wake_disk, _rearm_disk, _declare_disk, _disk_mode, _forget_disk, _install_smartmontools, _battery_shutdown, _ups_shutdown, _cancel_battery_shutdown,
    _key_write, _data_state, _data_unlock, _data_encrypt
"""

import re

from host.action_common import ActionError, background, device, df_path, folder_path, script


# ---------------------------------------------------------------- la liste
def _server_name(args):
    return ["hostname"], 10


def _disk_space(args):
    paths = args.get("paths") or []
    if not isinstance(paths, list) or not 0 < len(paths) <= 32:
        raise ActionError("Liste de disques refusée")
    return ["df", "-B1", "--output=target,size,used", *[df_path(path) for path in paths]], 30


def _smartctl_installed(args):
    return ["sh", "-c", "command -v smartctl"], 10


def _disk_health(args):
    command = ["smartctl", "-j", "-H", "-A", "-n", "standby"]
    if args.get("sat_bridge"):
        command += ["-d", "sat"]
    return command + [device(args.get("device"))], 60


def _is_mounted(args):
    return ["mountpoint", "-q", folder_path(args.get("path"))], 10


def _read_fstab(args):
    return ["cat", "/etc/fstab"], 10


def _eject(args):
    # Le chemin est passé comme argument du shell ($1), jamais collé dans le texte de la commande.
    return ["sh", "-c", 'sync && umount "$1"', "eject", folder_path(args.get("path"))], 120


def _partitions(args):
    return ["lsblk", "-J", "-b", "-o", "NAME,PATH,FSTYPE,MOUNTPOINT,ROTA,TYPE,MODEL"], 30


def _trim_state(args):
    return [
        "systemctl",
        "show",
        "fstrim.timer",
        "-p",
        "UnitFileState",
        "-p",
        "ActiveState",
        "-p",
        "LastTriggerUSec",
    ], 10


def _enable_trim(args):
    return ["systemctl", "enable", "--now", "fstrim.timer"], 60


def _measure_fragmentation(args):
    return ["e4defrag", "-c", folder_path(args.get("path"))], 3600


def _defragment(args):
    return ["e4defrag", folder_path(args.get("path"))], 6 * 3600


# ---------------------------------------------------------------- disques : ajout, réglage, oubli
# Le service modifie lui-même /etc/fstab, ligne par ligne : l'appli ne lui envoie jamais le fichier
# entier (ce qui lui permettrait d'y écrire n'importe quoi). Les chemins et noms passent par des
# variables (ENVIRON pour awk, $1… pour le shell), jamais dans le texte des scripts.
# Scripts : host/scripts/declare_disk.sh, disk_mode.sh, forget_disk.sh et rearm_disk.sh.
AUTO_DISKS_ROOT = "/srv/disques"
# exFAT, FAT et NTFS n'ont pas de droits par fichier : ils sont donnés au montage. Le compte du
# serveur (1000) en est propriétaire, et le groupe www-data (33, Nextcloud) peut aussi écrire ;
# les autres (Jellyfin…) lisent seulement.
SHARED_RIGHTS = "uid=1000,gid=33,umask=002"
DISK_FORMATS = {  # format reconnu -> (type pour fstab, options)
    "exfat": ("exfat", SHARED_RIGHTS),
    "vfat": ("vfat", SHARED_RIGHTS + ",utf8"),
    "ntfs": ("ntfs3", SHARED_RIGHTS),
    "ext4": ("ext4", ""),
}
UUID = re.compile(r"[0-9A-Fa-f][0-9A-Fa-f-]{3,35}")
DISK_FOLDER = re.compile(r"[\w.-]{1,60}")
DISK_NAME = re.compile(r"[\w .-]{1,60}")
DISK_TREE_COLUMNS = "NAME,PATH,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINT,RM,TRAN,TYPE,MODEL,SERIAL,HOTPLUG,PARTTYPE"


def _uuid(value):
    uuid = str(value or "")
    if not UUID.fullmatch(uuid):
        raise ActionError(f"Identifiant de disque refusé : {uuid!r}")
    return uuid


def _disk_name(value):
    name = str(value or "")
    if not DISK_NAME.fullmatch(name):
        raise ActionError(f"Nom de disque refusé : {name!r}")
    return name


def _auto_disk_path(value):
    """Un disque ajouté par l'appli : /srv/disques/<dossier>, rien d'autre."""
    path = str(value or "")
    folder = path.removeprefix(AUTO_DISKS_ROOT + "/")
    if folder == path or not DISK_FOLDER.fullmatch(folder) or folder in (".", ".."):
        raise ActionError(f"Disque refusé : {path!r}")
    return path


def comment_line(name):
    """Le commentaire posé au-dessus de la ligne d'un disque ajouté par l'appli."""
    return f"# Ajouté par l'appli Jabba : {name}"


def fstab_line(uuid, disk_format, path):
    media_type, options = DISK_FORMATS[disk_format]
    all_options = ["ro", options, "nofail", "x-systemd.automount", "x-systemd.device-timeout=5s"]
    options_text = ",".join(option for option in all_options if option)
    if disk_format in ("exfat", "vfat", "ntfs"):
        uuid = uuid.upper()
    return f"UUID={uuid} {path} {media_type} {options_text} 0 0"


def _disk_tree(args):
    return ["lsblk", "-J", "-b", "-o", DISK_TREE_COLUMNS], 30


def _disk_present(args):
    uuid = _uuid(args.get("uuid"))
    return ["sh", "-c", 'blkid -U "$1" >/dev/null || blkid -U "$2" >/dev/null', "present", uuid, uuid.upper()], 10


def _disk_standby(args):
    """Arrête un disque USB (services/disk_sleep.py) : ordre ATA, sinon SCSI ; dit lequel a marché."""
    return ["sh", "-c", script("disk_standby"), "arret", device(args.get("device"))], 40


def _disk_power(args):
    """L'état d'un disque USB (en veille ou qui tourne), demandé sans le réveiller."""
    return ["sh", "-c", script("disk_power"), "etat", device(args.get("device"))], 30


def _disk_users(args):
    """Les programmes (et leurs outils) qui se servent du disque monté là, lus dans /proc seulement."""
    return ["sh", "-c", script("disk_users"), "qui", folder_path(args.get("path"))], 20


def _disk_trace(args):
    """60 s d'écoute des accès à un disque monté (fatrace), avec le conteneur de chaque programme."""
    seconds = args.get("seconds")
    if not isinstance(seconds, int) or isinstance(seconds, bool) or not 10 <= seconds <= 120:
        raise ActionError(f"Durée refusée : {seconds!r}")
    return ["sh", "-c", script("disk_trace"), "ecoute", folder_path(args.get("path")), str(seconds)], seconds + 40


def _disk_watch(args):
    """Pendant qu'un disque dort : écoute continue de ses accès (start), ce qu'elle a noté (read), ou arrêt (stop)."""
    mode = args.get("mode")
    if mode not in ("start", "read", "stop"):
        raise ActionError(f"Mode refusé : {mode!r}")
    disk = device(args.get("device")).rsplit("/", 1)[-1]
    return ["sh", "-c", script("disk_watch"), "veille", mode, folder_path(args.get("path")), disk], 30


def _install_fatrace(args):
    """L'outil d'écoute des accès aux disques (services/disk_trace.py), posé la première fois qu'il sert."""
    return ["apt-get", "install", "-y", "fatrace"], 600


def _install_sdparm(args):
    """L'outil de l'ordre d'arrêt SCSI, pour les boîtiers USB qui ignorent l'ordre ATA."""
    return ["apt-get", "install", "-y", "sdparm"], 600


def _wake_disk(args):
    return ["ls", folder_path(args.get("path"))], 10


def _rearm_disk(args):
    return ["sh", "-c", script("rearm_disk"), "rearmer", folder_path(args.get("path"))], 30


def _declare_disk(args):
    disk_format = args.get("format")
    if disk_format not in DISK_FORMATS:
        raise ActionError(f"Format refusé : {disk_format!r}")
    path = _auto_disk_path(f"{AUTO_DISKS_ROOT}/{args.get('folder')}")
    line = fstab_line(_uuid(args.get("uuid")), disk_format, path)
    comment = comment_line(_disk_name(args.get("name")))
    return ["sh", "-c", script("declare_disk"), "declarer", path, comment, line], 30


def _disk_mode(args):
    path = folder_path(args.get("path"))
    if path == "/srv/data":
        raise ActionError("Le disque de données reste en écriture.")
    mode = "rw" if args.get("writable") is True else "ro"
    # Les droits partagés sont remis à chaque réglage : un disque déclaré avant la 0.15.1 (gid=1000)
    # devient inscriptible par Nextcloud la prochaine fois qu'on le règle.
    return ["sh", "-c", script("disk_mode"), "mode", path, mode, SHARED_RIGHTS], 30


def _key_write(args):
    """Copier sur une clé : ouvre une clé ajoutée par l'appli en écriture le temps de la copie, puis la referme."""
    path = _auto_disk_path(args.get("path"))
    mode = "rw" if args.get("writable") is True else "ro"
    return ["sh", "-c", script("key_write"), "cle", path, mode], 60


def _forget_disk(args):
    path = _auto_disk_path(args.get("path"))
    return ["sh", "-c", script("forget_disk"), "oublier", path, comment_line(_disk_name(args.get("name")))], 60


def _install_smartmontools(args):
    return ["apt-get", "install", "-y", "smartmontools"], 600


def _battery_shutdown(args):
    return ["systemd-run", "--unit=jabba-arret", "--collect", "--on-active=60", "systemctl", "poweroff"], 10


def _ups_shutdown(args):
    # « upsmon -c fsd » : arrêt du serveur, puis l'onduleur coupe sa prise et la rallume au retour du courant.
    return ["systemd-run", "--unit=jabba-arret", "--collect", "--on-active=60", "upsmon", "-c", "fsd"], 10


def _cancel_battery_shutdown(args):
    return ["systemctl", "stop", "jabba-arret.timer"], 10


PARTITION = re.compile(r"/dev/(sd[a-z]{1,2}[0-9]{1,2}|nvme[0-9]n[0-9]p[0-9]{1,2}|mmcblk[0-9]p[0-9]{1,2})")


def _data_state(args):
    """L'état du disque de données : chiffré ou non, ouvert ou fermé, chiffrable ou non (services/data_lock.py)."""
    return ["sh", "-c", script("data_state"), "etat"], 20


def _data_unlock(args):
    """Ouvre le disque de données chiffré : la phrase arrive sur l'entrée standard, droit à cryptsetup."""
    return ["sh", "-c", script("data_unlock"), "ouvrir"], 300


def _data_encrypt(args):
    """Chiffre le disque de données en tâche de fond (des heures) : la phrase est posée en mémoire (/run) par
    l'entrée standard, puis le script tourne seul, même si Jabba s'arrête pendant ce temps."""
    partition = str(args.get("device") or "")
    if not PARTITION.fullmatch(partition):
        raise ActionError(f"Partition refusée : {partition!r}")
    launch, _ = background("jabba-chiffrement-1", f"DEV={partition}\n" + script("data_encrypt"), "bash")
    keep_key = 'umask 077; cat > /run/jabba-cle-donnees; rm -f /run/jabba-chiffrement.etat /run/jabba-chiffrement.journal; exec "$@"'
    return ["sh", "-c", keep_key, "cle", *launch], 60


ACTIONS = {
    "server_name": _server_name,
    "disk_space": _disk_space,
    "smartctl_installed": _smartctl_installed,
    "disk_health": _disk_health,
    "is_mounted": _is_mounted,
    "read_fstab": _read_fstab,
    "eject": _eject,
    "key_write": _key_write,
    "disk_trace": _disk_trace,
    "disk_watch": _disk_watch,
    "disk_power": _disk_power,
    "install_fatrace": _install_fatrace,
    "list_partitions": _partitions,
    "trim_state": _trim_state,
    "enable_trim": _enable_trim,
    "measure_fragmentation": _measure_fragmentation,
    "defragment": _defragment,
    "disk_tree": _disk_tree,
    "disk_present": _disk_present,
    "wake_disk": _wake_disk,
    "disk_standby": _disk_standby,
    "data_state": _data_state,
    "data_unlock": _data_unlock,
    "data_encrypt": _data_encrypt,
    "rearm_disk": _rearm_disk,
    "declare_disk": _declare_disk,
    "disk_mode": _disk_mode,
    "forget_disk": _forget_disk,
    "install_smartmontools": _install_smartmontools,
    "disk_users": _disk_users,
    "install_sdparm": _install_sdparm,
    "battery_shutdown": _battery_shutdown,
    "ups_shutdown": _ups_shutdown,
    "cancel_battery_shutdown": _cancel_battery_shutdown,
}
