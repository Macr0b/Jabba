"""Photos › Immich en vitrine : changer une photo d'album, renommer l'album d'un dossier, un album « À imprimer »
(services/photos_showcase_actions.py), contre un faux Immich. Les capacités voisines (charte) : un album partagé
avec des proches ne se renomme pas depuis Immich, un album « À imprimer » ne devient jamais un dossier (même fait
de photos de « À ranger »), et ce qui a été réglé dans Jabba (tirages, photos ajoutées) n'est pas défait."""

import pytest
from test_photos import library  # noqa: F401 (fixture)
from test_photos_showcase import _photo, _reindex, _settle, immich  # noqa: F401 (fixture)

from services import nextcloud_accounts, photos_print, photos_showcase, photos_showcase_actions


@pytest.fixture
def shown(immich, library, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(photos_print, "STATE_FILE", str(tmp_path / "a-imprimer.json"))
    monkeypatch.setattr(nextcloud_accounts, "read", lambda: {"shares": []})
    _photo(library, "Été/a.jpg", (10, 20, 30))
    _photo(library, "Été/b.jpg", (40, 50, 60))
    _photo(library, "Hiver/c.jpg", (70, 80, 90))
    _photo(library, "À ranger/d.jpg", (100, 110, 120))
    _reindex(library)
    photos_showcase.after_install("test")
    _settle()
    return immich


def _edit(fake, name, add=(), remove=()):
    album = fake.album_named(name)
    ids = [fake.asset_at(ending)["id"] for ending in add]
    gone = {fake.asset_at(ending)["id"] for ending in remove}
    album["assets"] = [asset_id for asset_id in album["assets"] if asset_id not in gone] + ids
    album["updatedAt"] = fake._now()


@pytest.mark.parametrize("remove_first", [True, False])
def test_a_photo_changes_album_and_its_file_follows(shown, library, remove_first):  # noqa: F811
    if remove_first:
        _edit(shown, "Été", remove=["Été/a.jpg"])
        _settle(2)
        assert len(shown.album_named("Été")["assets"]) == 1  # pas remise tout de suite : on attend où elle va
        _edit(shown, "Hiver", add=["Été/a.jpg"])
    else:
        _edit(shown, "Hiver", add=["Été/a.jpg"])
        _settle(2)
        assert (library / "Été" / "a.jpg").exists()  # juste dans deux albums
        _edit(shown, "Été", remove=["Été/a.jpg"])
    _settle(6)
    assert (library / "Hiver" / "a.jpg").exists() and not (library / "Été" / "a.jpg").exists()
    assert len(shown.album_named("Hiver")["assets"]) == 2 and len(shown.album_named("Été")["assets"]) == 1


def test_a_photo_only_removed_comes_back_to_its_album(shown, library, monkeypatch):  # noqa: F811
    _edit(shown, "Été", remove=["Été/b.jpg"])
    _settle(2)
    assert len(shown.album_named("Été")["assets"]) == 1
    monkeypatch.setattr(photos_showcase_actions, "PULL_GRACE", 0)  # 10 minutes plus tard
    _edit(shown, "Hiver")  # un passage où quelque chose a changé
    _settle(3)
    assert len(shown.album_named("Été")["assets"]) == 2 and (library / "Été" / "b.jpg").exists()


def test_renaming_an_album_renames_its_folder(shown, library, monkeypatch):  # noqa: F811
    _photo(library, "2024/Bretagne/e.jpg", (1, 2, 3))
    _photo(library, "2024/Nord/f.jpg", (4, 5, 6))
    _reindex(library)
    _settle()
    album = shown.album_named("2024 › Bretagne")
    album.update(albumName="2024 › Bretagne Sud", updatedAt=shown._now())
    _settle()
    assert (library / "2024" / "Bretagne Sud" / "e.jpg").exists() and not (library / "2024" / "Bretagne").exists()
    assert shown.album_named("2024 › Bretagne Sud")["id"] == album["id"] and len(album["assets"]) == 1
    refused = {"2023 › Bretagne Sud": "partie avant", "2024 › Nord": "existe déjà"}
    for name in refused:
        album.update(albumName=name, updatedAt=shown._now())
        _settle(2)
        assert album["albumName"] == "2024 › Bretagne Sud" and (library / "2024" / "Bretagne Sud").exists()
    shared = {"shares": [{"photos": {"pair": "p", "album": "Hiver"}, "group": "famille"}]}
    monkeypatch.setattr(nextcloud_accounts, "read", lambda: shared)
    shown.album_named("Hiver").update(albumName="Hiver 2025", updatedAt=shown._now())
    _settle(2)
    assert shown.album_named("Hiver") and (library / "Hiver").exists()  # partagé : il garde son nom


def test_a_print_album_holds_a_selection(shown, library):  # noqa: F811
    shown.add_album("À imprimer · Mamie", [shown.asset_at("Été/a.jpg")["id"], shown.asset_at("À ranger/d.jpg")["id"]])
    _settle(3)
    assert (library / "À ranger" / "d.jpg").exists()  # pas rangée dans un dossier « À imprimer »
    selection = next(entry for entry in photos_print.lists() if entry["name"] == "Mamie")
    detail = photos_print.detail(selection["id"])
    assert {item["path"] for item in detail["items"]} == {"Été/a.jpg", "À ranger/d.jpg"}
    photos_print.set_copies(selection["id"], "Été/a.jpg", 4)
    photos_print.add(selection["id"], ["Hiver/c.jpg"])  # ajoutée dans Jabba
    _edit(shown, "À imprimer · Mamie", remove=["À ranger/d.jpg"])
    _settle(2)
    items = {item["path"]: item["copies"] for item in photos_print.detail(selection["id"])["items"]}
    assert items == {"Été/a.jpg": 4, "Hiver/c.jpg": 1}
    # la sélection supprimée dans Jabba revient tant que l'album existe ; l'album supprimé, elle reste
    photos_print.delete(selection["id"])
    _edit(shown, "À imprimer · Mamie")
    _settle(2)
    assert [entry["name"] for entry in photos_print.lists()] == ["Mamie"]
    shown.albums.pop(shown.album_named("À imprimer · Mamie")["id"])
    _settle(2)
    assert [entry["name"] for entry in photos_print.lists()] == ["Mamie"]
