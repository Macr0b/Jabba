"""Les actions sur les voyants des baies d'un NAS de la série DX/DXP (services/bay_leds.py) : reconnaître le matériel, lire le
port SATA de chaque disque (pour savoir dans quelle baie il est), changer un voyant, et poser les outils I²C de
Debian (i2c-tools) la première fois.

Chaque action : un nom, des paramètres vérifiés, une commande construite ici (host/actions.py les rassemble).
Sommaire : ACTIONS, le nom de chaque action et sa fonction.
  interne : _small_int, _leds_probe, _leds_ports, _leds_set, _install_i2c_tools
"""

from host.action_common import ActionError, script


def _small_int(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ActionError(f"{what} refusé : {value!r}")
    return str(value)


def _leds_probe(args):
    return ["sh", "-c", script("bay_leds"), "bay_leds", "probe"], 20


def _leds_ports(args):
    return ["sh", "-c", script("bay_leds"), "bay_leds", "ports"], 10


def _leds_set(args):
    params = args.get("params")
    if not isinstance(params, list) or len(params) != 4:
        raise ActionError("Quatre paramètres attendus")
    return [
        "sh",
        "-c",
        script("bay_leds"),
        "bay_leds",
        "set",
        _small_int(args.get("bus"), 0, 63, "Bus"),
        _small_int(args.get("led"), 0, 9, "Voyant"),
        _small_int(args.get("command"), 1, 5, "Commande"),
        *[_small_int(value, 0, 255, "Paramètre") for value in params],
    ], 10


def _install_i2c_tools(args):
    return ["apt-get", "install", "-y", "i2c-tools"], 600


ACTIONS = {
    "bay_leds_probe": _leds_probe,
    "bay_leds_ports": _leds_ports,
    "bay_leds_set": _leds_set,
    "install_i2c_tools": _install_i2c_tools,
}
