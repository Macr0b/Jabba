"""Les disques dorment : on ne relit un dossier que si son disque a été écrit ou rebranché, et on cherche
les disques branchés quand Linux annonce un branchement (plus toutes les 15 secondes)."""

import os

import pytest

from services import antivirus_disks, block_events, disk_activity, papers, video_library


@pytest.fixture
def fake_linux(tmp_path, monkeypatch):
    """Un /proc/self/mountinfo et un /sys/dev/block à nous : un disque monté sur /srv/r2d2."""
    sys_block = tmp_path / "block"
    (sys_block / "8:17").mkdir(parents=True)
    mountinfo = tmp_path / "mountinfo"
    state = {"mount": "120", "written": 500}

    def write():
        mountinfo.write_text(
            "26 1 254:0 / / rw - ext4 /dev/vda rw\n"
            f"{state['mount']} 26 8:17 / /srv/r2d2 ro - exfat /dev/sdb1 ro\n"
            "130 26 0:45 / /srv/reseau rw - nfs serveur:/films rw\n"
            "131 26 8:17 / /srv/avec\\040espace ro - exfat /dev/sdb1 ro\n"
        )
        (sys_block / "8:17" / "stat").write_text(f"10 0 80 0 3 0 {state['written']} 0 0 0 0\n")

    write()
    monkeypatch.setattr(disk_activity, "MOUNTINFO", str(mountinfo))
    monkeypatch.setattr(disk_activity, "SYS_BLOCK", str(sys_block))
    monkeypatch.setattr(disk_activity, "_SEEN", {})
    return state, write


def test_a_quiet_disk_is_not_read_again(fake_linux):
    state, write = fake_linux
    assert disk_activity.signature("/srv/r2d2/Films") == ("120", "8:17", 500)
    assert disk_activity.signature("/srv/avec espace") == ("131", "8:17", 500)
    assert disk_activity.changed("films", "/srv/r2d2/Films")  # première fois : on lit
    assert not disk_activity.changed("films", "/srv/r2d2/Films")  # rien écrit : il dort
    state["written"] = 520
    write()
    assert disk_activity.changed("films", "/srv/r2d2/Films")  # écrit : on relit
    state["mount"] = "140"  # débranché, rebranché (même lecture seule, nouveau montage)
    write()
    assert disk_activity.changed("films", "/srv/r2d2/Films")
    disk_activity.forget("films")
    assert disk_activity.changed("films", "/srv/r2d2/Films")  # « Synchroniser »
    for unknown in ("/srv/reseau/films", None, "/proc"):  # réseau, rien, pas un disque : on lit, comme avant
        assert disk_activity.signature(unknown) is None
        assert disk_activity.changed("autre", unknown) and disk_activity.changed("autre", unknown)


def test_video_library_sleeps_but_synchronise_reads(fake_linux, monkeypatch):
    scans = []
    state = {"folders": [{"path": "R2-D2/Films", "kind": "movies"}], "scanned": 0, "items": {}}
    monkeypatch.setattr(video_library, "is_enabled", lambda: True)
    monkeypatch.setattr(video_library, "_read", lambda: state)
    monkeypatch.setattr(video_library, "_real_folder", lambda path: "/srv/r2d2/Films")
    monkeypatch.setattr(video_library, "scan", lambda: scans.append(video_library._moved(state)))
    monkeypatch.setattr(video_library, "enrich", lambda *a: None)
    video_library.watch()
    video_library.watch()
    assert len(scans) == 1  # la seconde heure : le disque n'a pas bougé, il n'est pas relu


def test_antivirus_new_files_walk_only_after_writes(fake_linux, monkeypatch, tmp_path):
    walks, recent_file = [], tmp_path / "en-cours.pdf"
    recent_file.write_text("x")
    monkeypatch.setattr(antivirus_disks, "DATA_DISK", "/srv/r2d2")
    monkeypatch.setattr(antivirus_disks.antivirus, "read_state", lambda: {"new_since": 1})
    monkeypatch.setattr(antivirus_disks.antivirus, "update_state", lambda apply: apply({}) or {})
    monkeypatch.setattr(antivirus_disks.antivirus, "deposit_folders", lambda: [])
    seen = []
    monkeypatch.setattr(antivirus_disks.antivirus, "scan_files", lambda paths: seen.append(paths) or ({}, paths))

    def walk(folder, since, now, skip=(), recent=None):
        walks.append(folder)
        recent.append(str(recent_file))  # encore en train d'arriver à ce passage-là
        return []

    monkeypatch.setattr(antivirus_disks, "new_files", walk)
    monkeypatch.setattr(antivirus_disks, "RUNNING", {"new_items": False, "limited": False})
    antivirus_disks.scan_new_files(now=1000)
    antivirus_disks.scan_new_files(now=4600)
    assert walks == ["/srv/r2d2"]  # une seule fois : rien n'a été écrit depuis
    assert seen[-1] == [str(recent_file)]  # celui qui arrivait est vu quand même, sans parcourir le disque


def test_papers_inbox_waits_for_a_write(fake_linux, monkeypatch, tmp_path):
    listed = []
    monkeypatch.setattr(papers.os, "listdir", lambda folder: listed.append(folder) or [])
    monkeypatch.setattr(papers.os.path, "isdir", lambda folder: True)
    monkeypatch.setattr(papers, "is_enabled", lambda: True)
    monkeypatch.setattr(papers, "_read", lambda: {"documents": []})
    monkeypatch.setattr(papers, "_root_real", lambda state: "/srv/r2d2/Papiers")
    monkeypatch.setattr(papers.papers_deadlines, "remind", lambda: None)
    monkeypatch.setattr(papers, "_worker", type("W", (), {"is_alive": lambda self: True})())
    papers.watch()
    papers.watch()
    assert listed == [os.path.join("/srv/r2d2/Papiers", papers.INBOX)]


def test_plug_events_instead_of_polling():
    message = b"add@/devices/usb1/sdb\0ACTION=add\0DEVPATH=/devices/usb1/sdb\0SUBSYSTEM=block\0DEVNAME=sdb\0"
    fields = block_events.parse(message)
    assert fields["DEVNAME"] == "sdb" and block_events.concerns(fields)
    assert not block_events.concerns(block_events.parse(b"add@/x\0ACTION=add\0SUBSYSTEM=usb\0"))
    block_events.STATE.update(listening=True, event=None, again=None, last=1000.0)
    assert not block_events.due(1015)  # rien d'annoncé : rien à faire
    block_events.noticed(1020)
    assert not block_events.due(1021) and block_events.due(1024)  # le temps qu'udev décrive le disque
    assert not block_events.due(1030) and block_events.due(1041)  # second passage, puis plus rien
    assert not block_events.due(1050) and block_events.due(1041 + block_events.SAFETY)  # filet de sécurité
    block_events.STATE["listening"] = False
    assert block_events.due(1) and block_events.due(2)  # sans écoute : chaque tour, comme avant
