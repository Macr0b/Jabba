"""La santé du serveur en un coup d'œil (Accueil) : une ligne par sujet, verte, orange ou rouge, et un lien vers
la page où agir. Rien de neuf n'est mesuré ici : on relit ce que les autres pages savent déjà.

Sujets : disque de données (chiffré, fermé ?), disques (santé SMART), miroir (s'il y en a un), veille des disques (réveillés trop souvent ?), sauvegarde (dernière réussie et exercice de restauration), mises à jour
(Jabba et le système, redémarrage en attente), place libre, outils arrêtés, Nextcloud.

Sommaire :
  LEVELS                  : ok, warn, bad, off (pas en place)
  checks()                : [{id, label, level, text, link}], gardé une minute
  interne : _cache, _data_disk, _disks, MIRROR_TEXTS, _mirror, _sleep, WAKES_TOO_MANY, _backup, _updates, _space, _tools, _nextcloud, _days
"""

import time

import config
from host import commands
from services import backup_drill, backups, data_lock, disk_health, disk_sleep, measurements, raid, tools
from services.app_update import is_newer, latest_release
from version import VERSION

LEVELS = ("ok", "warn", "bad", "off")
_cache = {"t": 0, "v": None}


def _days(timestamp):
    return (time.time() - timestamp) / 86400 if timestamp else None


def _disks():
    summary = disk_health.summary()
    if not summary["installed"] or not summary["disks"]:
        return {"level": "off", "text": "Santé des disques pas encore lue."}
    worst = max(summary["disks"], key=lambda disk: disk_health.RANK.get(disk["state"], 0))
    level = {"critical": "bad", "watch": "warn"}.get(worst["state"], "ok")
    if level == "ok":
        return {"level": "ok", "text": f"{len(summary['disks'])} disque(s) en bonne santé."}
    return {"level": level, "text": f"{worst['name']} : {worst['label_text'].lower()}."}


def _backup():
    settings = backups.read()
    if not settings.get("active"):
        return {"level": "off", "text": "Pas de sauvegarde automatique."}
    last = (settings.get("last_success") or {}).get("end")
    days = _days(last)
    drill = backup_drill.read_result()
    if days is None:
        return {"level": "bad", "text": "Aucune sauvegarde réussie pour l'instant."}
    if drill.get("date") and not drill.get("ok"):
        return {"level": "bad", "text": "Le dernier exercice de restauration a raté."}
    text = "Dernière sauvegarde aujourd'hui." if days < 1 else f"Dernière sauvegarde il y a {int(days)} jour(s)."
    if drill.get("ok"):
        text += " Restauration vérifiée."
    return {"level": "ok" if days < 2 else "warn" if days < 7 else "bad", "text": text}


def _updates():
    code, _, _ = commands.run_action("restart_required")
    latest = latest_release(config.REPOSITORY) if config.REPOSITORY else None
    if latest and is_newer(VERSION, latest["version"]):
        return {"level": "warn", "text": f"Jabba {latest['version']} est disponible."}
    if code == 0:
        return {"level": "warn", "text": "Une mise à jour attend un redémarrage."}
    return {"level": "ok", "text": f"À jour (Jabba {VERSION})."}


def _space():
    found = measurements.disk_space(["/", "/srv/data"])
    shares = [100 * d["used"] / d["total"] for d in found.values() if d.get("total")]
    if not shares:
        return {"level": "warn", "text": "Place libre pas lue."}
    worst = max(shares)
    level = "bad" if worst >= 95 else "warn" if worst >= 85 else "ok"
    return {"level": level, "text": f"Disque le plus rempli : {round(worst)} %."}


def _tools(tool_list):
    down = [t["name"] for t in tool_list if t["state"] in ("stopped", "down", "partial") and t["id"] != "jabba-app"]
    if down:
        return {"level": "bad", "text": "Arrêté ou en panne : " + ", ".join(down[:3]) + ("…" if len(down) > 3 else "")}
    return {"level": "ok", "text": f"{sum(1 for t in tool_list if t['state'] == 'active')} outil(s) en marche."}


def _nextcloud(tool_list):
    cloud = next((t for t in tool_list if t["id"] == "nextcloud"), None)
    if cloud is None:
        return {"level": "off", "text": "Nextcloud n'est pas installé."}
    if cloud["state"] != "active":
        return {"level": "bad", "text": "Nextcloud ne répond pas."}
    if not config.NC_APP_PASSWORD:
        return {"level": "warn", "text": "Nextcloud n'est pas relié à Jabba (Fichiers passe par les disques)."}
    return {"level": "ok", "text": "Nextcloud en marche et relié à Fichiers."}


def _data_disk():
    if data_lock.locked():
        return {"level": "bad", "text": "Verrouillé : tape ta phrase pour rouvrir tes données."}
    if data_lock._mark().get("encrypted"):
        return {"level": "ok", "text": "Chiffré et ouvert."}
    return {"level": "off", "text": "Pas chiffré (Disques › Chiffrement)."}


WAKES_TOO_MANY = 6  # réveils par jour, en moyenne : au-delà, le disque s'use pour rien


def _sleep():
    """Les disques USB qui devraient dormir : l'un d'eux est-il réveillé trop souvent (bilan sur 30 jours) ?"""
    names = list(disk_sleep.settings())
    if not names:
        return {"level": "off", "text": "Aucun disque à mettre en veille."}
    for name in names:
        report = disk_sleep.status(name).get("report") or {}
        if (report.get("wakes_per_day") or 0) > WAKES_TOO_MANY:
            top = (report.get("top") or [{}])[0].get("who")
            per_day = str(report["wakes_per_day"]).replace(".", ",")
            return {
                "level": "warn",
                "text": f"{name} se réveille {per_day} fois par jour" + (f", surtout {top}." if top else "."),
            }
    return {"level": "ok", "text": "Les disques dorment comme prévu."}


MIRROR_TEXTS = {
    "ok": ("ok", "Chaque fichier est sur deux disques."),
    "checking": ("ok", "Vérification du mois en cours."),
    "rebuilding": ("warn", "Le disque neuf se remplit : le miroir est fragile jusqu'à la fin."),
    "degraded": ("bad", "Un disque manque : plus de secours. Remplace-le."),
    "failed": ("bad", "Plus aucun disque sain."),
}


def _mirror(found):
    """Le plus mal en point des miroirs (un serveur sans miroir n'a pas cette ligne)."""
    order = list(MIRROR_TEXTS)
    worst = max(found, key=lambda array: order.index(array["health"]))
    level, text = MIRROR_TEXTS[worst["health"]]
    return {"level": level, "text": text}


def checks():
    if time.time() - _cache["t"] < 60 and _cache["v"] is not None:
        return _cache["v"]
    tool_list = tools.list_tools()
    rows = [
        ("donnees", "Disque de données", _data_disk, "#/accueil"),
        ("disques", "Disques", _disks, "#/disques"),
        ("veille", "Veille des disques", _sleep, "#/disques"),
        ("sauvegarde", "Sauvegarde", _backup, "#/sauvegardes"),
        ("mises-a-jour", "Mises à jour", _updates, "#/systeme"),
        ("place", "Place libre", _space, "#/disques"),
        ("outils", "Outils", lambda: _tools(tool_list), "#/outils"),
        ("nextcloud", "Nextcloud", lambda: _nextcloud(tool_list), "#/outils"),
    ]
    mirrors = raid.arrays()
    if mirrors:
        rows.insert(2, ("miroir", "Miroir des disques", lambda: _mirror(mirrors), "#/disques"))
    found = []
    for check_id, label, measure, link in rows:
        try:
            result = measure()
        except Exception:  # noqa: BLE001 — une ligne qui ne se lit pas ne cache pas les autres
            result = {"level": "warn", "text": "Impossible de lire cet état pour l'instant."}
        found.append({"id": check_id, "label": label, "link": link, **result})
    _cache.update(t=time.time(), v=found)
    return found
