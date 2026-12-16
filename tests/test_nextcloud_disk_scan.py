"""Nextcloud laisse dormir les disques USB : il ne relit plus un disque de lui-même, Jabba le fait relire quand
le disque est réveillé de toute façon (au plus toutes les 6 heures)."""

import json

import pytest

from services import nextcloud_disk_scan as scan

MOUNTS = [
    {
        "mount_id": 3,
        "mount_point": "/R2-D2",
        "configuration": {"datadir": "/mnt/disques/R2-D2"},
        "options": {"filesystem_check_changes": 1, "readonly": True},
        "applicable_users": [],
        "applicable_groups": ["admin"],
    },
    {
        "mount_id": 4,
        "mount_point": "/Famille",
        "configuration": {"datadir": "/mnt/disques/R2-D2/Photos/Famille"},
        "options": {"filesystem_check_changes": 0},
        "applicable_users": ["lea"],
        "applicable_groups": [],
    },
    {
        "mount_id": 1,
        "mount_point": "/Films et séries",
        "configuration": {"datadir": "/mnt/media"},
        "options": {},
        "applicable_users": [],
        "applicable_groups": [],
    },
    {
        "mount_id": 5,
        "mount_point": "/C-3PO",
        "configuration": {"datadir": "/mnt/disques/C-3PO"},
        "options": {},
        "applicable_users": [],
        "applicable_groups": ["admin"],
    },
]


@pytest.fixture
def occ(monkeypatch):
    calls = []

    def fake(args, timeout=60, **kwargs):
        calls.append(args)
        if args[0] == "files_external:list":
            return 0, json.dumps(MOUNTS), ""
        return 0, "", ""

    monkeypatch.setattr(scan.commands, "occ", fake)
    monkeypatch.setattr(scan.config, "NC_USER", "rob")
    monkeypatch.setattr(scan, "_last_quiet", {"t": 0.0})
    monkeypatch.setattr(scan, "_last_scan", {})
    monkeypatch.setattr(
        scan.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda self: target(*args)})()
    )
    return calls


def test_only_usb_disk_folders_stop_checking(occ):
    assert scan.quiet_mounts(now=10_000) == [3, 5]  # 4 l'est déjà, 1 n'est pas sur un disque USB
    assert ["files_external:option", "3", "filesystem_check_changes", "0"] in occ
    assert scan.quiet_mounts(now=10_100) == []  # une fois par heure, pas à chaque passage


def test_rescan_when_awake_at_most_every_six_hours(occ):
    assert scan.rescan("R2-D2", now=50_000)
    scans = [args for args in occ if args[0] == "files:scan"]
    assert scans == [["files:scan", "--path=/rob/files/R2-D2"], ["files:scan", "--path=/lea/files/Famille"]]
    assert not scan.rescan("R2-D2", now=50_000 + 3600)  # réveillé encore une heure après : pas de nouvelle relecture
    assert scan.rescan("R2-D2", now=50_000 + 7 * 3600)
    assert not scan.rescan("BB-8", now=50_000)  # aucun dossier de Nextcloud sur ce disque
