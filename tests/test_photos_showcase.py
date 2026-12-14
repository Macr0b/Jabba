"""Photos, étape 4 : Immich en vitrine (services/immich_api.py, services/photos_showcase.py), contre un faux Immich."""

import os
import time

import pytest
from fake_immich import FakeImmich
from test_photos import _jpeg, _old, library  # noqa: F401 (fixture)

from services import immich_api, photos, photos_showcase, tool_credentials


@pytest.fixture
def immich(library, tmp_path, monkeypatch):  # noqa: F811
    fake = FakeImmich({"/jabba/photos": str(library)})
    monkeypatch.setattr(immich_api, "_transport", fake.transport)
    monkeypatch.setattr(immich_api, "LINK_FILE", str(tmp_path / "immich-jabba.json"))
    monkeypatch.setattr(tool_credentials, "CREDENTIALS_FILE", str(tmp_path / "identifiants.json"))
    monkeypatch.setattr(photos_showcase, "STATE_FILE", str(tmp_path / "photos-vitrine.json"))
    monkeypatch.setattr(photos_showcase, "DATA_ROOT", str(library.parent))
    linked_to = []
    real_run = photos_showcase.commands.run_action

    def run_action(name, /, input_text=None, **args):
        if name != "immich_photos":
            return real_run(name, input_text, **args)
        assert input_text is None and set(args) == {"path"}
        linked_to.append(args)
        return 0, "", ""

    monkeypatch.setattr(photos_showcase.commands, "run_action", run_action)
    fake.linked_to = linked_to
    monkeypatch.setattr(photos_showcase, "SCAN_GRACE", 0)
    return fake


def _photo(library, relative, color):  # noqa: F811
    path = library / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    _jpeg(path, "2024:07:14 10:00:00", color)
    _old(path)


def _reindex(library):  # noqa: F811
    index = photos._index()
    photos._scan(str(library), index, time.time() + 60)
    photos._save_index(index)


def _settle(times=4):
    """Quelques passages : relire (scan), attendre, ranger, synchroniser."""
    for _ in range(times):
        assert photos_showcase.sync_now()["error"] is None
        time.sleep(0.01)  # l'index change de date à chaque écriture


def test_a_fresh_immich_is_linked_without_typing_anything(immich, library):  # noqa: F811
    assert "montre ton dossier Photos" in photos_showcase.after_install("test")
    noted = tool_credentials.read("immich")
    assert noted["username"] == immich_api.ADMIN_EMAIL and len(noted["password"]) >= 20
    link = immich_api.linked()
    assert link["key"] in immich.keys and link["user_id"] == "user-1"
    library_entry = immich.libraries[link["library_id"]]
    assert library_entry["importPaths"] == ["/jabba/photos"] and "**/.*/**" in library_entry["exclusionPatterns"]
    assert immich.linked_to == [{"path": str(library)}]  # Immich ne voit que le dossier Photos
    assert photos_showcase.status()["linked"]


def test_an_immich_in_use_asks_once_for_its_account(immich, library):  # noqa: F811
    immich.initialized = True
    immich.users["moi@exemple.fr"] = {"password": "bon-mot-de-passe", "id": "user-1"}
    assert "e-mail et ton mot de passe" in photos_showcase.after_install("test")
    assert photos_showcase.status() | {} and photos_showcase.status()["need_login"]
    with pytest.raises(ValueError):
        photos_showcase.connect("moi@exemple.fr", "mauvais", "test")
    photos_showcase.connect("moi@exemple.fr", "bon-mot-de-passe", "test")
    state = photos_showcase.status()
    assert state["linked"] and not state["need_login"] and state["email"] == "moi@exemple.fr"


def test_folders_become_albums_and_follow_a_rename(immich, library):  # noqa: F811
    _photo(library, "2024/Bretagne/a.jpg", (10, 20, 30))
    _photo(library, "2024/Bretagne/b.jpg", (40, 50, 60))
    _photo(library, "À ranger/c.jpg", (70, 80, 90))
    _reindex(library)
    photos_showcase.after_install("test")
    _settle()
    album = immich.album_named("2024 › Bretagne")
    assert album and len(album["assets"]) == 2
    assert not any("ranger" in name["albumName"] for name in immich.albums.values())  # pas d'album « À ranger »
    os.rename(library / "2024" / "Bretagne", library / "2024" / "Bretagne Nord")
    _reindex(library)
    _settle()
    renamed = immich.album_named("2024 › Bretagne Nord")
    assert renamed and renamed["id"] == album["id"] and len(renamed["assets"]) == 2
    assert all(not asset["isOffline"] for asset in immich.assets.values())  # les fiches fantômes sont effacées


def test_trash_in_immich_goes_to_jabba_trash_and_comes_back(immich, library):  # noqa: F811
    _photo(library, "Été/a.jpg", (10, 20, 30))
    _reindex(library)
    photos_showcase.after_install("test")
    _settle()
    immich.trash(immich.asset_at("Été/a.jpg")["id"])
    _settle(1)
    assert not (library / "Été" / "a.jpg").exists()  # dans la corbeille de Jabba (30 jours), pas effacée
    assert photos_showcase.status()["trashed"] == 1
    trashed = next(iter(photos_showcase._load()["trashed"]))
    immich.untrash(trashed)
    _settle(1)
    assert (library / "Été" / "a.jpg").exists()
    assert photos_showcase.status()["trashed"] == 0


def test_an_album_files_the_photos_waiting_in_the_inbox(immich, library):  # noqa: F811
    _photo(library, "Été/a.jpg", (10, 20, 30))
    _photo(library, "À ranger/b.jpg", (40, 50, 60))
    _photo(library, "À ranger/c.jpg", (70, 80, 90))
    _photo(library, "À ranger/d.jpg", (100, 110, 120))
    _reindex(library)
    photos_showcase.after_install("test")
    _settle()
    summer = immich.album_named("Été")
    summer["assets"].append(immich.asset_at("À ranger/b.jpg")["id"])  # ajoutée à l'album d'un dossier
    summer["updatedAt"] = immich._now()
    immich.add_album("Noël", [immich.asset_at("À ranger/c.jpg")["id"]])  # nouvel album de « À ranger »
    mixed = immich.add_album("Best of", [immich.asset_at("Été/a.jpg")["id"], immich.asset_at("À ranger/d.jpg")["id"]])
    _settle(6)
    assert (library / "Été" / "b.jpg").exists() and (library / "Noël" / "c.jpg").exists()
    assert (library / "À ranger" / "d.jpg").exists()  # album mêlé : rien ne bouge
    assert len(immich.album_named("Été")["assets"]) == 2 and len(immich.album_named("Noël")["assets"]) == 1
    assert immich.albums[mixed]["albumName"] == "Best of"


def test_unplugged_disk_does_not_erase_immich_and_disconnect_cleans_up(immich, library):  # noqa: F811
    for number in range(30):
        _photo(library, f"Vrac/{number}.jpg", (number, 2 * number, 3 * number))
    _reindex(library)
    photos_showcase.after_install("test")
    _settle()
    for asset in immich.assets.values():  # tout hors ligne d'un coup : un disque débranché
        asset.update(isOffline=True)
    photos_showcase._clean_ghosts(photos_showcase._load(), list(immich.assets.values()), "/jabba/photos")
    assert len(immich.assets) == 30
    photos_showcase.disconnect("test")
    assert not immich.libraries and not immich.albums and not immich.keys
    assert not photos_showcase.status()["linked"] and (library / "Vrac" / "0.jpg").exists()


def test_the_routes_need_an_admin_and_check_what_they_get(immich, library):  # noqa: F811
    from fastapi.testclient import TestClient

    import main

    headers = {"X-Jabba": "1"}
    with TestClient(main.app, base_url="https://testserver") as client:
        assert client.post("/api/photos/showcase/plug", headers=headers).status_code in (401, 403)
        assert client.post("/api/photos/showcase/unplug", headers=headers).status_code in (401, 403)
        login = {"username": "serveur-demo", "password": "demo-mot-de-passe"}
        assert client.post("/api/admin/login", json=login, headers=headers).status_code == 200
        state = client.get("/api/photos/showcase", headers=headers).json()
        assert state["installed"] is False and state["linked"] is False
        refused = client.post("/api/photos/showcase/login", json={"email": ["x"], "password": 3}, headers=headers)
        assert refused.status_code == 400


def test_immich_follows_the_photos_folder_when_it_moves(immich, library, monkeypatch):  # noqa: F811
    photos_showcase.after_install("test")
    moved = library.parent / "Archives" / "Photos"
    moved.parent.mkdir()
    os.rename(library, moved)
    monkeypatch.setattr(photos, "root_real", lambda: str(moved))
    immich.folders = {"/jabba/photos": str(moved)}
    photos_showcase.watch()
    assert immich.linked_to[-1] == {"path": str(moved)} and photos_showcase._load()["root"] == str(moved)


def test_the_host_action_only_takes_a_folder_of_the_data_disk():
    from host import actions
    from host.action_common import ActionError

    command, _ = actions.build("immich_photos", {"path": "/srv/data/dossiers/Photos"})
    assert command[-1] == "/srv/data/dossiers/Photos" and command[-2] == "/opt/stacks/immich"
    for bad in ("/srv/data", "/srv/data/", "/etc", "/srv/data/../etc", "/srv/data/a/./b", "/srv/data/a\nb", None, 3):
        with pytest.raises(ActionError):
            actions.build("immich_photos", {"path": bad})
