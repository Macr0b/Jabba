"""« Mes dossiers » visible dans Nextcloud : la ligne du compose, les droits partagés, et rien en démo."""

import os
import stat

import yaml

from host import catalog
from services import disk_browser, nextcloud_my_folders

OLD_COMPOSE = """services:
  nextcloud:
    image: nextcloud:stable
    volumes:
      - ./html:/var/www/html
      - /srv/data/nextcloud:/var/www/html/data
      - /srv/data/media:/mnt/media
      - /srv/data/downloads:/mnt/downloads
    restart: unless-stopped
"""


def test_the_volume_is_added_once_after_the_downloads():
    changed = nextcloud_my_folders.with_volume(OLD_COMPOSE)
    volumes = yaml.safe_load(changed)["services"]["nextcloud"]["volumes"]
    assert volumes[-1] == "/srv/data/dossiers:/mnt/dossiers" and len(volumes) == 5
    assert nextcloud_my_folders.with_volume(changed) is None  # déjà là
    assert nextcloud_my_folders.with_volume("services: {}\n") is None  # compose à toi : on n'y touche pas


def test_new_installs_already_have_it():
    assert nextcloud_my_folders.with_volume(catalog.NEXTCLOUD_COMPOSE) is None
    assert "/srv/data/dossiers" in catalog.DATA_FOLDERS.split("chgrp -R 33", 1)[1]


def test_open_to_nextcloud_lets_its_group_write(tmp_path):
    root = tmp_path / "dossiers"
    (root / "Papiers" / "2025").mkdir(parents=True)
    (root / "Papiers" / "2025" / "facture.pdf").write_bytes(b"%PDF")
    os.chmod(root / "Papiers" / "2025" / "facture.pdf", 0o600)
    (root / "lien").symlink_to("/etc/hostname")
    if os.geteuid() != 0:
        return  # changer de groupe demande les droits du serveur
    assert nextcloud_my_folders.open_to_nextcloud(str(root)) is True
    for path in (root, root / "Papiers" / "2025"):
        info = os.stat(path)
        assert info.st_gid == 33 and info.st_mode & stat.S_ISGID and info.st_mode & stat.S_IWGRP
    paper = os.stat(root / "Papiers" / "2025" / "facture.pdf")
    assert paper.st_gid == 33 and stat.S_IMODE(paper.st_mode) == 0o660  # rien pour les autres comptes
    assert os.lstat(root / "lien").st_gid != 33 or os.lstat("/etc/hostname").st_gid == 33
    assert nextcloud_my_folders.open_to_nextcloud(str(root)) is False  # déjà fait : on ne repasse pas


def test_what_jabba_creates_there_stays_writable_by_nextcloud(tmp_path):
    shared = tmp_path / "partage"
    shared.mkdir()
    os.chmod(shared, 0o2775)
    made = shared / "nouveau"
    made.mkdir(mode=0o755)
    disk_browser.finish_upload(str(made))
    assert os.stat(made).st_mode & stat.S_IWGRP and os.stat(made).st_mode & stat.S_ISGID
    alone = tmp_path / "seul"
    alone.mkdir(mode=0o755)
    disk_browser.finish_upload(str(alone))
    assert not os.stat(alone).st_mode & stat.S_IWGRP  # ailleurs, rien ne change


def test_nothing_happens_in_the_demo(monkeypatch):
    calls = []
    monkeypatch.setattr(nextcloud_my_folders.commands, "occ", lambda *a, **k: calls.append(a) or (1, "", ""))
    nextcloud_my_folders.watch()
    assert calls == []


def test_watch_adds_the_folder_then_the_storage_for_the_linked_account(monkeypatch):
    m = nextcloud_my_folders
    monkeypatch.setattr(m.config, "DEMO", False)
    monkeypatch.setattr(m.config, "NC_USER", "serveur-test")
    monkeypatch.setattr(m.files_source, "files_source", lambda: "nextcloud")
    monkeypatch.setattr(m, "open_to_nextcloud", lambda root=None: True)
    saved, calls = [], []
    monkeypatch.setattr(m.tool_logs, "config_parts", lambda pid: {"compose": OLD_COMPOSE})
    monkeypatch.setattr(m.tool_logs, "save_config", lambda pid, compose, env, who=None: saved.append((pid, compose)))

    def occ(args, **_):
        calls.append(args)
        if args[0] == "files_external:list":
            return 0, '[{"mount_id": 1, "configuration": {"datadir": "/mnt/media"}}]', ""
        return (0, "Storage created with id 7", "") if args[0] == "files_external:create" else (0, "", "")

    monkeypatch.setattr(m.commands, "occ", occ)
    m.watch()
    assert saved[0][0] == "nextcloud" and "/srv/data/dossiers:/mnt/dossiers" in saved[0][1]
    assert ["files_external:create", "Mes dossiers", "local", "null::null", "-c", "datadir=/mnt/dossiers"] in calls
    assert ["files_external:applicable", "--add-user=serveur-test", "7"] in calls
    assert ["files_external:option", "7", "enable_sharing", "false"] in calls
