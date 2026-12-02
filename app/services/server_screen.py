"""L'écran branché sur le serveur : il s'éteint après 1 minute sans activité, et le reste.

L'installeur pose consoleblank=60, mais tout ce qui s'écrit sur l'écran le rallume (un message du
noyau, par exemple quand le processeur chauffe). Jabba remet donc le délai en place et ne laisse
plus passer que les messages graves, à chaque démarrage puis une fois par jour
(action « screen_sleep », script host/scripts/screen_sleep.sh).

Sommaire :
  apply()   : remet le délai et le niveau des messages ; renvoie ce que le serveur indique
  watch()   : appelé par watchers.py (au démarrage de Jabba, puis une fois par jour)
"""

import time

import config
from host import actions, commands

STATE = {"last": 0.0, "status": ""}
EVERY = 86400


def apply():
    code, output, _ = commands.run_action("screen_sleep")
    STATE["status"] = output.strip() if code == 0 else ""
    return STATE["status"]


def watch():
    if config.DEMO or time.time() - STATE["last"] < EVERY:
        return
    STATE["last"] = time.time()
    try:
        apply()
    except actions.ActionError:
        pass
