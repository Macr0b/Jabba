"""L'exercice de restauration : une fois par mois, Jabba vérifie qu'une sauvegarde se restaure vraiment.

Savoir que la copie s'est faite ne suffit pas : il faut qu'on puisse la relire le jour où on en a besoin.
Deux preuves, sans rien écrire ni remplacer :
- restic relit et déchiffre un douzième des données gardées (« check --read-data-subset »), un autre
  douzième le mois suivant : en un an, tout a été relu ;
- quelques fichiers de tes dossiers, pris au hasard parmi ceux qui n'ont pas bougé depuis la dernière
  copie, sont extraits de la copie et comparés au fichier d'origine (même empreinte = restauration exacte).
Il tourne pendant les heures de travail (Réglages), disque de sauvegarde branché, jamais pendant une
sauvegarde. Raté : une alerte. Réussi : une ligne au journal et sur la carte Sauvegardes.

Sommaire :
  INTERVAL, SAMPLES, SAMPLE_MAX
  read_result()         : le dernier exercice {date, ok, part, files, checked, error} (ou {})
  run(who)              : l'exercice, maintenant (dans le fil qui l'appelle) ; renvoie le résultat
  start(who)            : le lance dans un fil à part (refus clair s'il ne peut pas)
  watch()               : chaque heure : le lance si le dernier date de plus d'un mois
  interne : _sample, _same_file, _check, _record, _running
"""

import hashlib
import os
import random
import threading
import time
from datetime import datetime

from services import activity_log, backups, heavy_hours, json_files, notifications
from services.service_error import ServiceError

INTERVAL = 30 * 86400
SAMPLES, SAMPLE_MAX = 5, 20 * 1024**2  # 5 fichiers de 20 Mo au plus
RESULT_FILE = os.path.join(backups.DATA_DIR, "sauvegarde-exercice.json")
SAMPLE_ROOT = "/srv/data/dossiers"
_running = threading.Lock()


def read_result():
    return json_files.load(RESULT_FILE, {})


def _sample(since, count=SAMPLES):
    """Des fichiers pris au hasard, qui n'ont pas changé depuis la copie `since` (horodatage)."""
    found = []
    for folder, folders, files in os.walk(SAMPLE_ROOT):
        folders[:] = [name for name in folders if not name.startswith(".") and name != "Restaurations"]
        for name in files:
            path = os.path.join(folder, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if os.path.isfile(path) and not os.path.islink(path) and 0 < info.st_size <= SAMPLE_MAX:
                if info.st_mtime < since - 86400:  # un jour de marge (fuseaux horaires)
                    found.append(path)
        if len(found) > 5000:
            break  # assez pour tirer au hasard sans parcourir des disques entiers
    return random.sample(found, min(count, len(found)))


def _same_file(settings, host_dir, snapshot, path):
    code, output, error = backups.run_restic(settings, host_dir, "empreinte", 600, copy=snapshot, path=path)
    if code != 0:
        raise RuntimeError(f"« {os.path.basename(path)} » ne se relit pas : {error.strip()[-150:]}")
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == output.strip()


def _check(settings, host_dir, part):
    code, _, error = backups.run_restic(settings, host_dir, "verifier", 6 * 3600, part=str(part))
    if code != 0:
        raise RuntimeError("Des données de la sauvegarde ne se relisent pas : " + error.strip()[-200:])


def _record(result, who):
    json_files.save(RESULT_FILE, result)
    if result["ok"]:
        activity_log.record("backups", f"Exercice de restauration réussi ({result['checked']} fichiers comparés)", who)
        return
    notifications.send("backups", "Exercice de restauration raté", result["error"], "/#/sauvegardes", family="backups")


def run(who=None):
    settings = backups.read()
    backups.require_readable(settings)
    host_dir = backups.host_data_dir()
    part = datetime.now().month  # un douzième différent chaque mois
    result = {"date": time.time(), "ok": False, "part": part, "files": 0, "checked": 0, "error": ""}
    try:
        latest = backups.snapshots(settings, host_dir)[0]
        since = datetime.fromisoformat(latest["date"]).timestamp()
        _check(settings, host_dir, part)
        sample = _sample(since) if backups.read()["sources"].get("files") else []
        result["files"] = len(sample)
        for path in sample:
            if not _same_file(settings, host_dir, latest["id"], path):
                raise RuntimeError(f"« {os.path.basename(path)} » revient différent de l'original.")
            result["checked"] += 1
        result["ok"] = True
    except IndexError:
        result["error"] = "Aucune sauvegarde à vérifier pour l'instant."
    except (RuntimeError, ValueError, OSError) as error:
        result["error"] = str(error)[:300]
    _record(result, who)
    return result


def start(who=None):
    settings = backups.read()
    backups.require_readable(settings)
    if settings["unit"] or _running.locked():
        raise ServiceError(409, "Une sauvegarde ou un exercice tourne déjà : réessaie quand il sera fini.")

    def work():
        with _running:
            run(who)

    threading.Thread(target=work, daemon=True).start()


def watch():
    settings = backups.read()
    if not settings["active"] or settings["unit"] or _running.locked():
        return
    if time.time() - read_result().get("date", 0) < INTERVAL or not heavy_hours.is_now():
        return
    if not settings["path"] or not backups.passphrase() or not backups.disk_is_present(settings):
        return
    try:
        start("Jabba (exercice mensuel)")
    except ServiceError:
        pass
