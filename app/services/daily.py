"""Un réglage du serveur remis en place au démarrage de Jabba, puis à intervalle régulier (une fois par jour
le plus souvent) : écran qui s'éteint, économies d'énergie… Rien en démonstration ; un refus est sans suite
(le réglage sera retenté au prochain passage).

Sommaire :
  run_every(state, every, apply) : lance `apply()` si `every` secondes sont passées depuis state["last"]
"""

import time

import config
from host import actions


def run_every(state, every, apply):
    if config.DEMO or time.time() - state["last"] < every:
        return
    state["last"] = time.time()
    try:
        apply()
    except actions.ActionError:
        pass
