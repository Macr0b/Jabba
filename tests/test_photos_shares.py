"""Photos › Albums partagés : « Voir » (l'album en lecture seule) ou « Voir et ajouter » (plus un dossier de
dépôt dans « À ranger », que Trier passe en revue). Les capacités voisines (charte) : jamais de partage à moitié
fait, l'arrêt ne touche à aucune photo, « À ranger » ne se partage pas, Photos qui déménage emmène ses partages,
et les dépôts passent par l'arrivée habituelle puis par Trier."""

import os
import time

import pytest
from PIL import Image
from test_shares import FakeNextcloud

from services import disk_browser, nextcloud_accounts, photos, photos_shares, photos_sort


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "dossiers"
    (root / "Photos" / "À ranger").mkdir(parents=True)
    (root / "Photos" / "Famille" / "Noël").mkdir(parents=True)
    monkeypatch.setattr(disk_browser, "roots", lambda: {"Mes dossiers": str(root)})
    monkeypatch.setattr(photos, "STATE_FILE", str(tmp_path / "photos.json"))
    monkeypatch.setattr(photos, "INDEX_FILE", str(tmp_path / "photos-index.json"))
    monkeypatch.setattr(photos, "_cache", {"mtime": None, "index": {}})
    photos.set_enabled(True)
    nc = FakeNextcloud()
    nc.mounts.append(
        {
            "mount_id": 2,
            "mount_point": "/Mes dossiers",
            "configuration": {"datadir": "/mnt/dossiers"},
            "applicable_users": ["jabba"],
            "applicable_groups": [],
            "options": {},
        }
    )
    nc.groups.add("famille")
    return nc, root / "Photos"


def _mount(nc, name):
    return next(mount for mount in nc.mounts if mount["mount_point"] == "/" + name)


def test_view_only_album(setup):
    nc, _ = setup
    state = {}
    album = photos_shares.share_album(nc.occ, nc.ocs, state, "Famille", "famille", "view")
    assert album["mode"] == "view" and album["deposits"] is None and album["missing"] is False
    mount = _mount(nc, "Famille")
    assert mount["configuration"]["datadir"] == "/mnt/dossiers/Photos/Famille"
    assert mount["applicable_groups"] == ["famille"]
    assert mount["options"] == {"readonly": "true", "enable_sharing": "false"}
    with pytest.raises(ValueError, match="déjà partagé"):
        photos_shares.share_album(nc.occ, nc.ocs, state, "Famille", "famille", "view")


def test_contributors_drop_photos_that_you_sort(setup):
    nc, library = setup
    state = {}
    album = photos_shares.share_album(nc.occ, nc.ocs, state, "Famille", "famille", "contribute")
    assert album["deposits"] == "À ranger/Famille - ajouter des photos"
    assert (library / "À ranger" / "Famille - ajouter des photos").is_dir()
    assert _mount(nc, "Famille")["options"]["readonly"] == "true"  # l'album reste à toi
    assert _mount(nc, "Famille - ajouter des photos")["options"]["readonly"] == "false"
    # ce qu'ils déposent arrive dans « À ranger » : Trier le présente, avec d'où ça vient
    dropped = library / "À ranger" / "Famille - ajouter des photos" / "sapin.jpg"
    Image.new("RGB", (16, 12), (0, 120, 0)).save(dropped, "JPEG")
    os.utime(dropped, (1e9, 1e9))
    index = {}
    photos._scan(str(library), index, time.time() + 60)
    photos._save_index(index)
    waiting = photos_sort.queue()
    assert [item["where"] for item in waiting["items"]] == ["Famille - ajouter des photos"]
    assert all("ajouter des photos" not in folder for folder in map(str, waiting["folders"]))  # pas une destination
    # arrêter : l'accès part, les photos restent ; le dépôt non vide reste à trier
    photos_shares.stop_album(nc.occ, nc.ocs, state, album["pair"])
    assert state["shares"] == [] and [m["mount_point"] for m in nc.mounts] == ["/R2-D2", "/Mes dossiers"]
    assert (library / "À ranger" / "Famille - ajouter des photos" / "sapin.jpg").exists()


def test_empty_deposit_folder_leaves_with_the_share(setup):
    nc, library = setup
    state = {}
    album = photos_shares.share_album(nc.occ, nc.ocs, state, "Famille/Noël", "famille", "contribute")
    photos_shares.stop_album(nc.occ, nc.ocs, state, album["pair"])
    assert not (library / "À ranger" / "Noël - ajouter des photos").exists()


def test_never_half_shared(setup):
    nc, library = setup
    state = {}
    original = nc.occ

    def fail_second_create(args, **kwargs):
        if args[0] == "files_external:create" and "ajouter" in args[1]:
            return 1, "", "erreur simulée"
        return original(args, **kwargs)

    nc.occ = fail_second_create
    with pytest.raises(nextcloud_accounts.CloudError, match="dépôt"):
        photos_shares.share_album(nc.occ, nc.ocs, state, "Famille", "famille", "contribute")
    assert state["shares"] == [] and len(nc.mounts) == 2


def test_refusals(setup):
    nc, _ = setup
    for album, message in (("À ranger", "À ranger"), ("../..", "dossier de Photos"), ("Absent", "pas dans Photos")):
        with pytest.raises(ValueError, match=message):
            photos_shares.share_album(nc.occ, nc.ocs, {}, album, "famille", "view")
    with pytest.raises(nextcloud_accounts.CloudError, match="inconnu"):
        photos_shares.share_album(nc.occ, nc.ocs, {}, "Famille", "personne", "view")


def test_shares_follow_the_photos_folder(setup):
    nc, library = setup
    state = {}
    photos_shares.share_album(nc.occ, nc.ocs, state, "Famille", "famille", "contribute")
    os.rename(library, library.parent / "Images")
    photos.rebase_root("Mes dossiers/Images")
    failed = photos_shares.follow_root(nc.occ, nc.ocs, state, "Mes dossiers/Photos", "Mes dossiers/Images")
    assert failed == []
    datadirs = sorted(
        _mount(nc, name)["configuration"]["datadir"] for name in ("Famille", "Famille - ajouter des photos")
    )
    assert datadirs == ["/mnt/dossiers/Images/Famille", "/mnt/dossiers/Images/À ranger/Famille - ajouter des photos"]
    albums = photos_shares.albums(state, photos.root_path())
    assert len(albums) == 1 and albums[0]["mode"] == "contribute" and albums[0]["missing"] is False
