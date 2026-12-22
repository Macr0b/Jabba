"""Photos, étape 3 : Trier (services/photos_sort.py)."""

import os
import time

import pytest
from test_photos import _jpeg, _mov, _old, library  # noqa: F401 (fixture)

from services import photos, photos_media, photos_sort


def _arrive(library, name, when, color, folder="À ranger"):  # noqa: F811
    path = library / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    _jpeg(path, when, color)
    _old(path)
    return path


def _ready(library):  # noqa: F811
    photos.arrivals()
    photos.prepare_now()
    while photos.preparing():
        time.sleep(0.05)


def test_the_queue_keeps_order_suggests_the_folder_and_finds_bursts(library):  # noqa: F811
    _arrive(library, "rangee.jpg", "2024:07:14 09:00:00", (1, 2, 3), folder="2024/Bretagne")
    _arrive(library, "IMG_1.jpg", "2024:07:14 18:30:05", (10, 20, 30))
    _arrive(library, "IMG_2.jpg", "2024:07:14 18:30:06", (11, 21, 31))  # rafale : 1 s après
    _arrive(library, "IMG_3.jpg", "2024:07:15 10:00:00", (12, 22, 32))
    _arrive(library, "capture.jpg", "", (13, 23, 33))  # sans date : à la fin
    seconds = int((__import__("datetime").datetime(2024, 7, 13, 8, 0) - photos_media.EPOCH_1904).total_seconds())
    _arrive(library, "IMG_0.jpg", "2024:07:13 08:00:00", (14, 24, 34))
    _mov(library / "À ranger" / "IMG_0.mov", seconds)  # Live Photo : un seul déclic
    _old(library / "À ranger" / "IMG_0.mov")
    _ready(library)
    data = photos_sort.queue()
    names = [item["name"] for item in data["items"]]
    assert names == ["IMG_0.jpg", "IMG_1.jpg", "IMG_2.jpg", "IMG_3.jpg", "capture.jpg"]
    first, one, two, three, undated = data["items"]
    assert first["live"] and first["files"] == 2
    assert one["suggest"] == "2024/Bretagne" and three["suggest"] is None
    assert one["burst"] == two["burst"] == "À ranger/IMG_1.jpg" and three["burst"] is None
    assert undated["taken"] is None
    assert data["folders"] == ["2024", "2024/Bretagne"]


def test_a_gesture_moves_whole_declics_and_undo_puts_everything_back(library):  # noqa: F811
    seconds = int((__import__("datetime").datetime(2024, 7, 13, 8, 0) - photos_media.EPOCH_1904).total_seconds())
    _arrive(library, "IMG_0.jpg", "2024:07:13 08:00:00", (14, 24, 34))
    _mov(library / "À ranger" / "IMG_0.mov", seconds)
    _old(library / "À ranger" / "IMG_0.mov")
    _arrive(library, "IMG_0.jpg", "2020:01:01 00:00:00", (99, 99, 99), folder="Été")  # même nom déjà là
    _arrive(library, "flou.jpg", "2024:07:13 08:00:01", (50, 60, 70))
    _ready(library)
    result = photos_sort.act(["À ranger/IMG_0.jpg"], "Été", ["À ranger/flou.jpg"], "test")
    assert result == {"moved": 2, "trashed": 1, "returned": 0}
    assert (library / "Été" / "IMG_0 (2).jpg").exists() and (library / "Été" / "IMG_0 (2).mov").exists()
    assert not (library / "À ranger" / "flou.jpg").exists()
    index = photos._index()
    assert os.path.join("Été", "IMG_0 (2).mov") in index and os.path.join("À ranger", "flou.jpg") not in index
    assert photos_sort.queue()["items"] == [] and photos_sort.queue()["recent"] == ["Été"]
    back = photos_sort.undo("test")
    assert back["undone"] and back["first"] == "À ranger/IMG_0.jpg"
    for name in ("IMG_0.jpg", "IMG_0.mov", "flou.jpg"):
        assert (library / "À ranger" / name).exists()
    assert not (library / "Été" / "IMG_0 (2).jpg").exists()
    assert [item["name"] for item in photos_sort.queue()["items"]] == ["IMG_0.jpg", "flou.jpg"]
    assert photos_sort.undo("test") == {"undone": False}


def test_a_new_folder_is_created_and_strange_names_are_refused(library):  # noqa: F811
    _arrive(library, "a.jpg", "2024:01:01 10:00:00", (1, 1, 1))
    _ready(library)
    photos_sort.act(["À ranger/a.jpg"], " 2024 / Neige ", [], "test")
    assert (library / "2024" / "Neige" / "a.jpg").exists()
    for bad in ("", "..", "../ailleurs", ".cache", "À ranger/x", "a:b", "x" * 101, "a/\x01"):
        with pytest.raises(ValueError):
            photos_sort.clean_folder(bad)
    # ce qui n'est pas (ou plus) dans « À ranger » n'est jamais touché
    assert photos_sort.act(["2024/Neige/a.jpg", "À ranger/inconnu.jpg"], "Ailleurs", [], "test")["moved"] == 0
    assert photos_sort.act([], None, ["2024/Neige/a.jpg"], "test")["trashed"] == 0
    assert (library / "2024" / "Neige" / "a.jpg").exists()
