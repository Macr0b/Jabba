"""Le passage en RAID 6 (services/raid_grow.py, host/scripts/raid_convert.sh) : proposé seulement quand il peut se
faire (miroir entier de deux disques, format 1.2, deux disques libres assez grands), une sauvegarde fraîche avant,
une transformation qui revient au miroir si elle est refusée, l'alerte de fin et le disque de données agrandi."""

import os
import subprocess

import pytest
from conftest import ROOT
from test_raid import HEALTHY, server  # noqa: F401  (la fixture du faux serveur)

from host import actions
from host.action_common import ActionError, script
from services import raid, raid_grow, raid_watch

SIZED = (
    HEALTHY
    + "MD_METADATA=1.2\nSYS_size=3998639865856\nMEMBER_SIZE_sdb1=4000787030016\nMEMBER_SIZE_sdc1=4000787030016\n"
)
FOUR = "".join(
    f"MD_DEVICE_dev_{p}_ROLE={n}\nMD_DEVICE_dev_{p}_DEV=/dev/{p}\nMEMBER_DISK_{p}={p[:3]}\n"
    for n, p in ((2, "sdd1"), (3, "sde1"))
)
RESHAPING = (
    (SIZED + FOUR)
    .replace("MD_LEVEL=raid1", "MD_LEVEL=raid6")
    .replace("MD_DEVICES=2", "MD_DEVICES=4")
    .replace("SYS_sync_action=idle", "SYS_sync_action=reshape")
    .replace("SYS_sync_completed=none", "SYS_sync_completed=100 / 1000")
)
FREE = [
    {"device": "/dev/sdf", "size": 6001175126016, "model": "grand"},
    {"device": "/dev/sdd", "size": 4000787030016, "model": "neuf"},
    {"device": "/dev/sde", "size": 4000787030016, "model": "neuf"},
]


def test_state_tells_size_format_and_reshape():
    (array,) = raid.parse(SIZED)
    assert array["metadata"] == "1.2" and array["size"] == 3998639865856 and array["disk_size"] == 4000787030016
    (moving,) = raid.parse(RESHAPING)
    assert moving["health"] == "reshaping" and moving["sync"]["progress"] == 0.1


def test_offer_only_when_it_can_be_done():
    found = raid.parse(SIZED)
    offer = raid_grow.offer(found, FREE)
    assert offer["devices"] == ["/dev/sdd", "/dev/sde"]  # les plus petits qui conviennent, pas le grand
    assert offer["space_after"] == 2 * offer["space_now"] and not offer["missing"]
    assert 15 <= offer["hours"] <= 25  # 4 To : environ une journée
    assert raid_grow.offer(found, FREE[:1])["missing"] == 1  # un seul disque libre : il en manque un
    small = [{"device": "/dev/sdg", "size": 2 * 10**12, "model": "petit"}]
    assert raid_grow.offer(found, small) is None
    for text in (
        SIZED.replace("MD_METADATA=1.2", "MD_METADATA=1.0"),  # en-tête au bout : pas sur place
        SIZED.replace("SYS_degraded=0", "SYS_degraded=1"),  # abîmé : d'abord le remplacer
        RESHAPING,  # déjà en route
        SIZED.replace("SYS_sync_action=idle", "SYS_sync_action=recover"),
    ):
        assert raid_grow.offer(raid.parse(text), FREE) is None


def test_start_needs_two_free_disks_and_a_fresh_backup(server, monkeypatch):  # noqa: F811
    server["state"] = SIZED
    monkeypatch.setattr(raid, "replacement_candidates", lambda: FREE[1:])
    monkeypatch.setattr(raid_grow.data_lock, "backup_is_fresh", lambda: False)
    with pytest.raises(raid_grow.ServiceError, match="24 heures"):
        raid_grow.start("md0", "serveur-test")
    assert "raid_raid6" not in [name for name, _ in server["asked"]]
    monkeypatch.setattr(raid_grow.data_lock, "backup_is_fresh", lambda: True)
    with pytest.raises(raid_grow.ServiceError):
        raid_grow.start("md1", "serveur-test")
    monkeypatch.setattr(raid_grow.activity_log, "record", lambda *a, **k: None)
    assert raid_grow.start("md0", "serveur-test")["ok"]
    assert server["asked"][-1] == ("raid_raid6", {"array": "md0", "devices": ["/dev/sdd", "/dev/sde"]})
    monkeypatch.setattr(raid, "replacement_candidates", lambda: FREE[1:2])
    with pytest.raises(raid_grow.ServiceError, match="deux disques"):
        raid_grow.start("md0", "serveur-test")


def test_end_of_reshape_alerts_and_grows_the_data_disk(server, monkeypatch):  # noqa: F811
    server["working"] = False
    answers = iter(["failed", "failed", "grown"])
    monkeypatch.setattr(raid_grow, "finish", lambda array: next(answers))
    server["state"] = RESHAPING
    raid_watch.watch()
    assert server["alerts"] == []  # lancé par toi : pas d'alerte au départ
    server["state"] = RESHAPING.replace("SYS_sync_action=reshape", "SYS_sync_action=idle")
    raid_watch.watch()
    raid_watch.watch()
    assert server["alerts"] == []  # l'agrandissement refusé est réessayé
    raid_watch.watch()
    raid_watch.watch()
    assert server["alerts"] == ["RAID 6 prêt (md0)"]


def test_grow_gives_up_after_a_few_tries_and_says_so(server, monkeypatch):  # noqa: F811
    server["working"] = False
    monkeypatch.setattr(raid_grow, "finish", lambda array: "failed")
    server["state"] = RESHAPING
    raid_watch.watch()
    server["state"] = RESHAPING.replace("SYS_sync_action=reshape", "SYS_sync_action=idle")
    for _ in range(raid_watch.GROW_TRIES + 2):
        raid_watch.watch()
    assert server["alerts"] == ["RAID 6 prêt, place pas encore prise (md0)"]


def test_finish_says_what_happened(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(raid_grow.activity_log, "record", lambda *a, **k: None)
    monkeypatch.setattr(raid_grow.commands, "run_action", lambda name, **args: (0, "later\n", ""))
    assert raid_grow.finish({"name": "md0"}) == "later"
    monkeypatch.setattr(raid_grow.commands, "run_action", lambda name, **args: (1, "", "refus"))
    assert raid_grow.finish({"name": "md0"}) == "failed"


def test_actions_are_checked():
    command, _ = actions.build("raid_raid6", {"array": "md0", "devices": ["/dev/sdd", "/dev/sde"]})
    assert command[-3:] == ["/dev/md0", "/dev/sdd", "/dev/sde"] and "prepare_disk" in command[2]
    for bad in (["/dev/sdd"], ["/dev/sdd", "/dev/sde; reboot"], "/dev/sdd /dev/sde", None):
        with pytest.raises(ActionError):
            actions.build("raid_raid6", {"array": "md0", "devices": bad})
    command, _ = actions.build("raid_grow", {"array": "md0"})
    assert command[-1] == "/dev/md0"
    command, _ = actions.build("raid_add", {"array": "md0", "device": "/dev/sdd"})
    assert "prepare_disk" in command[2]  # le remplacement prépare le disque de la même façon


def test_the_transformation_comes_back_to_the_mirror_when_refused():
    text = script("raid_convert")
    assert text.index("--add") < text.index("--level=5") < text.index("--level=6 --raid-devices=4")
    refused = text.split("--level=6 --raid-devices=4")[1].split("fi\n")[0]
    assert "--level=1" in refused  # retour au miroir de départ
    assert "backup-file" not in text  # format 1.2 : sur place, sans fichier de secours (qui bloque la reprise)
    for check in ("MD_LEVEL=raid1", "MD_DEVICES=2", "MD_METADATA=1.2", "degraded"):
        assert check in text.split("prepare_disk")[0]


def _retire(tmp_path, level, devices, healthy, part="/dev/sdb1"):
    """raid_retire.sh face à un faux mdadm : rend vrai si le disque a été retiré."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    lines = [f"Raid Level : {level}", f"Raid Devices : {devices}"]
    lines += [f"   {n}   8   {n}   {n}   active sync   /dev/sd{'bcde'[n]}1" for n in range(healthy)]
    detail = "\\n".join(lines)
    (bin_dir / "mdadm").write_text(
        f'#!/bin/sh\ncase "$1" in --detail) printf "{detail}\\n" ;; --manage) echo "$*" >> {tmp_path}/fait ;; esac\n'
    )
    os.chmod(bin_dir / "mdadm", 0o755)
    path = os.path.join(ROOT, "app/host/scripts/raid_retire.sh")
    found = subprocess.run(
        ["sh", path, "/dev/md0", part], capture_output=True, text=True, env={"PATH": f"{bin_dir}:/usr/bin:/bin"}
    )
    return found.returncode == 0 and (tmp_path / "fait").exists()


def test_retire_keeps_what_is_needed_to_read_the_data(tmp_path):
    """Miroir : jamais le dernier disque sain. RAID 6 : deux disques peuvent manquer, pas trois."""
    assert _retire(tmp_path / "a", "raid1", 2, 2)
    assert not _retire(tmp_path / "b", "raid1", 2, 1)
    assert _retire(tmp_path / "c", "raid6", 4, 3)
    assert not _retire(tmp_path / "d", "raid6", 4, 2)


def test_no_monthly_check_and_busy_bays_while_reshaping(server, monkeypatch):  # noqa: F811
    """Pas de conflit : la vérification du mois attend la fin, et les baies des quatre disques disent « au travail »."""
    from services import bay_leds

    server["state"] = RESHAPING
    raid_watch.watch()
    assert not [args for name, args in server["asked"] if name == "raid_check" and args.get("mode") == "start"]
    monkeypatch.setattr(bay_leds.disk_health, "summary", lambda: {"disks": []})
    monkeypatch.setattr(bay_leds.disk_sleep, "_mirror_disks", lambda: {})
    monkeypatch.setattr(bay_leds, "_ports", lambda now: {})
    view = bay_leds._view({}, 0)
    assert view["busy"] == {"/dev/sdb", "/dev/sdc", "/dev/sdd", "/dev/sde"}
