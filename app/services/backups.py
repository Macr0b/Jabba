"""Sauvegardes du serveur, avec restic.

Chaque nuit (ou à la demande), une copie chiffrée de ce qui n'existe nulle part
ailleurs part sur un disque choisi : les fichiers (/srv/data, sans les films et
les téléchargements), les réglages des outils (/opt/stacks, avec une copie
propre des bases de données) et ceux du serveur (/etc).

- restic ne garde qu'une fois ce qui ne change pas : chaque sauvegarde ne prend
  que la place des nouveautés ;
- l'historique garde 7 jours, 4 semaines et 6 mois ;
- tout est chiffré avec une phrase de passe, montrée une seule fois à l'admin ;
- la copie est rangée dans un dossier caché du disque, `.sauvegardes-jabba` ;
  un disque en lecture seule n'est ouvert en écriture que le temps de la copie ;
- on ne remplace jamais rien en restaurant : la copie revient dans
  /srv/data/dossiers/Restaurations/<date>/, à côté.

La copie tourne sur le serveur lui-même (systemd-run) : elle va au bout même si
l'appli redémarre. Elle écrit son résultat dans donnees/sauvegarde-etat.json.

Sommaire :
  read              : les réglages des sauvegardes (disque, heure, sources, tâche en cours)
  write             : enregistre ces réglages
  new_passphrase    : six groupes de quatre caractères faciles à recopier (sans 0/O ni 1/I/L)
  passphrase        : la clé de sauvegarde, ou None si elle n'est pas encore créée
  set_passphrase    : enregistre la clé de sauvegarde (lisible par l'appli seule)
  repository        : le dossier des copies sur le disque de sauvegarde
  backup_script     : le script de la sauvegarde (host/scripts/backup.sh), précédé de ses valeurs
  read_state        : le résultat de la dernière sauvegarde
  result            : le dernier résultat, en clair
  is_due            : faut-il lancer la sauvegarde de cette nuit ? (manquée : dès que possible)
  start_hour        : l'heure de départ (la choisie, ou le début de la plus longue plage des heures de travail)
  next_run          : l'heure du prochain passage (aujourd'hui ou demain)
  restic_command    : en démo seulement : restic lancé dans le conteneur (sur le serveur, c'est l'action « restic »)
  run_restic        : une lecture ou une restauration restic : par la liste fermée sur le serveur, ou dans le conteneur en démo
  restore_root      : le dossier où arrivent les fichiers récupérés
  snapshots         : les copies gardées, de la plus récente à la plus ancienne
  browse            : le contenu d'un dossier dans une copie
  restore           : remet `chemin` tel qu'il était dans la copie `ident`, dans Restaurations/<date>/ (jamais par-dessus)
  host_data_dir     : le dossier des données de l'appli, vu depuis le serveur (la clé et l'état y sont)
  is_running        : vrai si une sauvegarde tourne en ce moment
  disk_is_present   : vrai si le disque de sauvegarde est branché
  start_backup      : lance une sauvegarde maintenant (refus clair si impossible)
  follow_backup     : quand la sauvegarde en cours est finie : on note le résultat, et on prévient si ça a raté
  watch_backups     : chaque minute : suit la copie en cours, lance celle de l'heure, prévient si le disque manque
  require_readable  : refuse clairement si les copies ne peuvent pas être lues (pas en route, disque absent)
"""

import hashlib
import json
import os
import secrets
import subprocess
import threading
import time
from datetime import datetime

import config
from host import actions, commands
from services import activity_log, app_update, files_source, heavy_hours, json_files, notifications
from services.service_error import ServiceError

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
SETTINGS_FILE = os.path.join(DATA_DIR, "sauvegardes.json")
KEY_FILE = os.path.join(DATA_DIR, "sauvegardes.cle")
STATE_FILE = os.path.join(DATA_DIR, "sauvegarde-etat.json")
REPOSITORY_FOLDER = ".sauvegardes-jabba"
RESTORE_ROOT = "/srv/data/dossiers/Restaurations"
KEEP = {"days": 7, "weeks": 4, "months": 6}
SOURCES = {
    "files": ("Fichiers", "Tes dossiers sur le serveur (/srv/data), sans les films ni les téléchargements"),
    "tools": ("Réglages des outils", "Nextcloud (avec sa base), Jellyfin, Jabba… (/opt/stacks)"),
    "system": ("Réglages du serveur", "Réseau, comptes, disques… (/etc)"),
}
PATHS = {"files": "/srv/data", "tools": "/opt/stacks", "system": "/etc"}
EXCLUDE = [
    "/srv/data/downloads",
    "/srv/data/media",
    "/srv/data/dossiers/Restaurations",
    "/srv/data/.corbeille",
    "**/transcodes",
    "**/cache",
    "**/.cache",
    "**/Cache",
    "/opt/stacks/*/donnees/sauvegarde-etat.json",
]
_lock = threading.RLock()


# ---------------------------------------------------------------- réglages
def read():
    settings = json_files.load(SETTINGS_FILE)
    settings.setdefault("active", False)
    settings.setdefault("disk", None)  # nom du disque choisi
    settings.setdefault("path", None)  # point de montage du disque
    settings.setdefault("hour", "03:30")
    settings.setdefault("sources", {key: True for key in SOURCES})
    settings.setdefault("unit", None)  # tâche en cours sur le serveur
    settings.setdefault("launched", 0)
    settings.setdefault("last_success", None)
    settings.setdefault("alert_missing", None)
    return settings


def write(settings):
    with _lock:
        json_files.save(SETTINGS_FILE, settings, private=True)


def new_passphrase():
    """Six groupes de quatre caractères faciles à recopier (sans 0/O ni 1/I/L)."""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(6))


def passphrase():
    try:
        with open(KEY_FILE) as file:
            return file.read().strip()
    except OSError:
        return None


def set_passphrase(process):
    with open(KEY_FILE, "w") as file:
        file.write(process + "\n")
    os.chmod(KEY_FILE, 0o600)


def repository(settings):
    return os.path.join(settings["path"], REPOSITORY_FOLDER)


# ---------------------------------------------------------------- la copie
def backup_script(settings, host_dir, demo=False):
    """Le script de la sauvegarde (host/scripts/backup.sh), précédé de ses valeurs."""
    from host.action_common import script, with_values

    sources = [PATHS[key] for key, value in settings["sources"].items() if value and key in PATHS]
    if demo:
        sources = [os.environ.get("JABBA_DEMO_SAUVER", "/tmp")]
    values = {
        "state_file": os.path.join(host_dir, "sauvegarde-etat.json"),
        "disk": settings["path"],
        "demo": 1 if demo else 0,
        "sources": sources,
        "excludes": EXCLUDE,
        "keep_daily": KEEP["days"],
        "keep_weekly": KEEP["weeks"],
        "keep_monthly": KEEP["months"],
        "RESTIC_REPOSITORY": repository(settings),
        "RESTIC_PASSWORD_FILE": os.path.join(host_dir, "sauvegardes.cle"),
        "RESTIC_CACHE_DIR": "/tmp/restic-jabba-cache" if demo else "/var/cache/restic-jabba",
    }
    return with_values(script("backup"), **values)


def read_state():
    return json_files.load(STATE_FILE)


STEPS = {
    "disk": "Le disque des sauvegardes est introuvable ou ne s'ouvre pas.",
    "database": "La copie des bases de données a échoué.",
    "init": "Le dossier des sauvegardes ne s'ouvre pas (phrase de passe changée ?).",
    "copy": "La copie des fichiers a échoué.",
    "cleanup": "Le tri des anciennes copies a échoué.",
}


def result(state):
    """Le dernier résultat, en clair."""
    if not state:
        return None
    completed = state.get("summary") or {}
    succeeded = state.get("code") == 0
    return {
        "ok": succeeded,
        "start": state.get("start"),
        "end": state.get("end"),
        "duration": max(0, (state.get("end") or 0) - (state.get("start") or 0)),
        "error": None if succeeded else STEPS.get(state.get("step"), "La sauvegarde s'est arrêtée."),
        "warning": (state.get("warning") or "").strip() or None,
        "added": completed.get("data_added"),
        "files": completed.get("total_files_processed"),
        "size": completed.get("total_bytes_processed"),
        "new_items": completed.get("files_new"),
        "modified_items": completed.get("files_changed"),
        "snapshot": completed.get("snapshot_id"),
    }


def is_due(settings, now=None):
    """Faut-il lancer la sauvegarde de cette nuit ? (manquée : dès que possible)"""
    if not settings["active"] or not settings["path"]:
        return False
    now = now or datetime.now()
    hour, minute = (int(share) for share in start_hour(settings).split(":"))
    scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now < scheduled:
        scheduled = scheduled.fromtimestamp(scheduled.timestamp() - 86400)
    if ((settings.get("last_success") or {}).get("end") or 0) >= scheduled.timestamp():
        return False
    # Pas encore réussie depuis l'heure prévue : on (re)tente, au plus une fois par heure.
    return now.timestamp() - (settings.get("launched") or 0) >= 3600


def start_hour(settings):
    """L'heure choisie, si elle tombe dans les heures de travail ; sinon le début de la plus longue plage."""
    return heavy_hours.fit(settings["hour"])


def next_run(settings):
    hour, minute = (int(share) for share in start_hour(settings).split(":"))
    now = datetime.now()
    process = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if process <= now:
        process = datetime.fromtimestamp(process.timestamp() + 86400)
    return int(process.timestamp())


# ---------------------------------------------------------------- lire les copies
def restic_command(settings, host_dir):
    """En démo seulement : restic lancé dans le conteneur (sur le serveur, c'est l'action « restic »)."""
    return [
        "env",
        f"RESTIC_REPOSITORY={repository(settings)}",
        f"RESTIC_PASSWORD_FILE={os.path.join(host_dir, 'sauvegardes.cle')}",
        "RESTIC_CACHE_DIR=/tmp/restic-jabba-cache",
        "restic",
        "--no-lock",
    ]


def run_restic(settings, host_dir, gesture, timeout, **args):
    """Une lecture ou une restauration restic : par la liste fermée sur le serveur, ou dans le conteneur en démo."""
    if not config.DEMO:
        try:
            return commands.run_action("restic", gesture=gesture, disk=settings["path"], data=host_dir, **args)
        except actions.ActionError as error:
            return 1, "", str(error)
    command = restic_command(settings, host_dir)
    if gesture == "copies":
        command += ["snapshots", "--tag", "jabba", "--json"]
    elif gesture == "parcourir":
        command += ["ls", "--json", args["copy"], args["path"]]
    elif gesture == "verifier":
        command += ["check", f"--read-data-subset={args['part']}/12"]
    elif gesture == "empreinte":
        done = subprocess.run(command + ["dump", args["copy"], args["path"]], capture_output=True, timeout=timeout)
        return done.returncode, hashlib.sha256(done.stdout).hexdigest(), done.stderr.decode(errors="replace")
    else:
        parent, name = args["path"].rsplit("/", 1)
        target = os.path.join(restore_root(), f"{args['timestamp']} ({args['copy']})")
        command += ["restore", f"{args['copy']}:{parent or '/'}", "--target", target, "--include", "/" + name]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    return completed.returncode, completed.stdout, completed.stderr


def restore_root():
    if config.DEMO:
        return os.environ.get("JABBA_DEMO_RESTAURER", RESTORE_ROOT)
    return RESTORE_ROOT


def snapshots(settings, host_dir):
    code, output, error_output = run_restic(settings, host_dir, "copies", 120)
    if code != 0:
        raise RuntimeError(error_output.strip()[-200:] or "Sauvegardes illisibles.")
    items = json.loads(output or "[]")
    items.sort(key=lambda source_list: source_list["time"], reverse=True)
    return [
        {
            "id": source_list["short_id"],
            "date": source_list["time"][:19],
            "paths": source_list.get("paths", []),
            "size": (source_list.get("summary") or {}).get("total_bytes_processed"),
        }
        for source_list in items
    ]


def browse(settings, host_dir, identifier, path):
    path = "/" + path.strip("/")
    code, output, error_output = run_restic(settings, host_dir, "parcourir", 120, copy=identifier, path=path)
    if code != 0:
        raise RuntimeError(error_output.strip()[-200:] or "Copie illisible.")
    entries = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("struct_type") != "node" or event.get("path") == path:
            continue
        if os.path.dirname(event["path"].rstrip("/")) != path.rstrip("/") and not (
            path == "/" and event["path"].count("/") == 1
        ):
            continue
        entries.append(
            {
                "name": event["name"],
                "path": event["path"],
                "folder": event.get("type") == "dir",
                "size": event.get("size"),
                "modified": (event.get("mtime") or "")[:19],
            }
        )
    entries.sort(key=lambda state: (not state["folder"], state["name"].lower()))
    return entries


def restore(settings, host_dir, identifier, path):
    """Remet `chemin` tel qu'il était dans la copie `ident`, dans Restaurations/<date>/ (jamais par-dessus)."""
    path = "/" + path.strip("/")
    stamp = time.strftime("%Y-%m-%d %Hh%M")
    code, _, error_output = run_restic(
        settings, host_dir, "restaurer", 3600, copy=identifier, path=path, timestamp=stamp
    )
    if code != 0:
        raise RuntimeError(error_output.strip()[-200:] or "Restauration impossible.")
    return os.path.join(restore_root(), f"{stamp} ({identifier})", os.path.basename(path))


# ---------------------------------------------------------------- sauvegardes
DEMO_STATE = {}  # en démo : le processus de la sauvegarde en cours


def host_data_dir():
    """Le dossier des données de l'appli, vu depuis le serveur (la clé et l'état y sont)."""
    if config.DEMO:
        return DATA_DIR
    settings = app_update.app_folder()
    if not settings:
        raise ServiceError(500, "Dossier de l'appli introuvable.")
    return os.path.join(settings, "donnees")


def is_running(settings):
    if not settings["unit"]:
        return False
    if config.DEMO:
        process = DEMO_STATE.get(settings["unit"])
        return bool(process and process.poll() is None)
    try:
        _, active, _ = commands.run_action("task_state", unit=settings["unit"])
    except actions.ActionError:
        return False
    return active.strip() in ("active", "activating")


def disk_is_present(settings):
    return True if config.DEMO else bool(settings["path"]) and files_source.disk_is_present(settings["path"])


def start_backup(who=None):
    settings = read()
    if not settings["path"] or not passphrase():
        raise ServiceError(409, "Les sauvegardes ne sont pas encore mises en route.")
    if is_running(settings):
        raise ServiceError(409, "Une sauvegarde est déjà en cours.")
    if not disk_is_present(settings):
        raise ServiceError(409, f"Le disque {settings['disk']} n'est pas branché.")
    unit = f"jabba-sauvegarde-{int(time.time())}"
    if config.DEMO:
        DEMO_STATE[unit] = subprocess.Popen(["bash", "-c", backup_script(settings, host_data_dir(), demo=True)])
    else:
        # Lancée par le serveur lui-même, en douceur (le serveur reste réactif) :
        # elle va au bout même si l'appli redémarre.
        sources = [key for key, value in settings["sources"].items() if value]
        code, _, error_output = commands.run_action(
            "start_backup", disk=settings["path"], data=host_data_dir(), sources=sources, unit=unit
        )
        if code != 0:
            raise ServiceError(500, "Lancement impossible : " + error_output[:200])
    settings.update(unit=unit, launched=int(time.time()))
    write(settings)
    activity_log.record(
        "backups", f"Sauvegarde lancée vers {settings['disk']}" + ("" if who else " (automatique)"), who
    )
    return unit


def follow_backup():
    """Quand la sauvegarde en cours est finie : on note le résultat, et on prévient si ça a raté."""
    settings = read()
    if not settings["unit"] or is_running(settings):
        return settings
    state = read_state()
    outcome = result(state) if (state.get("start") or 0) >= settings["launched"] - 5 else None
    if outcome is None:
        outcome = {
            "ok": False,
            "start": settings["launched"],
            "end": int(time.time()),
            "duration": 0,
            "error": "La sauvegarde s'est arrêtée avant la fin (serveur redémarré ?).",
        }
    settings["unit"] = None
    settings["last"] = outcome
    if outcome["ok"]:
        settings["last_success"] = outcome
        settings["alert_missing"] = None
        activity_log.record(
            "backups",
            "Sauvegarde terminée" + (f" ({outcome['warning'].strip()})" if outcome.get("warning") else ""),
            None,
        )
        if outcome.get("warning"):
            notifications.send(
                "backups",
                "Sauvegarde incomplète",
                outcome["warning"],
                "/#/sauvegardes",
                family="backups",
                log=False,
            )
    else:
        # Une alerte par jour au plus (la sauvegarde est retentée chaque heure).
        day = time.strftime("%Y-%m-%d")
        if settings.get("alert_failure") != day:
            notifications.send(
                "backups",
                "Sauvegarde échouée",
                outcome["error"] + (" Nouvel essai dans une heure." if settings["active"] else ""),
                "/#/sauvegardes",
                family="backups",
            )
        else:
            activity_log.record("backups", "Sauvegarde échouée — " + outcome["error"])
        settings["alert_failure"] = day
    write(settings)
    return settings


def watch_backups():
    settings = follow_backup()
    if settings["unit"] or not is_due(settings):
        return
    if disk_is_present(settings):
        start_backup()
        return
    # Disque absent : on prévient une fois par jour, et la copie part dès qu'il revient.
    day = time.strftime("%Y-%m-%d")
    if settings.get("alert_missing") != day:
        settings["alert_missing"] = day
        write(settings)
        notifications.send(
            "backups",
            "Sauvegarde en attente",
            f"Le disque {settings['disk']} n'est pas branché : la sauvegarde partira dès son retour.",
            "/#/sauvegardes",
            family="backups",
        )


def require_readable(settings):
    if not settings["path"] or not passphrase():
        raise ServiceError(409, "Les sauvegardes ne sont pas encore mises en route.")
    if not disk_is_present(settings):
        raise ServiceError(409, f"Branche le disque {settings['disk']} pour voir les sauvegardes.")
