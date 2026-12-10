"""Photos, étape 1 : dates lues dans les fichiers, arrivée dans « À ranger » (doublons exacts écartés sans
jamais séparer une Live Photo), relecture des empreintes, et la copie vérifiée sur une clé."""

import datetime
import os
import struct
import time

import pytest
from PIL import Image

from host import actions
from services import disk_browser, photos, photos_key, photos_media


def _jpeg(path, when="2024:07:14 18:30:05", color=(200, 30, 30)):
    exif = Image.Exif()
    exif[0x8769] = {0x9003: when}
    Image.new("RGB", (32, 24), color).save(path, "JPEG", exif=exif)


def _mov(path, seconds):
    mvhd = b"\x00\x00\x00\x00" + struct.pack(">II", seconds, seconds) + b"\x00" * 88
    moov = struct.pack(">I4s", 8 + 8 + len(mvhd), b"moov") + struct.pack(">I4s", 8 + len(mvhd), b"mvhd") + mvhd
    path.write_bytes(struct.pack(">I4s", 16, b"ftyp") + b"qt  \x00\x00\x00\x00" + moov)


def _old(path):
    past = time.time() - 600
    os.utime(path, (past, past))


def test_dates_read_in_photos_and_videos(tmp_path):
    _jpeg(tmp_path / "a.jpg")
    assert photos_media.taken(str(tmp_path / "a.jpg")) == datetime.datetime(2024, 7, 14, 18, 30, 5)
    # HEIC de l'iPhone : l'EXIF est un bloc « Exif\0\0 » + TIFF au milieu du fichier
    exif = Image.Exif()
    exif[0x8769] = {0x9003: "2023:01:02 03:04:05"}
    (tmp_path / "b.heic").write_bytes(
        b"\x00\x00\x00\x18ftypheic" + b"\x00" * 300 + b"Exif\x00\x00" + exif.tobytes()[6:]
    )
    assert photos_media.taken(str(tmp_path / "b.heic")) == datetime.datetime(2023, 1, 2, 3, 4, 5)
    seconds = int((datetime.datetime(2022, 5, 6, 7, 8, 9) - photos_media.EPOCH_1904).total_seconds())
    _mov(tmp_path / "c.mov", seconds)
    assert photos_media.taken(str(tmp_path / "c.mov")) == datetime.datetime(2022, 5, 6, 7, 8, 9)
    Image.new("RGB", (8, 8)).save(tmp_path / "capture.png")  # capture d'écran : pas de date
    assert photos_media.taken(str(tmp_path / "capture.png")) is None
    (tmp_path / "abime.jpg").write_bytes(b"\xff\xd8Exif\x00\x00MM\x00*\xff\xff\xff\xff")
    assert photos_media.taken(str(tmp_path / "abime.jpg")) is None  # abîmé : pas de plantage
    assert photos_media.kind("IMG_1.HEIC") == "photo" and photos_media.kind("x.NEF") == "raw"
    assert photos_media.kind("notes.txt") is None
    assert photos_media.group_key("A/IMG_1.HEIC") == photos_media.group_key("A/img_1.mov")


@pytest.fixture
def library(tmp_path, monkeypatch):
    root = tmp_path / "dossiers"
    (root / "Photos" / "À ranger").mkdir(parents=True)
    monkeypatch.setattr(disk_browser, "roots", lambda: {"Mes dossiers": str(root)})
    monkeypatch.setattr(photos, "STATE_FILE", str(tmp_path / "photos.json"))
    monkeypatch.setattr(photos, "INDEX_FILE", str(tmp_path / "photos-index.json"))
    monkeypatch.setattr(photos, "_cache", {"mtime": None, "index": {}})
    monkeypatch.setattr(disk_browser, "TRASH_NAME", str(tmp_path / "corbeille"))
    photos.set_enabled(True)
    return root / "Photos"


def test_arrivals_keep_new_photos_and_discard_exact_duplicates(library):
    assert photos.root_path() == "Mes dossiers/Photos"
    sorted_folder = library / "2024 Été"
    sorted_folder.mkdir()
    _jpeg(sorted_folder / "plage.jpg")
    _old(sorted_folder / "plage.jpg")
    # l'index du dossier rangé se fait aux heures de travail : ici, directement
    index = photos._index()
    assert photos._scan(str(library), index, time.time() + 60)
    photos._save_index(index)
    inbox = library / "À ranger" / "2024" / "07"
    inbox.mkdir(parents=True)
    _jpeg(inbox / "IMG_0001.JPG")  # le même fichier, arrivé de nouveau : écarté
    _jpeg(inbox / "IMG_0002.JPG", color=(10, 200, 10))  # une vraie nouvelle photo : gardée
    _jpeg(inbox / "IMG_0003.JPG", when="2024:07:15 09:00:00")
    for name in ("IMG_0001.JPG", "IMG_0002.JPG"):
        _old(inbox / name)
    assert photos.arrivals() == 1
    assert not (inbox / "IMG_0001.JPG").exists() and (inbox / "IMG_0002.JPG").exists()
    assert (inbox / "IMG_0003.JPG").exists()  # pas encore « posée » (moins de 2 minutes) : on attend
    seen = photos.overview()
    assert seen["inbox"] == 1 and seen["discarded"][0]["twin"].endswith("plage.jpg")
    assert any(item["year"] == "2024" for item in seen["years"])
    trash = disk_browser.list_trash()
    assert trash and trash[0]["name"] == "IMG_0001.JPG" and trash[0]["origin"].endswith("2024/07")  # 30 jours
    disk_browser.restore(trash[0]["id"], *photos._disks())  # remis exprès : Jabba ne l'écarte plus
    assert photos.arrivals() == 0 and (inbox / "IMG_0001.JPG").exists()


def test_a_live_photo_is_never_split(library):
    inbox = library / "À ranger"
    _jpeg(library / "IMG_7.HEIC")
    _old(library / "IMG_7.HEIC")
    index = photos._index()
    photos._scan(str(library), index, time.time() + 60)
    photos._save_index(index)
    # la photo existe déjà, mais sa petite vidéo est nouvelle : le déclic reste entier
    _jpeg(inbox / "IMG_7.HEIC")
    _mov(inbox / "IMG_7.MOV", 3_800_000_000)
    for name in ("IMG_7.HEIC", "IMG_7.MOV"):
        _old(inbox / name)
    assert photos.arrivals() == 0
    assert (inbox / "IMG_7.HEIC").exists() and (inbox / "IMG_7.MOV").exists()


def test_photos_without_date_are_listed(library):
    inbox = library / "À ranger"
    Image.new("RGB", (8, 8), (1, 2, 3)).save(inbox / "WhatsApp Image.jpeg")
    _old(inbox / "WhatsApp Image.jpeg")
    photos.arrivals()
    seen = photos.overview()
    assert seen["undated"] == ["À ranger/WhatsApp Image.jpeg"] and seen["undated_count"] == 1


def test_a_damaged_photo_is_found(library):
    _jpeg(library / "souvenir.jpg")
    _old(library / "souvenir.jpg")
    index = photos._index()
    photos._scan(str(library), index, time.time() + 60)
    index["souvenir.jpg"]["checked"] = 0  # relue il y a longtemps
    info = os.stat(library / "souvenir.jpg")
    data = bytearray((library / "souvenir.jpg").read_bytes())
    data[-10] ^= 0xFF  # un octet qui change sans que personne n'y touche
    (library / "souvenir.jpg").write_bytes(bytes(data))
    os.utime(library / "souvenir.jpg", ns=(info.st_atime_ns, info.st_mtime_ns))
    damaged, finished = photos._verify(str(library), index, time.time() + 60)
    assert finished and damaged == ["souvenir.jpg"]


def test_photos_root_stays_out_of_the_guest_folder(library, monkeypatch):
    from services import papers_access

    monkeypatch.setattr(papers_access, "in_guest_folder", lambda real: True)
    monkeypatch.setattr(photos, "_read", lambda: {"root": "", "discarded": [], "damaged": []})
    with pytest.raises(ValueError, match="invités"):
        photos.set_root("Mes dossiers/Ailleurs")


def test_copy_to_a_key_is_verified_and_never_deletes(library, tmp_path, monkeypatch):
    monkeypatch.setattr(photos_key, "STATE_FILE", str(tmp_path / "copies.json"))
    monkeypatch.setattr(photos_key, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(photos_key, "_job", {})
    _jpeg(library / "a.jpg")
    (library / "Été : plage?").mkdir()
    _jpeg(library / "Été : plage?" / "b.jpg", color=(0, 0, 255))
    keys = photos_key.keys()
    assert keys[0]["name"] == "Clé de démo" and keys[0]["last"] is None
    photos_key.start("Clé de démo", ["/Mes dossiers/Photos"])
    for _ in range(100):
        if photos_key.job()["state"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert photos_key.job()["state"] == "done", photos_key.job()
    copy = tmp_path / "cle-demo" / photos_key.TARGET / "Photos"
    assert (copy / "a.jpg").read_bytes() == (library / "a.jpg").read_bytes()
    assert (copy / "Été _ plage_" / "b.jpg").exists()  # « : » et « ? » refusés par les clés
    assert photos_key.keys()[0]["last"]["files"] == 3 - 1  # a.jpg et b.jpg (« À ranger » est vide)
    # la fois suivante : seulement ce qui manque ; rien n'est effacé de la clé
    (library / "a.jpg").unlink()
    _jpeg(library / "c.jpg", color=(9, 9, 9))
    photos_key.start("Clé de démo", ["/Mes dossiers/Photos"])
    for _ in range(100):
        if photos_key.job()["state"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert photos_key.job()["files"] == 1 and (copy / "a.jpg").exists()
    with pytest.raises(ValueError, match="introuvable"):
        photos_key.start("Clé de démo", ["/Mes dossiers/Nulle part"])
    monkeypatch.setattr(disk_browser, "roots", lambda: {"Clé": str(tmp_path / "cle-demo")})
    with pytest.raises(ValueError, match="déjà sur la clé"):
        photos_key.start("Clé de démo", ["/Clé"])
    with pytest.raises(ValueError, match="plus branchée"):
        photos_key.start("Autre clé", ["/Mes dossiers/Photos"])


def test_key_write_only_on_added_disks():
    command, _ = actions.build("key_write", {"path": "/srv/disques/CLE", "writable": True})
    assert command[-2:] == ["/srv/disques/CLE", "rw"]
    assert actions.build("key_write", {"path": "/srv/disques/CLE"})[0][-1] == "ro"
    for path in ("/srv/data", "/", "/srv/disques/../etc", "/srv/disques/a b;rm"):
        with pytest.raises(actions.ActionError):
            actions.build("key_write", {"path": path, "writable": True})
