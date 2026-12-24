"""Énergie et matériel : économies du système, consommation du processeur, arrêt des disques USB au choix."""

import os
import subprocess

import httpx
import pytest

from host import actions
from services import disk_activity, disk_sleep, power_saving


def test_power_saving_script_is_careful():
    command, _ = actions.build("power_saving", {})
    text = command[2]
    assert "sans-economies" in text  # une porte de sortie sur le serveur
    assert "vfs_cache_pressure" in text and "dirty_writeback_centisecs" in text
    assert "autosuspend" not in text and "pcie_aspm" not in text  # jamais l'USB ni le bus PCIe
    assert 'echo 0 > "$radio/soft"' in text  # sans câble, le Wi-Fi revient


def test_power_saving_reads_what_is_in_place(monkeypatch):
    monkeypatch.setattr(power_saving.config, "DEMO", False)
    monkeypatch.setattr(
        power_saving.commands, "run_action", lambda name, **k: (0, "cache sata processeur bluetooth bluetooth\n", "")
    )
    assert power_saving.apply() == ["cache", "sata", "processeur", "bluetooth"]
    monkeypatch.setattr(power_saving.commands, "run_action", lambda name, **k: (0, "4213\n", ""))
    power_saving.STATE["measured"] = 0
    assert power_saving.summary() == {
        "cpu_watts": 4.2,
        "savings": [power_saving.LABELS[w] for w in ("cache", "sata", "processeur", "bluetooth")],
    }
    monkeypatch.setattr(power_saving.commands, "run_action", lambda name, **k: (0, "", ""))
    power_saving.STATE["measured"] = 0
    assert power_saving.cpu_watts() is None  # processeur sans compteur d'énergie


def test_power_draw_script_measures_milliwatts(tmp_path):
    command, _ = actions.build("power_draw", {})
    assert "/sys/class/powercap/intel-rapl" in command[2] and "max_energy_range_uj" in command[2]
    output = subprocess.run(command, capture_output=True, text=True, timeout=10)  # ici : rien, ou un nombre
    assert output.returncode == 0 and (output.stdout.strip() == "" or output.stdout.strip().isdigit())


@pytest.fixture
def usb_disk(tmp_path, monkeypatch):
    """R2-D2 sur /srv/r2d2 : partition 8:17 du disque sdb ; ses compteurs dans un faux /sys/block."""
    devices = tmp_path / "devices" / "sdb" / "sdb1"
    devices.mkdir(parents=True)
    (devices / "partition").write_text("1")
    links = tmp_path / "dev-block"
    links.mkdir()
    (links / "8:17").symlink_to(devices)
    (tmp_path / "mountinfo").write_text("120 26 8:17 / /srv/r2d2 ro - exfat /dev/sdb1 ro\n")
    disks = tmp_path / "block" / "sdb"
    disks.mkdir(parents=True)
    counters = {"read": 100, "written": 5}

    def write():
        (disks / "stat").write_text(f"1 0 {counters['read']} 0 1 0 {counters['written']} 0 0 0 0\n")

    write()
    monkeypatch.setattr(disk_activity, "MOUNTINFO", str(tmp_path / "mountinfo"))
    monkeypatch.setattr(disk_activity, "SYS_BLOCK", str(links))
    monkeypatch.setattr(disk_sleep, "SYS_DISKS", str(tmp_path / "block"))
    monkeypatch.setattr(disk_sleep, "FILE", str(tmp_path / "arret.json"))
    monkeypatch.setattr(disk_sleep, "_SEEN", {})
    monkeypatch.setattr(disk_sleep.files_source, "disk_path", lambda name: "/srv/r2d2")
    monkeypatch.setattr(disk_sleep.config, "DEMO", False)
    monkeypatch.setattr(disk_sleep, "WAKES_FILE", str(tmp_path / "reveils.json"))
    monkeypatch.setattr(disk_sleep.files_source, "known_disks", lambda: {"R2-D2": "/srv/r2d2"})
    monkeypatch.setattr(disk_sleep, "_STATE", {"sdparm": True, "present": None})
    monkeypatch.setattr(disk_sleep.notifications, "send", lambda *a, **k: answer["alerts"].append(a[1]))
    sent = []
    answer = {"text": "hdparm standby", "users": "HandleLibrary jellyfin\n", "alerts": []}

    answer["power"] = "standby"

    answer["watch"] = []  # l'écoute pendant la veille : les ordres reçus
    answer["watch_output"] = ""

    def run_action(name, **k):
        if name == "disk_users":
            return 0, answer["users"], ""
        if name == "disk_watch":
            answer["watch"].append(k["mode"])
            return 0, answer["watch_output"] if k["mode"] == "read" else "", ""
        if name == "disk_power":
            return 0, answer["power"] + "\n", ""
        if name == "raid_state":  # pas de miroir (lu quand la mémoire des miroirs a expiré)
            return 0, "", ""
        sent.append(k["device"])
        return 0, answer["text"], ""

    monkeypatch.setattr(disk_sleep.commands, "run_action", run_action)
    listens = []
    monkeypatch.setattr(disk_sleep.disk_trace, "start", lambda *args: listens.append(args[2]) or True)
    answer["listens"] = listens
    return counters, write, sent, answer


def test_usb_disk_sleeps_by_default_and_who_woke_it(usb_disk):
    counters, write, sent, answer = usb_disk
    assert disk_sleep.device_of("/srv/r2d2/Films") == "/dev/sdb"
    assert disk_sleep.settings() == {"R2-D2": True} and disk_sleep.status("R2-D2")["trial"]  # de base : à l'essai
    disk_sleep.watch(now=0)
    disk_sleep.watch(now=disk_sleep.MINUTES * 60 - 1)
    assert sent == []  # pas encore 20 minutes au repos
    disk_sleep.watch(now=disk_sleep.MINUTES * 60)
    disk_sleep.watch(now=disk_sleep.MINUTES * 60 + 60)
    assert sent == ["/dev/sdb"]  # une fois, pas à chaque minute
    assert disk_sleep.status("R2-D2")["asleep"] and not disk_sleep.status("R2-D2")["trial"]  # l'essai a réussi
    counters["read"] += 8  # Jellyfin le relit : réveil noté, avec qui
    write()
    disk_sleep.watch(now=3000)
    wakes = disk_sleep.status("R2-D2")["wakes"]
    assert wakes[0]["by"] == ["Jellyfin"] and wakes[0]["slept"] is True
    assert answer["listens"] == ["wake"]  # juste après le réveil : 60 s d'écoute de qui s'en sert
    assert answer["watch"] == ["start", "read"]  # écoute pendant la veille, relue au réveil (vide : rien de plus)
    disk_sleep.watch(now=3000 + disk_sleep.MINUTES * 60 - 60)
    assert sent == ["/dev/sdb"]
    disk_sleep.stop("R2-D2", "rob")
    disk_sleep.watch(now=99999)
    assert sent == ["/dev/sdb"] and disk_sleep.settings() == {}


def test_a_short_read_while_asleep_is_caught_by_the_night_watch(usb_disk):
    """Une lecture d'une seconde pendant la veille : le programme a fini quand Jabba regarde (« inconnu » avant),
    mais l'écoute continue l'a vu : le premier venu, son heure et son dossier."""
    counters, write, sent, answer = usb_disk
    disk_sleep.watch(now=0)
    disk_sleep.watch(now=disk_sleep.MINUTES * 60)
    assert answer["watch"] == ["start"]
    answer["users"] = ""  # plus personne quand Jabba regarde
    answer["watch_output"] = (  # ce que le noyau a noté pendant la veille (lectures de Jellyfin, puis un partage)
        "#NOW 1000.0 1700000000\n"
        "          ffprobe-4242    [001] ..... 940.250000: block_rq_issue: 8,32 R 4096 () 0 + 8 be,0,4 [ffprobe]\n"
        "           hdparm-11      [000] ..... 941.000000: block_rq_issue: 8,32 N 0 () 0 + 0 be,0,4 [hdparm]\n"
        "             smbd-77      [000] ..... 950.000000: block_rq_issue: 8,32 R 4096 () 8 + 8 be,0,4 [smbd]\n"
        "          ffprobe-4242    [001] ..... 951.000000: block_rq_issue: 8,32 R 4096 () 16 + 8 be,0,4 [ffprobe]\n"
        "#PID 4242 jellyfin\n"
    )
    counters["read"] += 8
    write()
    disk_sleep.watch(now=3000)
    wake = disk_sleep.status("R2-D2")["wakes"][0]
    assert wake["by"] == ["Jellyfin", "Partage réseau"]  # le premier arrivé d'abord ; hdparm (Jabba) écarté
    assert wake["first"][0] == {"who": "Jellyfin", "at": 1700000000 - 60, "count": 2}
    assert answer["watch"] == ["start", "read"]


def test_night_watch_parse_and_action_checks():
    from services import disk_trace, disk_wake_watch

    found = disk_wake_watch.parse(
        "garbage\n#NOW 100.0 2000\n kworker/u8:2-9 [000] ..... 90.0: block_rq_issue: 8,32 W 4096 () 0 + 8 [kworker/u8:2]"
    )
    assert found == [{"who": "le système (écriture en attente)", "at": 1990, "count": 1}]
    assert disk_trace.summarize(
        " restic-5 [000] ..... 9.0: block_rq_issue: 8,32 R 4096 () 0 + 8 [restic]\n#PID 5 -", "/srv/r2d2"
    ) == [{"who": "Sauvegarde", "at": None, "count": 1, "folders": []}]  # disque exFAT : pas de dossiers
    # smartd demande seulement « dors-tu ? » (des heures avant) : ce n'est pas lui qui l'a réveillé
    found = disk_wake_watch.parse(
        "#NOW 100.0 2000\n smartd-7 [000] ..... 10.0: block_rq_issue: 8,32 N 0 () 0 + 0 [smartd]\n"
        " restic-5 [000] ..... 90.0: block_rq_issue: 8,32 R 4096 () 0 + 8 [restic]\n#PID 5 -"
    )
    assert [entry["who"] for entry in found] == ["Sauvegarde", "le contrôle de santé (smartd)"]
    command, timeout = actions.build("disk_watch", {"mode": "start", "device": "/dev/sdb", "path": "/srv/r2d2"})
    assert command[-4:] == ["veille", "start", "/srv/r2d2", "sdb"] and "block_rq_issue" in command[2] and timeout == 30
    for bad in (
        {"mode": "rm", "device": "/dev/sdb", "path": "/srv/r2d2"},
        {"mode": "start", "device": "/dev/sdb;reboot", "path": "/srv/r2d2"},
        {"mode": "start", "device": "/dev/sdb", "path": "/etc"},
    ):
        with pytest.raises(actions.ActionError):
            actions.build("disk_watch", bad)


def test_a_disk_that_restarts_by_itself_is_seen_and_left_on_after_three_times(usb_disk):
    """L'ordre d'arrêt accepté, mais le boîtier relance le disque sans que rien ne le lise : Jabba le voit (il
    vérifie toutes les 10 minutes, sans le réveiller), le note, et à la 3e fois le laisse allumé et prévient."""
    counters, write, sent, answer = usb_disk
    disk_sleep.watch(now=0)
    for round_start in (0, 3000, 6000):
        disk_sleep.watch(now=round_start + 20 * 60)  # 20 min sans servir : arrêté
        assert disk_sleep.status("R2-D2")["asleep"]
        answer["power"] = "active"  # … et son boîtier le relance
        disk_sleep.watch(now=round_start + 31 * 60)
        answer["power"] = "standby"
        if round_start < 6000:
            assert not disk_sleep.status("R2-D2")["asleep"]
    wakes = disk_sleep.status("R2-D2")["wakes"]
    assert len(sent) == 3 and wakes[0]["itself"] and wakes[0]["by"] == []
    assert answer["watch"][:2] == ["start", "stop"]  # relancé par son boîtier : l'écoute de la veille s'arrête
    assert disk_sleep.status("R2-D2")["refused"].startswith("Son boîtier relance le disque tout seul")
    assert answer["alerts"] == ["R2-D2 ne reste pas en veille"]
    disk_sleep.watch(now=9000 + 20 * 60)
    assert len(sent) == 3  # plus d'essai


def test_an_enclosure_that_cannot_tell_is_not_shown_as_asleep(usb_disk):
    counters, write, sent, answer = usb_disk
    answer["text"] = "scsi unverified"
    disk_sleep.watch(now=0)
    disk_sleep.watch(now=20 * 60)
    state = disk_sleep.status("R2-D2")
    assert state["asleep"] and state["unverified"]
    answer["text"] = "none"  # l'ordre accepté mais le disque tourne encore : refusé
    disk_sleep._SEEN.clear()
    disk_sleep.watch(now=0)
    disk_sleep.watch(now=20 * 60)
    assert not disk_sleep.status("R2-D2")["asleep"]


def test_a_disk_kept_awake_is_listened_to_once_an_hour(usb_disk):
    counters, write, sent, answer = usb_disk
    for minute in range(0, 90):  # quelque chose le lit toutes les minutes pendant 1 h 30 : il ne dort jamais
        counters["read"] += 1
        write()
        disk_sleep.watch(now=minute * 60)
    assert sent == [] and answer["listens"] == ["awake", "awake"]  # à 20 min, puis une heure après
    assert disk_sleep.status("R2-D2")["awake_since"] == 0


def test_a_listen_says_which_tool_reads_which_folders(monkeypatch, tmp_path):
    from services import disk_trace

    output = "\n".join(
        [
            "php-fpm(4242): RO /srv/r2d2/Films/Un film/film.mkv",
            "php-fpm(4242): C /srv/r2d2/Films/Un film/film.mkv",
            "php-fpm(4242): R /srv/r2d2/Séries/Une série/S01/e1.mkv",
            "find(77): RO /srv/r2d2/Films",
            "#PID 4242 nextcloud-app-1",
            "#PID 77 -",
        ]
    )
    summary = disk_trace.summarize(output, "/srv/r2d2")
    assert summary[0] == {"who": "Nextcloud", "count": 3, "folders": ["Films › Un film", "Séries › Une série"]}
    assert summary[1] == {"who": "find", "count": 1, "folders": ["(racine)"]}
    monkeypatch.setattr(disk_trace, "FILE", str(tmp_path / "ecoutes.json"))
    calls = []

    def run_action(name, **args):
        calls.append(name)
        if name == "disk_trace" and calls.count("install_fatrace") == 0:
            return 3, "", ""  # pas encore installé : installé, puis l'écoute
        return 0, output if name == "disk_trace" else "", ""

    monkeypatch.setattr(disk_trace.commands, "run_action", run_action)
    disk_trace._listen("R2-D2", "/srv/r2d2", "wake", 1000)
    assert calls == ["disk_trace", "install_fatrace", "disk_trace"]
    assert disk_trace.results("R2-D2")[0]["by"][0]["who"] == "Nextcloud"
    command, timeout = actions.build("disk_trace", {"path": "/srv/r2d2", "seconds": 60})
    assert command[-2:] == ["/srv/r2d2", "60"] and "fatrace -c" in command[2] and timeout == 100
    for wrong in ({"path": "/etc", "seconds": 60}, {"path": "/srv/r2d2", "seconds": 999}, {"path": "/srv/r2d2"}):
        with pytest.raises(actions.ActionError):
            actions.build("disk_trace", wrong)


def test_a_box_that_refuses_stays_on_and_says_so(usb_disk):
    counters, write, sent, answer = usb_disk
    answer["text"] = "none"
    with pytest.raises(ValueError, match="aucun ordre"):
        disk_sleep.try_sleep("R2-D2", "rob")
    disk_sleep.watch(now=0)
    disk_sleep.watch(now=disk_sleep.MINUTES * 60)  # l'essai tout seul : refusé
    assert disk_sleep.settings() == {} and "aucun ordre" in disk_sleep.status("R2-D2")["refused"]
    assert answer["alerts"] == ["R2-D2 ne sait pas se mettre en veille"]
    answer["text"] = "scsi standby"  # l'ordre SCSI marche : on peut le réactiver à la main
    disk_sleep.try_sleep("R2-D2", "rob")
    assert disk_sleep.settings() == {"R2-D2": True}


def test_standby_action_only_for_a_disk():
    command, _ = actions.build("disk_standby", {"device": "/dev/sdb"})
    assert command[-1] == "/dev/sdb" and "hdparm -y" in command[2] and "sg_start --stop" in command[2]
    standby = command[2]
    command, _ = actions.build("disk_users", {"path": "/srv/r2d2"})
    assert command[-1] == "/srv/r2d2" and "/proc" in command[2]
    with pytest.raises(actions.ActionError):
        actions.build("disk_users", {"path": "/etc"})
    assert "smartctl -n standby" in standby and "unverified" in standby  # l'arrêt est vérifié
    command, _ = actions.build("disk_power", {"device": "/dev/sdb"})
    assert command[-1] == "/dev/sdb" and "hdparm -C" in command[2] and "hdparm -y" not in command[2]
    for wrong in ("/dev/sdb; reboot", "/etc/passwd", "sdb"):
        for action in ("disk_standby", "disk_power"):
            with pytest.raises(actions.ActionError):
                actions.build(action, {"device": wrong})


class FakeTool:
    """Jellyfin et Immich, sur le serveur : ce qu'ils reçoivent est noté."""

    def __init__(self, acceleration="none", queues=True):
        self.encoding = {"HardwareAccelerationType": acceleration, "EnableTonemapping": False}
        self.queues = queues
        self.calls = []

    def get(self, url, headers=None, timeout=None):
        return httpx.Response(200, json=dict(self.encoding), request=httpx.Request("GET", url))

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append(("POST", url.split("/", 3)[-1], json))
        if url.endswith("/auth/login"):
            return httpx.Response(201, json={"accessToken": "jeton"}, request=httpx.Request("POST", url))
        return httpx.Response(204, request=httpx.Request("POST", url))

    def put(self, url, json=None, headers=None, timeout=None):
        assert headers == {"Authorization": "Bearer jeton"}
        self.calls.append(("PUT", url.split("/api/")[-1], json))
        status = 404 if "/queues/" in url and not self.queues else 204
        return httpx.Response(status, request=httpx.Request("PUT", url))


@pytest.fixture
def tool(tmp_path, monkeypatch):
    from services import heavy_hours, tool_energy

    fake = FakeTool()
    for name in ("get", "post", "put"):
        monkeypatch.setattr(tool_energy.httpx, name, getattr(fake, name))
    monkeypatch.setattr(tool_energy, "FILE", str(tmp_path / "outils-energie.json"))
    monkeypatch.setattr(heavy_hours, "FILE", str(tmp_path / "heures-travail.json"))
    monkeypatch.setattr(tool_energy, "STATE", {"immich_paused": None, "tried": 0.0})
    monkeypatch.setattr(tool_energy.heavy_hours_jellyfin, "token", lambda: ("jeton-jellyfin", ""))
    monkeypatch.setattr(
        tool_energy.tool_credentials, "read", lambda tool: {"username": "rob@exemple.fr", "password": "x"}
    )
    gpu = {"code": 0}
    monkeypatch.setattr(tool_energy.commands, "run_action", lambda name, **k: (gpu["code"], "", ""))
    return tool_energy, fake, gpu


def test_jellyfin_uses_the_graphics_chip_once(tool):
    tool_energy, fake, gpu = tool
    assert tool_energy.jellyfin_hardware() == "done"
    sent = fake.calls[-1][2]
    assert sent["HardwareAccelerationType"] == "vaapi" and sent["EnableHardwareEncoding"]
    assert sent["EnableTonemapping"] is False  # le reste de ses réglages est gardé tel quel
    fake.calls.clear()
    assert tool_energy.jellyfin_hardware() == "done" and fake.calls == []  # une fois pour toutes


def test_jellyfin_keeps_a_choice_already_made_or_no_chip(tool, tmp_path):
    tool_energy, fake, gpu = tool
    fake.encoding["HardwareAccelerationType"] = "qsv"
    assert tool_energy.jellyfin_hardware() == "kept" and not any(call[0] == "POST" for call in fake.calls)
    os.remove(tool_energy.FILE)
    gpu["code"] = 1
    assert tool_energy.jellyfin_hardware() == "no_gpu"
    gpu["code"] = 0
    assert tool_energy.jellyfin_hardware() == "no_gpu"  # pas redemandé toutes les heures


def test_immich_analyses_wait_for_working_hours(tool):
    tool_energy, fake, _ = tool
    day, night = at(14), at(23)
    assert tool_energy.immich_follow(day) is True  # hors des heures (de base : 2 h → 6 h) : en pause
    puts = [call for call in fake.calls if call[0] == "PUT"]
    assert {call[1] for call in puts} == {f"queues/{name}" for name in tool_energy.IMMICH_QUEUES}
    assert all(call[2] == {"isPaused": True} for call in puts)
    assert "thumbnailGeneration" not in str(puts)  # les miniatures continuent : on voit ses photos
    fake.calls.clear()
    assert tool_energy.immich_follow(day + 60) is None and fake.calls == []  # rien n'a changé
    assert tool_energy.immich_follow(at(3)) is False  # 3 h : on relance
    fake.queues = False  # Immich plus ancien : /jobs/{nom}
    tool_energy.STATE["immich_paused"] = None
    tool_energy.immich_follow(night)
    assert ("PUT", "jobs/smartSearch", {"command": "pause", "force": False}) in fake.calls


def at(hour):
    import time
    from datetime import datetime

    return time.mktime(datetime(2026, 12, 3, hour, 0).timetuple())


def test_frame_answers_kept_a_day_but_not_a_failure(monkeypatch):
    from services import frame_check

    frame_check._cache.clear()
    answers = [None, True]
    monkeypatch.setattr(frame_check, "_probe", lambda port: answers.pop(0))
    assert frame_check.allows_framing(2283) is False  # ne répond pas encore
    frame_check._cache[2283] = (None, frame_check.time.monotonic() - frame_check.RETRY_SECONDS)
    assert frame_check.allows_framing(2283) is True  # redemandé 10 minutes plus tard
    assert frame_check.allows_framing(2283) is True and answers == []  # puis gardé
    frame_check.forget()
    assert frame_check._cache == {}


def test_a_stop_order_that_does_not_hold_is_retried_every_20_minutes_then_given_up(usb_disk):
    counters, write, sent, answer = usb_disk
    disk_sleep._write({"R2-D2": True})
    answer["text"] = "none"  # le boîtier dit oui, le disque tourne encore
    disk_sleep.watch(now=0)
    for minute in range(20, 100):
        disk_sleep.watch(now=minute * 60)
    assert len(sent) == 3  # à 20, 40 et 60 minutes, pas chaque minute
    assert disk_sleep.status("R2-D2")["refused"].startswith("Son boîtier accepte l'ordre d'arrêt")
    assert answer["alerts"] == ["R2-D2 ne reste pas en veille"]


def test_a_replugged_disk_is_rescanned_by_nextcloud(usb_disk, monkeypatch):
    """Rebranché (des fichiers ont pu y être copiés ailleurs) : Nextcloud le relit tout de suite ; pas au premier
    passage après un démarrage de Jabba, où le disque peut dormir."""
    rescans = []
    monkeypatch.setattr(
        disk_sleep.nextcloud_disk_scan, "rescan", lambda folder, now=None, force=False: rescans.append((folder, force))
    )
    disk_sleep.watch(now=0)  # premier passage : rien
    known = disk_sleep.files_source.known_disks
    monkeypatch.setattr(disk_sleep.files_source, "known_disks", lambda: {})
    disk_sleep.watch(now=60)  # débranché
    monkeypatch.setattr(disk_sleep.files_source, "known_disks", known)
    disk_sleep.watch(now=120)  # rebranché
    assert rescans == [("r2d2", True)]
