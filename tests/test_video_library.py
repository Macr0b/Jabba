"""Vidéothèque : noms de fichiers reconnus, dossiers relus, fiches de Wikipédia, reprise de lecture."""

import pathlib

import pytest

from services import disk_browser, files_source, video_library, video_names, wikipedia_info


@pytest.mark.parametrize(
    "name, title, year",
    [
        ("Inception (2010).mkv", "Inception", 2010),
        ("Inception.2010.1080p.BluRay.x264-GROUPE.mkv", "Inception", 2010),
        ("Le.Fabuleux.Destin.d'Amelie.Poulain.2001.MULTI.1080p.mkv", "Le Fabuleux Destin d'Amelie Poulain", 2001),
        ("Les Tontons flingueurs.avi", "Les Tontons flingueurs", None),
        ("1917 (2019).mp4", "1917", 2019),
        ("Blade Runner 2049 (2017) [4K HDR].mkv", "Blade Runner 2049", 2017),
    ],
)
def test_movie_names(name, title, year):
    assert video_names.movie(name) == {"title": title, "year": year}


def test_episode_names():
    found = video_names.episode("Kaamelott S01E02 Les Tartes aux myrtilles.mkv", ["Kaamelott", "Livre 1"])
    assert found == {"show": "Kaamelott", "season": 1, "episode": 2, "title": "Les Tartes aux myrtilles"}
    # Sans dossier de série (ou un simple dossier « Saison 2 ») : la série vient du nom du fichier.
    found = video_names.episode("The.Office.US.s02e05.720p.WEB.mkv", ["Saison 2"])
    assert (found["show"], found["season"], found["episode"]) == ("The Office US", 2, 5)
    assert video_names.episode("Dark 1x03.mp4", [])["episode"] == 3
    assert video_names.episode("Inception (2010).mkv", []) is None
    assert video_names.is_video("film.MKV") and not video_names.is_video("film-sample.mkv")
    assert not video_names.is_video("film.srt")


@pytest.fixture
def library(tmp_path, monkeypatch):
    media = tmp_path / "srv" / "media"
    (media / "Films").mkdir(parents=True)
    (media / "Séries" / "Kaamelott" / "Livre 1").mkdir(parents=True)
    for name in ("Inception (2010).mkv", "Amélie (2001).mp4", ".cache.mkv", "notes.txt"):
        (media / "Films" / name).write_bytes(b"x" * 10)
    for number in (1, 2, 3):
        (media / "Séries" / "Kaamelott" / "Livre 1" / f"Kaamelott S01E0{number}.mkv").write_bytes(b"x")
    monkeypatch.setattr(video_library, "STATE_FILE", str(tmp_path / "videotheque.json"))
    monkeypatch.setattr(video_library, "PROGRESS_FILE", str(tmp_path / "videotheque-progression.json"))
    monkeypatch.setattr(video_library, "POSTERS_DIR", str(tmp_path / "affiches"))
    monkeypatch.setattr(disk_browser, "roots", lambda: {"Films et séries": str(media)})
    monkeypatch.setattr(files_source, "known_disks", lambda: {})
    monkeypatch.setattr(video_library, "_frame", lambda path, target: False)
    video_library.set_enabled(True)
    video_library.set_folders(
        [{"path": "/Films et séries/Films", "kind": "movies"}, {"path": "Films et séries/Séries/", "kind": "shows"}]
    )
    return media


def test_folders_must_be_on_a_disk_or_server_folder(library):
    with pytest.raises(ValueError):
        video_library.set_folders([{"path": "/Mes photos", "kind": "movies"}])
    with pytest.raises(ValueError):
        video_library.set_folders([{"path": "/Films et séries/../../etc", "kind": "movies"}])
    with pytest.raises(ValueError):
        video_library.set_folders([{"path": "/Films et séries", "kind": "musique"}])
    assert video_library.folders()[1]["path"] == "/Films et séries/Séries"


def test_scan_finds_movies_and_episodes_and_keeps_unplugged_ones(library, monkeypatch):
    assert video_library.scan() == 5
    data = video_library.overview("rob")
    assert [m["name"] for m in data["movies"]] == ["Amélie", "Inception"]
    show = data["shows"][0]
    assert (show["name"], show["episodes"], show["unwatched"], show["poster"]) == ("Kaamelott", 3, 3, "")
    assert data["movies"][1]["path"] == "/Films et séries/Films/Inception (2010).mkv"
    (library / "Films" / "Amélie (2001).mp4").unlink()
    assert video_library.scan() == 4  # partie pour de bon
    # Disque débranché : ses vidéos restent connues.
    monkeypatch.setattr(video_library, "_present", lambda folder: "Séries" not in folder["path"])
    import shutil

    shutil.rmtree(library / "Séries")
    assert video_library.scan() == 4


def test_wikipedia_info_once_per_title(library, monkeypatch):
    asked = []

    def find(title, year, kind):
        asked.append((title, year, kind))
        return {
            "title": title + " (film)",
            "summary": "Un rêve dans un rêve.",
            "year": year,
            "url": "https://fr.wikipedia.org/wiki/x",
            "image_url": "https://upload.wikimedia.org/a.jpg",
        }

    def download(url, path):
        open(path, "wb").write(b"\xff\xd8 jpeg")
        return "image/jpeg"

    monkeypatch.setattr(wikipedia_info, "find", find)
    monkeypatch.setattr(wikipedia_info, "download_image", download)
    monkeypatch.setattr(
        wikipedia_info,
        "details",
        lambda qid, kind: {
            "directors": ["Christopher Nolan"],
            "cast": ["Leonardo DiCaprio", "Marion Cotillard"],
            "genres": [],
            "duration": None,
            "saga": "",
        },
    )
    video_library.scan()
    assert video_library.enrich(limit=10) == 3  # deux films et une série (pas un appel par épisode)
    assert video_library.enrich(limit=10) == 0
    assert sorted(asked) == [("Amélie", 2001, "movie"), ("Inception", 2010, "movie"), ("Kaamelott", None, "show")]
    inception = next(m for m in video_library.overview("rob")["movies"] if m["title"] == "Inception")
    assert inception["summary"] == "Un rêve dans un rêve." and inception["poster"]
    assert inception["directors"] == ["Christopher Nolan"] and "Marion Cotillard" in inception["cast"]
    path, kind = video_library.poster(inception["poster"])
    assert kind == "image/jpeg" and open(path, "rb").read().startswith(b"\xff\xd8")
    with pytest.raises(KeyError):
        video_library.poster("movie|inconnu|")


def test_progress_continue_watching_and_next_episode(library):
    video_library.scan()
    data = video_library.overview("rob")
    inception = next(m for m in data["movies"] if m["title"] == "Inception")
    video_library.save_progress("rob", inception["id"], 1800, 8880)
    assert video_library.overview("rob")["continue"][0]["id"] == inception["id"]
    assert video_library.overview("paul")["continue"] == []  # chacun son avancée
    video_library.save_progress("rob", inception["id"], 8500, 8880)  # générique de fin : vu
    movie = video_library.movie("rob", inception["id"])
    assert movie["watched"] and movie["position"] == 0 and video_library.overview("rob")["continue"] == []
    show = video_library.show("rob", "Kaamelott")
    first = show["seasons"][0]["episodes"][0]
    assert show["next"]["episode"] == 1
    video_library.set_watched("rob", first["id"], True)
    assert video_library.show("rob", "Kaamelott")["next"]["episode"] == 2
    video_library.set_watched("rob", first["id"], False)
    assert video_library.show("rob", "Kaamelott")["next"]["episode"] == 1
    with pytest.raises(KeyError):
        video_library.save_progress("rob", "inconnu", 1, 2)
    with pytest.raises(KeyError):
        video_library.show("rob", "Inconnue")


def test_wikipedia_picks_the_film_of_the_right_year(monkeypatch):
    pages = [
        {"key": "Inception", "title": "Inception", "description": "page d'homonymie"},
        {
            "key": "Inception_(film)",
            "title": "Inception (film)",
            "description": "film de Christopher Nolan sorti en 2010",
        },
    ]
    calls = []

    def get(url, params=None):
        calls.append(url)
        if "search" in url:
            return {"pages": pages}
        return {
            "title": "Inception (film)",
            "extract": "Résumé.",
            "description": "film de 2010",
            "originalimage": {"source": "https://upload.wikimedia.org/i.jpg"},
            "content_urls": {"desktop": {"page": "https://fr.wikipedia.org/wiki/Inception_(film)"}},
        }

    monkeypatch.setattr(wikipedia_info, "_get", get)
    found = wikipedia_info.find("Inception", 2010)
    assert found["title"] == "Inception (film)" and found["year"] == 2010 and calls[-1].endswith("Inception_%28film%29")
    assert wikipedia_info.download_image("https://exemple.fr/i.jpg", "/tmp/x") is False  # seulement Wikimedia


def test_wikidata_director_and_cast(monkeypatch):
    def get(url, params=None):
        if "EntityData" in url:
            claim = lambda q: {"mainsnak": {"datavalue": {"value": {"id": q}}}}  # noqa: E731
            return {
                "entities": {
                    "Q25188": {"claims": {"P57": [claim("Q25191")], "P161": [claim("Q38111"), claim("Q8927")]}}
                }
            }
        assert params["ids"] == "Q25191|Q38111|Q8927"
        return {
            "entities": {
                "Q25191": {"labels": {"fr": {"value": "Christopher Nolan"}}},
                "Q38111": {"labels": {"en": {"value": "Leonardo DiCaprio"}}},
                "Q8927": {"labels": {}},
            }
        }

    monkeypatch.setattr(wikipedia_info, "_get", get)
    assert wikipedia_info.people("Q25188") == {"directors": ["Christopher Nolan"], "cast": ["Leonardo DiCaprio"]}
    assert wikipedia_info.people("pas-un-id") == {"directors": [], "cast": []}


def test_lists_per_account(library):
    video_library.scan()
    inception = next(m for m in video_library.overview("rob")["movies"] if m["title"] == "Inception")
    video_library.set_in_list("rob", "favorites", inception["id"], True)
    video_library.set_in_list("rob", "favorites", "show:Kaamelott", True)
    video_library.set_in_list("rob", "later", inception["id"], True)
    data = video_library.overview("rob")
    assert [v["name"] for v in data["favorites"]] == ["Inception", "Kaamelott"]
    assert [v["name"] for v in data["later"]] == ["Inception"]
    movie = video_library.movie("rob", inception["id"])
    assert movie["favorite"] and movie["later"] and video_library.show("rob", "Kaamelott")["favorite"]
    assert video_library.overview("paul")["favorites"] == []  # chacun ses listes
    video_library.set_in_list("rob", "later", inception["id"], False)
    assert video_library.overview("rob")["later"] == []
    with pytest.raises(ValueError):
        video_library.set_in_list("rob", "poubelle", inception["id"], True)
    with pytest.raises(KeyError):
        video_library.set_in_list("rob", "favorites", "show:Inconnue", True)
    with pytest.raises(KeyError):
        video_library.set_in_list("rob", "favorites", "inconnu", True)


def test_genres_and_related_films(library, monkeypatch):
    for name in (
        "Interstellar (2014).mkv",
        "Tenet (2020).mkv",
        "Le Hobbit (2012).mkv",
        "Le Seigneur des anneaux (2001).mkv",
    ):
        (library / "Films" / name).write_bytes(b"x")
    facts = {
        "Inception": ("Christopher Nolan", ["Science-fiction", "Action"], ""),
        "Interstellar": ("Christopher Nolan", ["Science-fiction"], ""),
        "Tenet": ("Christopher Nolan", ["Action"], ""),
        "Le Hobbit": ("Peter Jackson", ["Fantasy"], "Terre du Milieu"),
        "Le Seigneur des anneaux": ("Peter Jackson", ["Fantasy"], "Terre du Milieu"),
        "Amélie": ("Jean-Pierre Jeunet", ["Comédie"], ""),
    }
    monkeypatch.setattr(
        wikipedia_info, "find", lambda t, y, k: {"title": t, "summary": "", "url": "", "image_url": "", "wikidata": t}
    )
    monkeypatch.setattr(
        wikipedia_info,
        "details",
        lambda qid, kind: {
            "directors": [facts.get(qid, ("x", [], ""))[0]],
            "cast": [],
            "genres": facts.get(qid, ("", [], ""))[1],
            "duration": 148,
            "saga": facts.get(qid, ("", [], ""))[2],
        },
    )
    video_library.scan()
    video_library.enrich(limit=20)
    data = video_library.overview("rob")
    assert data["genres"][:2] == ["Science-fiction", "Action"] or data["genres"][0] in (
        "Fantasy",
        "Science-fiction",
        "Action",
    )
    films = {m["title"]: m for m in data["movies"]}
    assert films["Inception"]["length"] == 148 and films["Inception"]["genres"] == ["Science-fiction", "Action"]
    related = video_library.movie("rob", films["Inception"]["id"])["related"]
    assert [m["title"] for m in related["director"]] == ["Interstellar", "Tenet"] and related["saga"] == []
    hobbit = video_library.movie("rob", films["Le Hobbit"]["id"])["related"]
    assert [m["title"] for m in hobbit["saga"]] == ["Le Seigneur des anneaux"] and hobbit[
        "director"
    ] == []  # pas en double


def test_wikidata_genres_duration_and_saga(monkeypatch):
    def claim(value):
        return {"mainsnak": {"datavalue": {"value": value}}}

    def get(url, params=None):
        if "EntityData" in url:
            return {
                "entities": {
                    "Q1": {
                        "claims": {
                            "P136": [claim({"id": "Q10"})],
                            "P179": [claim({"id": "Q20"})],
                            "P2047": [claim({"amount": "+178", "unit": "http://www.wikidata.org/entity/Q7727"})],
                        }
                    }
                }
            }
        return {
            "entities": {
                "Q10": {"labels": {"fr": {"value": "film de fantasy"}}},
                "Q20": {"labels": {"fr": {"value": "Le Seigneur des anneaux"}}},
            }
        }

    monkeypatch.setattr(wikipedia_info, "_get", get)
    assert wikipedia_info.details("Q1") == {
        "directors": [],
        "cast": [],
        "genres": ["Fantasy"],
        "duration": 178,
        "saga": "Le Seigneur des anneaux",
    }


def test_cards_do_not_look_like_buttons():
    """Une carte voisine (« Du même réalisateur »…) est un lien : elle ne porte aucun attribut que la fiche
    branche à une action (data-watched, data-play, data-list), sinon la toucher envoie « Vu » à une vidéo « 0 »."""
    cards = (pathlib.Path(__file__).parent.parent / "app/static/js/components/video_cards.js").read_text()
    for attribute in ("data-watched=", "data-play=", "data-list="):
        assert attribute not in cards
