"""Photos › À imprimer : des sélections sans copie, qui suivent les photos rangées ailleurs, signalent celles
parties à la corbeille, et partent sur une clé en JPEG avec le nombre de tirages dans le nom.

Les capacités voisines (charte, « pas de conflit ») : Trier et Fichiers déplacent les photos (retrouvées par
leur empreinte), la corbeille et le Ménage les retirent (signalées, jamais copiées), le dossier Photos peut
déménager (chemins relatifs), la copie de sécurité sur la clé n'est jamais vidée (seul le dossier de la
sélection est refait), et parcourir les dossiers lit l'index sans toucher au disque."""

import os
import shutil
import time

import pytest
from PIL import Image

from services import disk_browser, photos, photos_key, photos_print


def _jpeg(path, color=(200, 30, 30), when="2024:07:14 18:30:05"):
    exif = Image.Exif()
    exif[0x8769] = {0x9003: when}
    Image.new("RGB", (32, 24), color).save(path, "JPEG", exif=exif)


def _index(library):
    """L'index de Photos, comme après un passage aux heures de travail (fichiers posés depuis plus de 2 minutes)."""
    past = time.time() - 600
    for folder, _, names in os.walk(library):
        for name in names:
            os.utime(os.path.join(folder, name), (past, past))
    index = {}
    photos._scan(str(library), index, time.time() + 60)
    photos._save_index(index)


@pytest.fixture
def library(tmp_path, monkeypatch):
    root = tmp_path / "dossiers"
    (root / "Photos" / "À ranger").mkdir(parents=True)
    monkeypatch.setattr(disk_browser, "roots", lambda: {"Mes dossiers": str(root)})
    monkeypatch.setattr(photos, "STATE_FILE", str(tmp_path / "photos.json"))
    monkeypatch.setattr(photos, "INDEX_FILE", str(tmp_path / "photos-index.json"))
    monkeypatch.setattr(photos, "_cache", {"mtime": None, "index": {}})
    monkeypatch.setattr(photos_print, "STATE_FILE", str(tmp_path / "a-imprimer.json"))
    monkeypatch.setattr(photos_key, "STATE_FILE", str(tmp_path / "copies.json"))
    monkeypatch.setattr(photos_key, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(photos_key, "_job", {})
    photos.set_enabled(True)
    library = root / "Photos"
    (library / "2024 Été").mkdir()
    _jpeg(library / "2024 Été" / "plage.jpg")
    _jpeg(library / "2024 Été" / "dune.jpg", color=(0, 90, 200), when="2024:07:15 10:00:00")
    Image.new("RGB", (40, 30), (10, 150, 10)).save(library / "2024 Été" / "carte.png")
    (library / "2024 Été" / "film.mov").write_bytes(b"\x00\x00\x00\x10ftypqt  \x00\x00\x00\x00")
    (library / "2024 Été" / "Soirée").mkdir()
    _jpeg(library / "2024 Été" / "Soirée" / "feu.jpg", color=(250, 120, 0))
    _index(library)
    return library


def _wait():
    for _ in range(200):
        if photos_key.job()["state"] in ("done", "failed"):
            break
        time.sleep(0.05)
    return photos_key.job()


def test_a_selection_keeps_references_not_copies(library):
    created = photos_print.create("  Album   mamie ")
    assert created["name"] == "Album mamie"
    result = photos_print.add(created["id"], ["2024 Été/plage.jpg", "2024 Été/film.mov", "../../etc/passwd"])
    assert result == {"added": 1, "refused": ["2024 Été/film.mov", "etc/passwd"]}
    assert photos_print.add(created["id"], ["2024 Été/plage.jpg"])["added"] == 0  # déjà là
    photos_print.set_copies(created["id"], "2024 Été/plage.jpg", 3)
    summary = photos_print.lists()[0]
    assert summary["count"] == 1 and summary["prints"] == 3 and summary["cover"] == "2024 Été/plage.jpg"
    with pytest.raises(ValueError, match="1 à 99"):
        photos_print.set_copies(created["id"], "2024 Été/plage.jpg", 0)
    with pytest.raises(ValueError, match="nom"):
        photos_print.create("   ")
    # aucune copie : le dossier Photos n'a pas un fichier de plus
    assert sorted(os.listdir(library / "2024 Été")) == ["Soirée", "carte.png", "dune.jpg", "film.mov", "plage.jpg"]
    photos_print.delete(created["id"])
    assert photos_print.lists() == [] and (library / "2024 Été" / "plage.jpg").exists()


def test_moved_photos_are_found_again_and_trashed_ones_flagged(library):
    selection = photos_print.create("Tirages")["id"]
    photos_print.add(selection, ["2024 Été/plage.jpg", "2024 Été/dune.jpg"])
    # rangée ailleurs (Trier, Fichiers) : retrouvée par son empreinte
    (library / "Plages").mkdir()
    shutil.move(library / "2024 Été" / "plage.jpg", library / "Plages" / "plage.jpg")
    # partie à la corbeille (Ménage, Fichiers) : signalée
    (library / "2024 Été" / "dune.jpg").unlink()
    _index(library)
    items = {item["path"]: item for item in photos_print.detail(selection)["items"]}
    assert items["Plages/plage.jpg"]["missing"] is False
    assert items["2024 Été/dune.jpg"]["missing"] is True
    assert photos_print.lists()[0]["missing"] == 1


def test_the_photos_folder_can_move(library, tmp_path, monkeypatch):
    selection = photos_print.create("Tirages")["id"]
    photos_print.add(selection, ["2024 Été/plage.jpg"])
    moved = tmp_path / "ailleurs"
    shutil.move(library.parent, moved)
    monkeypatch.setattr(disk_browser, "roots", lambda: {"Mes dossiers": str(moved)})
    name, files = photos_print.key_files(selection)
    assert files == [(str(moved / "Photos" / "2024 Été" / "plage.jpg"), "plage.jpg", False, None)]


def test_browse_reads_the_index_only(library, monkeypatch):
    def no_disk(*_):
        raise AssertionError("le disque a été relu")

    monkeypatch.setattr(os, "scandir", no_disk)
    monkeypatch.setattr(os, "walk", no_disk)
    top = photos_print.browse("")
    assert top["folders"] == ["2024 Été"] and top["photos"] == []
    summer = photos_print.browse("2024 Été")
    assert summer["folders"] == ["Soirée"]
    assert summer["photos"][0] == "2024 Été/dune.jpg"  # la plus récente d'abord ; la vidéo n'y est pas
    assert set(summer["photos"]) == {"2024 Été/dune.jpg", "2024 Été/plage.jpg", "2024 Été/carte.png"}


def test_names_on_the_key(library):
    selection = photos_print.create("Mamie")["id"]
    (library / "Soirée bis").mkdir()
    _jpeg(library / "Soirée bis" / "feu.jpg", color=(1, 2, 3))
    _index(library)
    photos_print.add(
        selection, ["2024 Été/plage.jpg", "2024 Été/carte.png", "2024 Été/Soirée/feu.jpg", "Soirée bis/feu.jpg"]
    )
    photos_print.set_copies(selection, "2024 Été/plage.jpg", 2)
    _, files = photos_print.key_files(selection)
    names = [(name, convert) for _, name, convert, _ in files]
    assert names == [("2 ex - plage.jpg", False), ("carte.jpg", True), ("feu.jpg", False), ("feu (2).jpg", False)]


def test_a_selection_goes_on_the_key_and_replaces_its_old_copy(library, tmp_path):
    selection = photos_print.create("Mamie : Noël")["id"]
    photos_print.add(selection, ["2024 Été/plage.jpg", "2024 Été/carte.png"])
    photos_print.set_copies(selection, "2024 Été/plage.jpg", 2)
    # une copie de sécurité déjà sur la clé : jamais touchée
    safety = tmp_path / "cle-demo" / photos_key.TARGET / "Photos"
    safety.mkdir(parents=True)
    (safety / "ancienne.jpg").write_bytes(b"x")
    name, files = photos_print.key_files(selection)
    photos_key.start_print("Clé de démo", name, files)
    assert _wait()["state"] == "done", photos_key.job()
    folder = tmp_path / "cle-demo" / photos_key.PRINT_TARGET / "Mamie _ Noël"
    assert sorted(os.listdir(folder)) == ["2 ex - plage.jpg", "carte.jpg"]
    assert (folder / "2 ex - plage.jpg").read_bytes() == (library / "2024 Été" / "plage.jpg").read_bytes()
    with Image.open(folder / "carte.jpg") as converted:
        assert converted.format == "JPEG" and converted.size == (40, 30)
    # la sélection change : le dossier de la clé est refait, la photo retirée ne part pas au tirage
    photos_print.remove(selection, "2024 Été/carte.png")
    name, files = photos_print.key_files(selection)
    photos_key.start_print("Clé de démo", name, files)
    assert _wait()["state"] == "done"
    assert os.listdir(folder) == ["2 ex - plage.jpg"]
    assert (safety / "ancienne.jpg").exists()
    photos_print.remove(selection, "2024 Été/plage.jpg")
    with pytest.raises(ValueError, match="Aucune photo"):
        photos_print.key_files(selection)


def test_formats_crop_at_copy_time_and_status_follows(library, tmp_path):
    """Un format par photo : rien n'est touché à l'original, la copie sur la clé est recadrée au bon rapport,
    dans le sens de la photo, autour du point choisi ; la sélection passe « sur la clé », puis « imprimée »."""
    big = library / "2024 Été" / "large.jpg"
    image = Image.new("RGB", (300, 100), (10, 10, 10))  # la moitié droite en blanc
    image.paste((250, 250, 250), (150, 0, 300, 100))
    image.save(big, "JPEG")
    _index(library)
    selection = photos_print.create("Cadres")["id"]
    photos_print.add(selection, ["2024 Été/large.jpg", "2024 Été/dune.jpg"])
    photos_print.update_item(selection, "2024 Été/large.jpg", {"format": "carre", "focus": [1.0, 0.5]})
    with pytest.raises(ValueError, match="Format"):
        photos_print.update_item(selection, "2024 Été/dune.jpg", {"format": "A0"})
    name, files = photos_print.key_files(selection)
    assert [(target, frame) for _, target, _, frame in files] == [
        ("carre - large.jpg", (1.0, 1.0, 0.5)),
        ("dune.jpg", None),
    ]
    photos_print.set_format_all(selection, "10x15")
    assert {item["format"] for item in photos_print.detail(selection)["items"]} == {"10x15"}
    photos_print.update_item(selection, "2024 Été/large.jpg", {"format": "carre", "focus": [1.0, 0.5]})
    photos_print.update_item(selection, "2024 Été/dune.jpg", {"format": None})
    name, files = photos_print.key_files(selection)
    done = []
    photos_key.start_print("Clé de démo", name, files, on_done=lambda: done.append(True))
    assert _wait()["state"] == "done" and done == [True]
    folder = tmp_path / "cle-demo" / photos_key.PRINT_TARGET / "Cadres"
    with Image.open(folder / "carre - large.jpg") as cropped:
        assert cropped.size == (100, 100) and cropped.getpixel((50, 50))[0] > 200  # le côté droit, gardé
    assert big.stat().st_size and Image.open(big).size == (300, 100)  # l'original n'a pas bougé
    photos_print.set_status(selection, "printed")
    summary = photos_print.lists()[0]
    assert summary["status"] == "printed" and summary["status_at"]
    with pytest.raises(ValueError):
        photos_print.set_status(selection, "perdue")


def test_the_frame_follows_the_photo_and_stays_inside():
    import print_frame

    assert print_frame.frame(3000, 2000, 1.5, 0.5, 0.5) == (0, 0, 3000, 2000)  # déjà au format
    assert print_frame.frame(2000, 3000, 1.5, 0.5, 0.5) == (0, 0, 2000, 3000)  # en hauteur : le cadre aussi
    assert print_frame.frame(4000, 3000, 1.5, 0.5, 0.0) == (0, 0, 4000, 2667)  # tout en haut
    assert print_frame.frame(4000, 3000, 1.0, 2.0, 0.5) == (1000, 0, 4000, 3000)  # jamais hors de l'image
    assert print_frame.frame(4000, 3000, 0, 0.5, 0.5) == (0, 0, 4000, 3000)  # sans format : rien de coupé


def test_already_printed_photos_say_so_when_choosing(library):
    """Pour ne pas faire tirer deux fois la même photo sans le savoir : « imprimée le … » dans le choix, même
    rangée ailleurs depuis, et seulement pour les sélections marquées imprimées."""
    selection = photos_print.create("Noël")["id"]
    photos_print.add(selection, ["2024 Été/plage.jpg"])
    assert photos_print.browse("2024 Été")["printed"] == {}  # en préparation : rien
    photos_print.set_status(selection, "printed")
    assert set(photos_print.browse("2024 Été")["printed"]) == {"2024 Été/plage.jpg"}
    (library / "Plages").mkdir()
    shutil.move(library / "2024 Été" / "plage.jpg", library / "Plages" / "plage.jpg")
    _index(library)
    assert set(photos_print.browse("Plages")["printed"]) == {"Plages/plage.jpg"}
