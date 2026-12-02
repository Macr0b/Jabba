"""Économies d'énergie du serveur, et ce que consomme son processeur.

Réglages sans risque connu, remis à chaque démarrage de Jabba puis chaque jour (script
host/scripts/power_saving.sh) : disques moins souvent relus et réveillés, processeur moins souvent
réveillé et plus économe, liaison SATA et carte son endormies, Bluetooth coupé, Wi-Fi coupé s'il ne sert
pas. Jamais les ports USB ni le bus PCIe. /etc/jabba/sans-economies sur le serveur : rien n'est fait.
La consommation du processeur vient de son compteur d'énergie (RAPL), pour vérifier ce que ça change.

Sommaire :
  LABELS            : ce que veut dire chaque réglage, pour l'écran Système
  apply()           : remet les réglages en place ; renvoie ce qui l'est
  watch()           : appelé par watchers.py (au démarrage de Jabba, puis une fois par jour)
  cpu_watts()       : la consommation du processeur en watts (gardée 30 s), ou None
  summary()         : pour l'écran Système : réglages en place et consommation du processeur
"""

import time

import config
from host import actions, commands

LABELS = {
    "cache": "disques moins souvent relus et réveillés",
    "sata": "liaison du disque en économie",
    "son": "carte son endormie",
    "processeur": "processeur en mode économe",
    "bluetooth": "Bluetooth coupé",
    "wifi": "Wi-Fi coupé (le câble suffit)",
    "desactive": "désactivées sur ce serveur (/etc/jabba/sans-economies)",
}
STATE = {"last": 0.0, "applied": [], "watts": None, "measured": 0.0}
EVERY = 86400
MEASURE_EVERY = 30


def apply():
    code, output, _ = commands.run_action("power_saving")
    words = output.split() if code == 0 else []
    STATE["applied"] = [word for index, word in enumerate(words) if word in LABELS and word not in words[:index]]
    return STATE["applied"]


def watch():
    if config.DEMO or time.time() - STATE["last"] < EVERY:
        return
    STATE["last"] = time.time()
    try:
        apply()
    except actions.ActionError:
        pass


def cpu_watts():
    if config.DEMO:
        return 4.2
    if time.time() - STATE["measured"] >= MEASURE_EVERY:
        STATE["measured"] = time.time()
        code, output, _ = commands.run_action("power_draw")
        STATE["watts"] = round(int(output) / 1000, 1) if code == 0 and output.strip().isdigit() else None
    return STATE["watts"]


def summary():
    applied = ["cache", "sata", "processeur", "bluetooth", "wifi"] if config.DEMO else STATE["applied"]
    return {"cpu_watts": cpu_watts(), "savings": [LABELS[word] for word in applied]}
