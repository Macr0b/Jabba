"""Les voyants des baies d'un NAS de la série DX/DXP : ils disent l'état de chaque disque, sans programme à part.

Seulement sur un NAS reconnu (série DX/DXP) (son nom de modèle) et dont le contrôleur des voyants répond (lecture du voyant
de marche, somme vérifiée) : ailleurs, rien n'apparaît. Activé tout seul la première fois qu'il répond ; un
interrupteur le coupe (Disques). Les outils I²C de Debian (i2c-tools) sont posés au premier besoin.

Ce que montrent les voyants (lu dans ce que Jabba sait déjà, sans jamais réveiller un disque) :
  marche : blanc ; réseau : blanc ;
  baie : vert = disque en service ; vert faible = il dort ; orange qui respire = recopie ou vérification du miroir ;
         orange = santé à surveiller ; rouge qui clignote = en panne ou critique ; éteint = baie vide ;
         blanc qui clignote = « Repérer » (pour trouver la baie d'un disque, 2 minutes) ;
  la nuit (22 h à 7 h), tout est plus faible.
Baie d'un disque : son port SATA (ata1 = baie 1), comme les autres outils pour ces NAS.

Sommaire :
  MODELS, NIGHT, LOCATE_SECONDS, LOOKS (l'aspect de chaque état), WHITE, GREEN, ORANGE, RED
  model_bays(name)       : le nombre de baies d'un modèle reconnu, sinon 0
  status_ok(text)        : la lecture du voyant de marche est-elle valable (11 octets, somme juste) ?
  desired(view, now)     : {voyant: (mode, (r, g, b), luminosité)} voulu pour cet état du serveur
  commands_for(look)     : les ordres à envoyer pour obtenir cet aspect
  status()               : {supported, model, enabled, bays} pour l'écran Disques
  set_enabled(on, who)   : l'interrupteur
  locate(bay, who)       : fait clignoter la baie 2 minutes
  watch(now)             : chaque minute : met les voyants à jour (n'envoie que ce qui change)
  bay_of_disks()         : {« sdb »: 2} : la baie de chaque disque (pour guider un remplacement), {} ailleurs
  interne : FILE, _STATE, _read, _write, _probe, _ports, _bay_states, _view, _send
"""

import os
import time

import config
from host import commands
from services import activity_log, disk_health, disk_sleep, json_files, raid

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
FILE = os.path.join(DATA_DIR, "voyants.json")
# Les modèles dont le contrôleur des voyants est à l'adresse 0x3a, et leurs baies (pas le DXP480T : autre puce).
MODELS = {"DXP2800": 2, "DXP4800": 4, "DXP6800": 6, "DXP8800": 8, "DX4600": 4, "DX4700": 4}
NIGHT = (22, 7)
LOCATE_SECONDS = 120
WHITE, GREEN, ORANGE, RED = (255, 255, 255), (0, 255, 0), (255, 120, 0), (255, 0, 0)
_STATE = {"probe": None, "ports": None, "ports_at": 0.0, "sent": {}, "locate": {}}


def model_bays(name):
    name = (name or "").upper().replace(" ", "")
    if "DXP480T" in name:
        return 0
    return next((bays for key, bays in MODELS.items() if key in name), 0)


def status_ok(text):
    values = [int(part, 16) for part in (text or "").split() if part.startswith("0x")]
    return len(values) == 11 and sum(values[:9]) == (values[9] << 8) + values[10]


def _read():
    data = json_files.load(FILE, {}) or {}
    return {"enabled": None, **data}


def _write(data):
    json_files.save(FILE, data)


def _probe():
    """Une fois par démarrage de Jabba : le modèle, le bus, et le contrôleur répond-il ?"""
    if _STATE["probe"] is None:
        code, output, _ = commands.run_action("bay_leds_probe")
        values = dict(line.partition("=")[::2] for line in output.splitlines()) if code == 0 else {}
        if values.get("tools") == "0" and model_bays(values.get("model")):
            commands.run_action("install_i2c_tools")
            code, output, _ = commands.run_action("bay_leds_probe")
            values = dict(line.partition("=")[::2] for line in output.splitlines()) if code == 0 else {}
        bays = model_bays(values.get("model"))
        working = bool(bays) and values.get("bus", "").isdigit() and status_ok(values.get("status"))
        _STATE["probe"] = {"model": values.get("model", ""), "bays": bays, "bus": values.get("bus"), "ok": working}
    return _STATE["probe"]


def _ports(now):
    """{baie: /dev/sdX} d'après le port SATA de chaque disque (relu toutes les 10 minutes)."""
    if _STATE["ports"] is None or now - _STATE["ports_at"] > 600:
        code, output, _ = commands.run_action("bay_leds_ports")
        found = {}
        for line in output.splitlines() if code == 0 else []:
            disk, _, port = line.partition(" ")
            if port.isdigit() and int(port) > 0:
                found[int(port)] = f"/dev/{disk}"
        _STATE.update(ports=found, ports_at=now)
    return _STATE["ports"]


def _bay_states(view, bays, now):
    """L'état de chaque baie : empty, ok, asleep, busy, watch, broken, locate."""
    states = {}
    for bay in range(1, bays + 1):
        device = view["ports"].get(bay)
        if _STATE["locate"].get(bay, 0) > now:
            states[bay] = "locate"
        elif not device:
            states[bay] = "empty"
        elif device in view["broken"] or view["health"].get(device) == "critical":
            states[bay] = "broken"
        elif device in view["busy"]:
            states[bay] = "busy"
        elif view["health"].get(device) == "watch":
            states[bay] = "watch"
        else:
            states[bay] = "asleep" if device in view["asleep"] else "ok"
    return states


LOOKS = {
    "ok": ("on", GREEN, 255),
    "asleep": ("on", GREEN, 40),
    "busy": ("breath", ORANGE, 255),
    "watch": ("on", ORANGE, 255),
    "broken": ("blink", RED, 255),
    "locate": ("blink", WHITE, 255),
    "empty": ("off", (0, 0, 0), 0),
}


def desired(view, now):
    hour = time.localtime(now).tm_hour
    night = hour >= NIGHT[0] or hour < NIGHT[1]
    looks = {0: ("on", WHITE, 255), 1: ("on", WHITE, 255)}
    for bay, state in _bay_states(view, view["bays"], now).items():
        looks[bay + 1] = LOOKS[state]
    if night:
        looks = {led: (mode, color, max(8, light // 4)) for led, (mode, color, light) in looks.items()}
    return looks


def commands_for(look):
    """Couleur, luminosité, puis le mode : allumé, éteint, clignote (0,5 s) ou respire (2 s)."""
    mode, (red, green, blue), light = look
    if mode == "off":
        return [(3, [0, 0, 0, 0])]
    steps = [(2, [red, green, blue, 0]), (1, [light, 0, 0, 0])]
    if mode == "blink":
        return steps + [(4, [500 >> 8, 500 & 255, 500 >> 8, 500 & 255])]
    if mode == "breath":
        return steps + [(5, [2000 >> 8, 2000 & 255, 2000 >> 8, 2000 & 255])]
    return steps + [(3, [1, 0, 0, 0])]


def _view(bays, now):
    """Ce que Jabba sait des disques, sans les réveiller : miroirs, santé lue, veille."""
    broken, busy = set(), set()
    for array in raid.arrays():
        for member in array["members"]:
            device = f"/dev/{member['disk']}"
            if member["role"] == "faulty":
                broken.add(device)
            elif array["health"] in ("rebuilding", "checking", "reshaping"):
                busy.add(device)
    health = {disk.get("device"): disk["state"] for disk in disk_health.summary()["disks"]}
    asleep = {device for name, device in disk_sleep._mirror_disks().items() if disk_sleep.status(name).get("asleep")}
    return {"bays": bays, "ports": _ports(now), "broken": broken, "busy": busy, "health": health, "asleep": asleep}


def _send(bus, looks):
    for led, look in looks.items():
        if _STATE["sent"].get(led) == look:
            continue
        done = all(
            commands.run_action("bay_leds_set", bus=int(bus), led=led, command=command, params=params)[0] == 0
            for command, params in commands_for(look)
        )
        if done:
            _STATE["sent"][led] = look


def status():
    if config.DEMO:
        return {"supported": False}
    probe = _probe()
    if not probe["ok"]:
        return {"supported": False, "model": probe["model"]}
    now = time.time()
    states = _bay_states(_view(probe["bays"], now), probe["bays"], now)
    return {
        "supported": True,
        "model": probe["model"],
        "enabled": _read()["enabled"] is not False,
        "bays": [{"bay": bay, "device": _ports(now).get(bay), "state": state} for bay, state in states.items()],
    }


def bay_of_disks():
    if config.DEMO:
        return {"sdb": 1, "sdc": 2, "sdd": 3, "sde": 4}
    probe = _probe()
    if not probe["bays"]:
        return {}
    return {device.removeprefix("/dev/"): bay for bay, device in _ports(time.time()).items()}


def set_enabled(on, who):
    _write({**_read(), "enabled": bool(on)})
    _STATE["sent"] = {}
    activity_log.record("disk", "Voyants des baies : " + ("activés" if on else "laissés au système"), who)
    if not on and _probe()["ok"]:
        _send(_probe()["bus"], {led: ("on", WHITE, 255) for led in range(2)})


def locate(bay, who):
    probe = _probe()
    if not probe["ok"] or not 1 <= bay <= probe["bays"]:
        raise ValueError("Baie inconnue.")
    _STATE["locate"][bay] = time.time() + LOCATE_SECONDS
    activity_log.record("disk", f"Voyant de la baie {bay} : repérage", who)
    watch()


def watch(now=None):
    if config.DEMO:
        return
    probe = _probe()
    if not probe["ok"] or _read()["enabled"] is False:
        return
    now = now or time.time()
    _send(probe["bus"], desired(_view(probe["bays"], now), now))
