"""Santé des disques : lecture SMART une fois par jour, alerte au premier signe de fatigue.

Sommaire
- installed()            : smartmontools est-il installé sur le serveur ?
- assess(report)         : verdict d'un rapport « smartctl -j » : (état, raisons, détails).
- check_all()            : lit tous les disques, garde le résultat, alerte si un disque se dégrade.
- summary()              : le dernier résultat, pour l'écran Disques.
- watch_disk_health()    : appelé par la surveillance ; ne relit qu'une fois par 24 h.

On lit avec « -n standby » : un disque endormi n'est jamais réveillé pour l'occasion
(il sera lu au passage suivant). Les états :
- « bon »          : rien à signaler ;
- « a_surveiller » : quelques secteurs remplacés, usure avancée, chaleur ;
- « critique »     : le disque annonce lui-même sa panne prochaine, ou des secteurs illisibles.
  interne : _read_state, _write_state, _ata_counts, _physical_disks, _smart_report, _alert_if_worse
"""

import json
import os
import time

import config
from host import actions, commands
from services import disk_names, json_files, notifications

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "sante-disques.json")
CHECK_EVERY_SECONDS = 24 * 3600
HOT_CELSIUS = 55
WORN_PERCENT = 90
RANK = {"good": 0, "unknown": 0, "watch": 1, "critical": 2}
LABELS = {"good": "En bonne santé", "watch": "À surveiller", "critical": "Critique", "unknown": "Pas lu"}

# Attributs SMART des disques SATA qui comptent vraiment (identifiant → nom en clair).
ATA_ATTRIBUTES = {
    5: "secteurs remplacés",
    187: "erreurs non corrigées",
    197: "secteurs en attente de remplacement",
    198: "secteurs illisibles",
}


def _read_state():
    return json_files.load(STATE_FILE, {"disks": {}, "read": 0})


def _write_state(state):
    json_files.save(STATE_FILE, state)


def installed():
    if config.DEMO:
        return True
    return commands.run_action("smartctl_installed")[0] == 0


# ---------------------------------------------------------------- verdict
def _ata_counts(report):
    counts = {}
    for attribute in (report.get("ata_smart_attributes") or {}).get("table", []):
        if attribute.get("id") in ATA_ATTRIBUTES:
            counts[attribute["id"]] = int((attribute.get("raw") or {}).get("value") or 0)
    return counts


def assess(report):
    """(état, raisons en clair, détails : température, heures, usure)."""
    reasons = []
    level = "good"

    def worse(new_level, reason):
        nonlocal level
        reasons.append(reason)
        if RANK[new_level] > RANK[level]:
            level = new_level

    status = report.get("smart_status") or {}
    if status.get("passed") is False:
        worse("critical", "Le disque annonce lui-même une panne prochaine")
    counts = _ata_counts(report)
    for attribute_id, count in counts.items():
        if not count:
            continue
        name = ATA_ATTRIBUTES[attribute_id]
        serious = attribute_id in (197, 198) or count >= 50
        worse("critical" if serious else "watch", f"{count} {name}")
    nvme = report.get("nvme_smart_health_information_log") or {}
    if nvme.get("critical_warning"):
        worse("critical", "Alerte critique du disque NVMe")
    if nvme.get("media_errors"):
        worse("watch", f"{nvme['media_errors']} erreurs de lecture")
    used = nvme.get("percentage_used")
    if used is not None and used >= WORN_PERCENT:
        worse("watch", f"Usé à {used} %")
    temperature = (report.get("temperature") or {}).get("current")
    if temperature is not None and temperature >= HOT_CELSIUS:
        worse("watch", f"Chaud : {temperature} °C")
    details = {
        "temperature": temperature,
        "hours": (report.get("power_on_time") or {}).get("hours"),
        "wear": used,
        "counters": {str(key): value for key, value in counts.items()},
    }
    return level, reasons, details


# ---------------------------------------------------------------- lecture
def _physical_disks():
    code, output, _ = commands.run_action("disk_tree")
    if code != 0:
        return []
    try:
        devices = json.loads(output).get("blockdevices", [])
    except ValueError:
        return []
    return [
        device for device in devices if device.get("type") == "disk" and not device["name"].startswith(("loop", "zram"))
    ]


def _smart_report(path, usb):
    """Le rapport JSON, ou None si le disque dort (ou ne sait pas répondre)."""
    attempts = [False, True] if usb else [False]  # USB : on essaie aussi le pont « sat »
    for sat_bridge in attempts:
        try:
            code, output, _ = commands.run_action("disk_health", device=path, sat_bridge=sat_bridge)
        except actions.ActionError:
            return None
        try:
            report = json.loads(output)
        except ValueError:
            continue
        if code & 2 and "standby" in json.dumps(report.get("smartctl", {})).lower():
            return None  # endormi : on ne le réveille pas
        if (
            report.get("smart_status")
            or report.get("ata_smart_attributes")
            or report.get("nvme_smart_health_information_log")
        ):
            return report
    return None


DEMO_DISKS = {
    "demo-ssd": {
        "name": "Disque système",
        "state": "good",
        "reasons": [],
        "temperature": 36,
        "hours": 9120,
        "wear": None,
        "counters": {},
    },
    "demo-r2": {
        "name": "R2-D2",
        "state": "watch",
        "reasons": ["3 secteurs remplacés"],
        "temperature": 41,
        "hours": 21300,
        "wear": None,
        "counters": {"5": 3},
    },
}


def _alert_if_worse(before, now, device):
    """Une alerte quand un disque passe à un état pire, ou que ses compteurs d'erreurs grandissent."""
    level = now["state"]
    got_worse = RANK[level] > RANK.get(before.get("state", "good"), 0)
    counts_grew = (
        any(
            value > int((before.get("counters") or {}).get(attribute_id, 0))
            for attribute_id, value in (now.get("counters") or {}).items()
        )
        and level != "good"
    )
    if got_worse or (counts_grew and before):
        notifications.send(
            "disk_health",
            f"Disque {LABELS[level].lower()} : {now['name']}"
            + (f" ({device['model'].strip()})" if device.get("model") else ""),
            " · ".join(now["reasons"]) + ". Vérifie que la sauvegarde est à jour.",
            "/#/disques",
            family="disk",
        )


def check_all(now=None):
    now = time.time() if now is None else now
    if config.DEMO:
        state = {"disks": {key: {**value, "read": int(now)} for key, value in DEMO_DISKS.items()}, "read": int(now)}
        _write_state(state)
        return state
    state = _read_state()
    previous = state.get("disks", {})
    current = {}
    for device in _physical_disks():
        key = device.get("serial") or device["path"]
        name = disk_names.title(device)
        report = _smart_report(device["path"], device.get("tran") == "usb")
        if report is None:
            old = previous.get(key)
            current[key] = (
                {**old, "name": name, "device": device["path"], "asleep": True}
                if old
                else {"name": name, "device": device["path"], "state": "unknown", "reasons": [], "read": None}
            )
            continue
        level, reasons, details = assess(report)
        current[key] = {
            "name": name,
            "device": device["path"],
            "state": level,
            "reasons": reasons,
            "read": int(now),
            **details,
        }
        _alert_if_worse(previous.get(key, {}), current[key], device)
    state = {"disks": current, "read": int(now)}
    _write_state(state)
    return state


def summary():
    state = _read_state()
    return {
        "installed": installed(),
        "read": state.get("read") or None,
        "disks": [
            {"id": key, **value, "label_text": LABELS[value["state"]]} for key, value in state.get("disks", {}).items()
        ],
    }


def watch_disk_health():
    if not installed():
        return
    if time.time() - (_read_state().get("read") or 0) < CHECK_EVERY_SECONDS:
        return
    check_all()
