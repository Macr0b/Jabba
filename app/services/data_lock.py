"""Le disque de données chiffré (Disques › Chiffrement) : le chiffrer une fois, puis le déverrouiller avec ta
phrase après chaque redémarrage.

Ce qui est chiffré : le disque de données seulement (« Mes dossiers », papiers, photos, Nextcloud) — un disque
dont le serveur a besoin. Les disques externes (ce qu'on branche et débranche) ne le sont jamais : ils restent
lisibles partout, sous la responsabilité de chacun. Le disque du système non plus : le serveur démarre seul,
Jabba et Tailscale aussi, et c'est depuis Jabba (téléphone, de partout) qu'on tape la phrase.

La phrase va de ton écran à cryptsetup, sur le serveur, sans être gardée nulle part. Perdue, les données du
disque sont perdues (la sauvegarde a sa propre phrase). Cinq essais ratés : une pause de 15 minutes.
Les données sensibles de Jabba lui-même (tout Papiers : fiches, textes lus, aperçus, papiers réservés,
signatures) quittent le disque du système pour le disque chiffré (move_sensitive), un lien restant à leur place.

Sommaire :
  MOUNT, PRIVATE, SENSITIVE, MAX_TRIES, PAUSE
  state()                 : {encrypted, locked, can_encrypt, reason, step, progress, error}
  locked()                : vrai si le disque chiffré n'est pas ouvert (rapide, sans le serveur)
  unlock(phrase, who)     : l'ouvre (ValueError : phrase refusée), puis relance les outils
  encrypt(phrase, who)    : lance le chiffrement (des heures), après les vérifications
  move_sensitive()        : les données sensibles de Jabba sur le disque chiffré
  watch()                 : chaque minute : alerte « déverrouille » une fois par démarrage ; déplacement ; un
                            disque déjà chiffré (serveur réinstallé) est repris
  backup_is_fresh()       : une sauvegarde réussie de moins de 24 h (avant de chiffrer, ou de passer en RAID 6)
  interne : MARK_FILE, _mark, _save_mark, _host_state, _tries, _boot_id, _confirm, _adopt,
            _adopt_checked, _demo
"""

import os
import shutil
import time

import config
from host import commands
from services import activity_log, backup_drill, backups, json_files, notifications
from services.service_error import ServiceError

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
MARK_FILE = os.path.join(DATA_DIR, "disque-donnees.json")
_adopt_checked = False  # le disque déjà chiffré a-t-il été cherché depuis le démarrage de Jabba
MOUNT = "/srv/data"
PRIVATE = os.path.join(MOUNT, ".jabba-prive")
SENSITIVE = (
    "papiers.json",
    "papiers-textes",
    "papiers-apercus",
    "papiers-cherchables",
    "papiers-reserves",
    "papiers-signatures.json",
    "papiers-courriels.json",
    "notes-de-frais.json",
    "notes-de-frais",
)
MAX_TRIES, PAUSE = 5, 15 * 60
_tries = []
_demo = {"encrypted": False, "locked": False}


def _mark():
    return json_files.load(MARK_FILE)


def _save_mark(**changes):
    json_files.save(MARK_FILE, {**_mark(), **changes})


def locked():
    if config.DEMO:
        return _demo["locked"]
    return bool(_mark().get("encrypted")) and not os.path.ismount(MOUNT)


def _host_state():
    code, output, _ = commands.run_action("data_state")
    if code != 0:
        raise ServiceError(500, "État du disque de données illisible.")
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def backup_is_fresh():
    """Une sauvegarde réussie de moins de 24 h, et pas d'exercice de restauration raté."""
    settings = backups.read()
    last = (settings.get("last_success") or {}).get("end") or 0
    drill = backup_drill.read_result()
    return settings.get("active") and time.time() - last < 86400 and not (drill.get("date") and not drill.get("ok"))


def state():
    if config.DEMO:
        return {
            "encrypted": _demo["encrypted"],
            "locked": _demo["locked"],
            "can_encrypt": not _demo["encrypted"],
            "reason": "",
            "backup_fresh": True,
            "size": 931 * 10**9,
        }
    found = _host_state()
    encrypted = found.get("encrypted") == "1"
    step = found.get("step")
    reason = ""
    if not encrypted:
        if found.get("separate") != "1":
            reason = "Tes données sont sur le disque du système : le chiffrement se fera à la prochaine installation."
        elif found.get("fstype") != "ext4":
            reason = "Le disque de données n'est pas en ext4 : Jabba ne sait pas le chiffrer sur place."
    return {
        "encrypted": encrypted,
        "locked": encrypted and found.get("mounted") != "1",
        "can_encrypt": not encrypted and not reason and step not in ("stopping", "checking", "shrinking", "encrypting"),
        "reason": reason,
        "step": step,
        "progress": found.get("progress", ""),
        "error": found.get("error", ""),
        "backup_fresh": bool(backup_is_fresh()),
        "size": int(found.get("size") or 0),
    }


def unlock(phrase, who=None):
    now = time.time()
    _tries[:] = [moment for moment in _tries if now - moment < PAUSE]
    if len(_tries) >= MAX_TRIES:
        raise ServiceError(429, "Trop d'essais : attends 15 minutes avant de réessayer.")
    if config.DEMO:
        _demo["locked"] = False
        return {"locked": False}
    code, output, _ = commands.run_action("data_unlock", input_text=str(phrase or ""))
    if code == 3:
        _tries.append(now)
        raise ValueError("Phrase incorrecte.")
    if code != 0:
        raise ServiceError(500, "Ouverture impossible : " + output.strip()[-150:])
    _tries.clear()
    from services import server_health  # la santé lit ce module : import à la demande

    server_health._cache.update(t=0)  # l'Accueil le voit ouvert tout de suite
    activity_log.record("disk", "Disque de données déverrouillé", who)
    move_sensitive()
    return {"locked": False}


def encrypt(phrase, who=None):
    current = state()
    if not current["can_encrypt"]:
        raise ValueError(current.get("reason") or "Le disque de données ne peut pas être chiffré maintenant.")
    if not current["backup_fresh"]:
        raise ValueError(
            "Il faut d'abord une sauvegarde réussie de moins de 24 heures (Sauvegardes › Lancer maintenant) : "
            "le chiffrement recopie tout le disque."
        )
    if config.DEMO:
        _demo.update(encrypted=True, locked=True)  # la démo montre tout de suite l'après-redémarrage
        return {"started": True}
    device = _host_state().get("device", "")
    code, output, _ = commands.run_action("data_encrypt", input_text=str(phrase or ""), device=device)
    if code != 0:
        raise ServiceError(500, "Le chiffrement n'a pas pu démarrer : " + output.strip()[-150:])
    _save_mark(pending=True, started=time.time())  # « chiffré » seulement quand le serveur le confirme (watch)
    activity_log.record("disk", "Chiffrement du disque de données lancé", who)
    return {"started": True}


def move_sensitive():
    """Tout Papiers quitte le disque du système pour le disque chiffré ; un lien reste à sa place. Une fois."""
    if config.DEMO or not _mark().get("encrypted") or locked() or not os.path.ismount(MOUNT):
        return False  # seulement sur le disque chiffré, ouvert : jamais sur un disque en clair
    from services import papers

    os.makedirs(PRIVATE, mode=0o700, exist_ok=True)
    moved = False
    with papers._lock:
        for name in SENSITIVE:
            origin, target = os.path.join(DATA_DIR, name), os.path.join(PRIVATE, name)
            if os.path.islink(origin) or not os.path.exists(origin):
                continue
            if os.path.exists(target):
                continue  # déjà là-bas (un déplacement interrompu) : on ne remplace rien
            shutil.move(origin, target)
            os.symlink(target, origin)
            moved = True
    if moved:
        activity_log.record("disk", "Les données de Papiers sont maintenant sur le disque chiffré")
    return moved


def _boot_id():
    try:
        with open("/proc/sys/kernel/random/boot_id") as file:
            return file.read().strip()
    except OSError:
        return ""


def _confirm():
    """Après un lancement : chiffré (le serveur le dit, même si l'ouverture qui suit a raté) ou arrêté."""
    found = _host_state()
    if found.get("encrypted") == "1" and found.get("step") in (None, "done", "failed"):
        _save_mark(encrypted=True, pending=False)  # chiffré : désormais il faut la phrase pour le rouvrir
        activity_log.record("disk", "Disque de données chiffré")
    if found.get("step") == "failed":
        _save_mark(pending=False)
        notifications.send(
            "disk_health", "Chiffrement du disque de données arrêté", found.get("error", ""), "/#/disques"
        )


def _adopt():
    """Une fois par démarrage de Jabba : un disque déjà chiffré (serveur réinstallé, qui a gardé son disque de
    données) est repris tel quel ; Jabba redemande la phrase au lieu de le croire en clair."""
    global _adopt_checked
    if _adopt_checked:
        return
    _adopt_checked = True
    try:
        found = _host_state()
    except ServiceError:
        _adopt_checked = False  # le serveur n'a pas répondu : on réessaie à la minute suivante
        return
    if found.get("encrypted") == "1" and found.get("step") in (None, "done"):
        _save_mark(encrypted=True, pending=False)
        activity_log.record("disk", "Disque de données chiffré retrouvé : il s'ouvre avec ta phrase")


def watch():
    if config.DEMO:
        return
    if _mark().get("pending"):
        _confirm()
    if not _mark().get("encrypted"):
        _adopt()
    if not _mark().get("encrypted"):
        return
    if locked():
        boot = _boot_id()
        if _mark().get("alerted_boot") != boot:
            _save_mark(alerted_boot=boot)
            notifications.send(
                "disk_health",
                "Disque de données verrouillé",
                "Le serveur a redémarré : tape ta phrase dans Jabba pour rouvrir tes données et relancer les outils.",
                "/#/accueil",
                family="disk",
                force=True,  # même si les alertes de disque sont coupées : sans elle, plus rien ne marche
            )
        return
    move_sensitive()
