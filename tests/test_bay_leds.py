"""Les voyants des baies d'un NAS de la série DX/DXP (services/bay_leds.py, host/actions_leds.py) : seulement sur un modèle
reconnu dont le contrôleur répond ; l'état de chaque baie vient de ce que Jabba sait déjà ; ordres vérifiés ;
rien n'est renvoyé s'il n'a pas changé."""

import time

import pytest

from host import actions
from host.action_common import ActionError
from services import bay_leds

# La lecture du voyant de marche : 9 octets, puis leur somme sur 2 octets.
STATUS = "0x01 0xff 0xff 0xff 0xff 0x00 0x00 0x00 0x00 0x03 0xfd"


def test_models_and_bays():
    assert bay_leds.model_bays("DXP4800 Plus") == 4 and bay_leds.model_bays("DXP2800") == 2
    assert bay_leds.model_bays("DXP480T Plus") == 0  # autre puce, autre adresse
    assert bay_leds.model_bays("ThinkCentre M720q") == 0


def test_controller_answer_is_checked():
    assert bay_leds.status_ok(STATUS)
    assert not bay_leds.status_ok(STATUS.replace("0xfd", "0xfe"))
    assert not bay_leds.status_ok("") and not bay_leds.status_ok("Error: Read failed")


def test_led_orders_are_checked():
    command, _ = actions.build("bay_leds_set", {"bus": 0, "led": 3, "command": 2, "params": [0, 255, 0, 0]})
    assert command[-7:] == ["0", "3", "2", "0", "255", "0", "0"]
    for bad in (
        {"bus": 0, "led": 10, "command": 2, "params": [0, 0, 0, 0]},
        {"bus": 0, "led": 3, "command": 9, "params": [0, 0, 0, 0]},
        {"bus": 0, "led": 3, "command": 2, "params": [0, 256, 0, 0]},
        {"bus": "0; rm", "led": 3, "command": 2, "params": [0, 0, 0, 0]},
        {"bus": 0, "led": 3, "command": 2, "params": [0, 0, 0]},
    ):
        with pytest.raises(ActionError):
            actions.build("bay_leds_set", bad)


def test_orders_for_each_look():
    assert bay_leds.commands_for(("off", (0, 0, 0), 0)) == [(3, [0, 0, 0, 0])]
    assert bay_leds.commands_for(("on", (0, 255, 0), 40))[-1] == (3, [1, 0, 0, 0])
    assert bay_leds.commands_for(("blink", (255, 0, 0), 255))[-1] == (4, [1, 244, 1, 244])  # 500 ms
    assert bay_leds.commands_for(("breath", (255, 120, 0), 255))[-1] == (5, [7, 208, 7, 208])  # 2 s


def view(**changes):
    base = {
        "bays": 4,
        "ports": {1: "/dev/sdb", 2: "/dev/sdc", 3: "/dev/sdd"},
        "broken": set(),
        "busy": set(),
        "health": {},
        "asleep": set(),
    }
    return {**base, **changes}


NOON = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1))
NIGHT = time.mktime((2026, 12, 21, 23, 0, 0, 0, 0, -1))


def test_each_bay_says_the_state_of_its_disk(monkeypatch):
    monkeypatch.setattr(bay_leds, "_STATE", {**bay_leds._STATE, "locate": {}})
    looks = bay_leds.desired(view(broken={"/dev/sdc"}, health={"/dev/sdd": "watch"}, asleep={"/dev/sdb"}), NOON)
    assert looks[2] == bay_leds.LOOKS["asleep"]  # baie 1
    assert looks[3] == bay_leds.LOOKS["broken"]  # baie 2
    assert looks[4] == bay_leds.LOOKS["watch"]  # baie 3
    assert looks[5] == bay_leds.LOOKS["empty"]  # baie 4
    assert looks[0][0] == "on" and looks[1][0] == "on"  # marche, réseau


def test_critical_health_and_rebuild_and_locate(monkeypatch):
    monkeypatch.setattr(bay_leds, "_STATE", {**bay_leds._STATE, "locate": {3: NOON + 60}})
    looks = bay_leds.desired(view(health={"/dev/sdb": "critical"}, busy={"/dev/sdc"}), NOON)
    assert looks[2] == bay_leds.LOOKS["broken"] and looks[3] == bay_leds.LOOKS["busy"]
    assert looks[4] == bay_leds.LOOKS["locate"]


def test_dimmer_at_night(monkeypatch):
    monkeypatch.setattr(bay_leds, "_STATE", {**bay_leds._STATE, "locate": {}})
    assert bay_leds.desired(view(), NIGHT)[2][2] < bay_leds.desired(view(), NOON)[2][2]


@pytest.fixture
def nas(tmp_path, monkeypatch):
    sent = []

    def run_action(name, **args):
        if name == "bay_leds_probe":
            return 0, f"model=DXP4800 Plus\nbus=0\ntools=1\nstatus={STATUS}\n", ""
        if name == "bay_leds_ports":
            return 0, "sda 0\nsdb 1\nsdc 2\n", ""
        if name == "bay_leds_set":
            sent.append((args["led"], args["command"]))
        return 0, "", ""

    monkeypatch.setattr(bay_leds.commands, "run_action", run_action)
    monkeypatch.setattr(bay_leds.config, "DEMO", False)
    monkeypatch.setattr(bay_leds, "FILE", str(tmp_path / "voyants.json"))
    monkeypatch.setattr(bay_leds, "_STATE", {"probe": None, "ports": None, "ports_at": 0.0, "sent": {}, "locate": {}})
    monkeypatch.setattr(bay_leds.raid, "arrays", lambda: [])
    monkeypatch.setattr(bay_leds.disk_health, "summary", lambda: {"disks": []})
    monkeypatch.setattr(bay_leds.disk_sleep, "_mirror_disks", lambda: {})
    monkeypatch.setattr(bay_leds.activity_log, "record", lambda *a, **k: None)
    return sent


def test_only_changes_are_sent(nas):
    bay_leds.watch(NOON)
    first = len(nas)
    assert first > 0
    bay_leds.watch(NOON)
    assert len(nas) == first  # rien n'a changé : rien n'est renvoyé


def test_switched_off_leaves_the_leds_alone(nas):
    bay_leds.set_enabled(False, "admin")
    nas.clear()
    bay_leds.watch(NOON)
    assert nas == []
    assert bay_leds.status()["enabled"] is False


def test_bays_of_disks_from_sata_ports(nas):
    assert bay_leds.bay_of_disks() == {"sdb": 1, "sdc": 2}  # sda (port 0 : pas une baie) n'en a pas


def test_nothing_on_other_machines(nas, monkeypatch):
    monkeypatch.setattr(
        bay_leds.commands, "run_action", lambda name, **a: (0, "model=OptiPlex 3080\nbus=0\ntools=0\n", "")
    )
    assert bay_leds.status() == {"supported": False, "model": "OptiPlex 3080"}
    assert bay_leds.bay_of_disks() == {}
