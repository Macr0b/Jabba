"""Les miroirs de disques (services/raid.py, raid_watch.py, host/actions_raid.py) : lecture de l'état sans réveiller
les disques, alertes au bon moment, vérification mensuelle dans les heures de travail, gestes vérifiés, et pas de
conflit avec le reste de Jabba (chiffrement, écran Disques, veille, ajout automatique des disques)."""

import json
import time

import pytest

from host import actions
from host.action_common import ActionError
from services import auto_disks, disk_inventory, disk_sleep, raid, raid_watch

HEALTHY = """ARRAY=md0
MD_LEVEL=raid1
MD_DEVICES=2
MD_UUID=1111
MD_DEVICE_dev_sdb1_ROLE=0
MD_DEVICE_dev_sdb1_DEV=/dev/sdb1
MD_DEVICE_dev_sdc1_ROLE=1
MD_DEVICE_dev_sdc1_DEV=/dev/sdc1
SYS_sync_action=idle
SYS_sync_completed=none
SYS_degraded=0
SYS_mismatch_cnt=0
MEMBER_DISK_sdb1=sdb
MEMBER_DISK_sdc1=sdc
"""
DEGRADED = HEALTHY.replace("MD_DEVICE_dev_sdc1_ROLE=1", "MD_DEVICE_dev_sdc1_ROLE=faulty").replace(
    "SYS_degraded=0", "SYS_degraded=1"
)
REBUILDING = (
    HEALTHY.replace("SYS_degraded=0", "SYS_degraded=1")
    .replace("SYS_sync_action=idle", "SYS_sync_action=recover")
    .replace("SYS_sync_completed=none", "SYS_sync_completed=500 / 1000")
)
CHECKING = HEALTHY.replace("SYS_sync_action=idle", "SYS_sync_action=check").replace(
    "SYS_sync_completed=none", "SYS_sync_completed=250 / 1000"
)


def test_state_is_read_member_by_member():
    (array,) = raid.parse(HEALTHY)
    assert array["name"] == "md0" and array["level"] == "raid1" and array["health"] == "ok"
    assert [(m["partition"], m["disk"], m["role"]) for m in array["members"]] == [
        ("/dev/sdb1", "sdb", "active"),
        ("/dev/sdc1", "sdc", "active"),
    ]


@pytest.mark.parametrize(
    "text, health, progress",
    [(DEGRADED, "degraded", None), (REBUILDING, "rebuilding", 0.5), (CHECKING, "checking", 0.25)],
)
def test_health_and_progress(text, health, progress):
    (array,) = raid.parse(text)
    assert array["health"] == health and array["sync"]["progress"] == progress


def test_a_missing_disk_is_degraded_and_no_disk_left_is_failed():
    missing = HEALTHY.replace("MD_DEVICE_dev_sdc1_ROLE=1\nMD_DEVICE_dev_sdc1_DEV=/dev/sdc1\n", "")
    assert raid.parse(missing)[0]["health"] == "degraded" and raid.parse(missing)[0]["missing"] == 1
    none_left = DEGRADED.replace("MD_DEVICE_dev_sdb1_ROLE=0", "MD_DEVICE_dev_sdb1_ROLE=faulty")
    assert raid.parse(none_left)[0]["health"] == "failed"


def test_non_raid_md_devices_are_ignored():
    assert raid.parse("ARRAY=md9\nMD_LEVEL=container\n") == []


def test_actions_are_checked():
    command, _ = actions.build("raid_add", {"array": "md0", "device": "/dev/sdd"})
    assert command[-2:] == ["/dev/md0", "/dev/sdd"]
    for bad in ({"array": "md0; rm", "device": "/dev/sdd"}, {"array": "md0", "device": "/dev/sdd; ls"}):
        with pytest.raises(ActionError):
            actions.build("raid_add", bad)
    with pytest.raises(ActionError):
        actions.build("raid_retire", {"array": "md0", "partition": "/etc/passwd"})
    with pytest.raises(ActionError):
        actions.build("raid_check", {"array": "md0", "mode": "repair"})
    command, _ = actions.build("raid_check", {"array": "md0", "mode": "start", "from": 1234})
    assert command[-3:] == ["md0", "start", "1234"]


@pytest.fixture
def server(tmp_path, monkeypatch):
    """Un faux serveur : l'état du miroir à rendre, les actions demandées, les alertes envoyées."""
    world = {"state": HEALTHY, "asked": [], "alerts": [], "working": True, "pause_at": "600"}

    def run_action(name, **args):
        world["asked"].append((name, args))
        if name == "raid_state":
            return 0, world["state"], ""
        if name == "raid_check" and args.get("mode") == "pause":
            return 0, world["pause_at"], ""
        return 0, "", ""

    monkeypatch.setattr(raid.commands, "run_action", run_action)
    monkeypatch.setattr(raid_watch.commands, "run_action", run_action)
    monkeypatch.setattr(raid.config, "DEMO", False)
    monkeypatch.setattr(raid_watch.config, "DEMO", False)
    monkeypatch.setattr(raid_watch, "FILE", str(tmp_path / "miroirs.json"))
    monkeypatch.setattr(raid_watch.heavy_hours, "is_now", lambda now=None: world["working"])
    monkeypatch.setattr(raid_watch.notifications, "send", lambda kind, title, text, **k: world["alerts"].append(title))
    monkeypatch.setattr(raid_watch.activity_log, "record", lambda *a, **k: None)
    monkeypatch.setattr(raid.activity_log, "record", lambda *a, **k: None)
    return world


def test_one_alert_when_a_disk_is_lost_then_when_rebuilt(server):
    server["working"] = False
    raid_watch.watch()
    server["state"] = DEGRADED
    raid_watch.watch()
    raid_watch.watch()  # pas deux fois la même alerte
    server["state"] = REBUILDING
    raid_watch.watch()
    server["state"] = HEALTHY
    raid_watch.watch()
    assert server["alerts"] == ["Miroir : un disque manque (md0)", "Miroir réparé (md0)"]


def test_debian_timers_are_switched_off_once(server):
    server["working"] = False
    raid_watch.watch()
    raid_watch.watch()
    assert [a for n, a in server["asked"] if n == "raid_check"] == [{"array": "md0", "mode": "timers"}]


def test_monthly_check_runs_in_working_hours_pauses_and_resumes(server):
    now = time.time()
    raid_watch.watch(now)  # heures de travail : elle démarre au début
    assert ("raid_check", {"array": "md0", "mode": "start", "from": 0}) in server["asked"]
    server["state"], server["working"] = CHECKING, False
    raid_watch.watch(now)  # fin des heures de travail : pause, position gardée
    assert raid_watch.check_state("md0", now)["position"] == 600
    server["state"], server["working"] = HEALTHY, True
    raid_watch.watch(now)  # le lendemain : reprise où elle en était
    assert ("raid_check", {"array": "md0", "mode": "start", "from": 600}) in server["asked"]
    raid_watch.watch(now)  # le noyau l'a finie : faite pour le mois, plus relancée
    state = raid_watch.check_state("md0", now)
    assert state["done"] and state["mismatch"] == 0
    starts = [a for n, a in server["asked"] if n == "raid_check" and a.get("mode") == "start"]
    raid_watch.watch(now)
    assert [a for n, a in server["asked"] if n == "raid_check" and a.get("mode") == "start"] == starts


def test_no_check_on_a_damaged_mirror(server):
    server["state"] = DEGRADED
    raid_watch.watch()
    assert not [a for n, a in server["asked"] if n == "raid_check" and a.get("mode") == "start"]


def test_add_only_a_free_internal_disk(server, monkeypatch):
    monkeypatch.setattr(raid, "replacement_candidates", lambda: [{"device": "/dev/sdd"}])
    with pytest.raises(raid.ServiceError):
        raid.add_disk("md0", "/dev/sdb", "admin")  # un disque du miroir lui-même
    assert raid.add_disk("md0", "/dev/sdd", "admin")["ok"]
    with pytest.raises(raid.ServiceError):
        raid.retire("md0", "/dev/sdz1", "admin")  # pas un membre


TREE = {
    "blockdevices": [
        {"name": "nvme0n1", "type": "disk", "children": [{"name": "nvme0n1p2", "mountpoint": "/", "fstype": "ext4"}]},
        {"name": "sdb", "type": "disk", "tran": "sata", "children": [{"name": "sdb1", "fstype": "linux_raid_member"}]},
        {"name": "sdc", "type": "disk", "tran": "sata", "children": [{"name": "sdc1", "fstype": "linux_raid_member"}]},
        {"name": "sdd", "type": "disk", "tran": "sata", "size": "4000", "children": []},
        {"name": "sde", "type": "disk", "tran": "usb", "size": "4000", "children": []},
    ]
}


def test_replacement_candidates_never_a_member_the_system_or_usb(server, monkeypatch):
    real = raid.commands.run_action

    def run_action(name, **args):
        return (0, json.dumps(TREE), "") if name == "disk_tree" else real(name, **args)

    monkeypatch.setattr(raid.commands, "run_action", run_action)
    assert [disk["device"] for disk in raid.replacement_candidates()] == ["/dev/sdd"]


def test_disks_screen_shows_members_as_mirror_not_unused():
    member = {
        "name": "sdb1",
        "size": 4000,
        "fstype": "linux_raid_member",
        "children": [{"name": "md0", "type": "raid1", "children": [{"name": "jabba-data", "mountpoint": "/srv/data"}]}],
    }
    context = {"usage": {}, "known": {}, "by_uuid": {}, "auto": set(), "forgotten": set()}
    shown = disk_inventory._partition(member, context)
    assert shown["mirror"] == "md0" and shown["mount"] == "/srv/data" and shown["role"] == "Miroir md0 · Données"
    assert disk_inventory._mounts([member]) == ["/srv/data"]


def test_mirror_disks_go_to_sleep_too(monkeypatch):
    monkeypatch.setattr(disk_sleep.raid, "member_disks", lambda: {"sdb": "md0", "sdc": "md0"})
    assert disk_sleep._mirror_disks() == {"Miroir md0 · sdb": "/dev/sdb", "Miroir md0 · sdc": "/dev/sdc"}
    assert disk_sleep._device_for("Miroir md0 · sdc") == "/dev/sdc"
    assert disk_sleep._path("Miroir md0 · sdc") == "/srv/data"  # qui s'en sert : le disque de données
    monkeypatch.setattr(disk_sleep.files_source, "known_disks", lambda: {})
    monkeypatch.setattr(disk_sleep.config, "DEMO", False)
    monkeypatch.setattr(disk_sleep, "_read", lambda: {})
    assert set(disk_sleep.settings()) == {"Miroir md0 · sdb", "Miroir md0 · sdc"}


def test_automatic_disk_adding_never_takes_a_mirror_disk(monkeypatch):
    """Même branché en USB (un boîtier), un disque de miroir n'est jamais ajouté comme disque externe."""
    usb_member = {
        "blockdevices": [
            {
                "name": "sdf",
                "type": "disk",
                "tran": "usb",
                "children": [{"name": "sdf1", "fstype": "linux_raid_member", "uuid": "abcd-1234", "size": str(10**12)}],
            }
        ]
    }
    monkeypatch.setattr(auto_disks.commands, "run_action", lambda name, **a: (0, json.dumps(usb_member), ""))
    monkeypatch.setattr(auto_disks, "fstab_uuids", lambda fstab: set())
    assert auto_disks.candidates() == ([], [])  # ni ajouté, ni signalé « illisible »


def test_an_unencrypted_mirror_can_be_encrypted(tmp_path):
    """data_state.sh : /dev/md0 n'a pas de disque parent ; il compte quand même comme un disque à part."""
    import os
    import subprocess

    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "findmnt").write_text(
        "#!/bin/sh\ncase \"$*\" in\n *'-o SOURCE /srv/data'*) echo /dev/md0 ;;\n *'-o FSTYPE'*) echo ext4 ;;\n"
        " *'-o SOURCE /'*) echo /dev/nvme0n1p2 ;;\n *'-o TARGET'*) echo /srv/data ;;\n *) exit 0 ;;\nesac\n"
    )
    (fake / "lsblk").write_text(
        '#!/bin/sh\ncase "$*" in\n *nvme0n1p2*) echo nvme0n1 ;;\n *SIZE*) echo 4000 ;;\n *) echo ;;\nesac\n'
    )
    for tool in fake.iterdir():
        tool.chmod(0o755)
    script = os.path.join(os.path.dirname(raid.__file__), "..", "host", "scripts", "data_state.sh")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    output = subprocess.run(["sh", script], capture_output=True, text=True, env=env).stdout
    assert "separate=1" in output and "device=/dev/md0" in output
