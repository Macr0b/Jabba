"""Vidéothèque : noms de fichiers reconnus, dossiers relus, fiches de Wikipédia, reprise de lecture."""

import pathlib

import pytest

from services import disk_browser, files_source, video_library, video_names, wikipedia_info


@pytest.mark.parametrize(
    "name, title, year",
    [
        ("Ignition (2010).mkv", "Ignition", 2010),
        ("Ignition.2010.1080p.BluRay.x264-GROUPE.mkv", "Ignition", 2010),
        ("Le.Fabuleux.Destin.d'Amethyste.Poulain.2001.MULTI.1080p.mkv", "Le Fabuleux Destin d'Amethyste Poulain", 2001),
        ("Les Tontons flingueurs.avi", "Les Tontons flingueurs", None),
        ("1917 (2019).mp4", "1917", 2019),
        ("Blade Runner 2049 (2017) [4K HDR].mkv", "Blade Runner 2049", 2017),
    ],
)
def test_movie_names(name, title, year):
    assert video_names.movie(name) == {"title": title, "year": year}


def test_episode_names():
    found = video_names.episode("Karavane S01E02 Les Tartes aux myrtilles.mkv", ["Karavane", "Livre 1"])
    assert found == {"show": "Karavane", "season": 1, "episode": 2, "title": "Les Tartes aux myrtilles"}
    # Sans dossier de série (ou un simple dossier « Saison 2 ») : la série vient du nom du fichier.
    found = video_names.episode("The.Office.US.s02e05.720p.WEB.mkv", ["Saison 2"])
    assert (found["show"], found["season"], found["episode"]) == ("The Office US", 2, 5)
    assert video_names.episode("Dark 1x03.mp4", [])["episode"] == 3
    assert video_names.episode("Ignition (2010).mkv", []) is None
    assert video_names.is_video("film.MKV") and not video_names.is_video("film-sample.mkv")
    assert not video_names.is_video("film.srt")


@pytest.fixture
def library(tmp_path, monkeypatch):
    media = tmp_path / "srv" / "media"
    (media / "Films").mkdir(parents=True)
    (media / "Séries" / "Karavane" / "Livre 1").mkdir(parents=True)
    for name in ("Ignition (2010).mkv", "Améthyste (2001).mp4", ".cache.mkv", "notes.txt"):
        (media / "Films" / name).write_bytes(b"x" * 10)
    for number in (1, 2, 3):
        (media / "Séries" / "Karavane" / "Livre 1" / f"Karavane S01E0{number}.mkv").write_bytes(b"x")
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
    assert [m["name"] for m in data["movies"]] == ["Améthyste", "Ignition"]
    show = data["shows"][0]
    assert (show["name"], show["episodes"], show["unwatched"], show["poster"]) == ("Karavane", 3, 3, "")
    assert data["movies"][1]["path"] == "/Films et séries/Films/Ignition (2010).mkv"
    (library / "Films" / "Améthyste (2001).mp4").unlink()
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
            "directors": ["Paul Durand"],
            "cast": ["Léo Moreau", "Claire Fontaine"],
            "genres": [],
            "duration": None,
            "saga": "",
        },
    )
    video_library.scan()
    assert video_library.enrich(limit=10) == 3  # deux films et une série (pas un appel par épisode)
    assert video_library.enrich(limit=10) == 0
    assert sorted(asked) == [("Améthyste", 2001, "movie"), ("Ignition", 2010, "movie"), ("Karavane", None, "show")]
    ignition = next(m for m in video_library.overview("rob")["movies"] if m["title"] == "Ignition")
    assert ignition["summary"] == "Un rêve dans un rêve." and ignition["poster"]
    assert ignition["directors"] == ["Paul Durand"] and "Claire Fontaine" in ignition["cast"]
    path, kind = video_library.poster(ignition["poster"])
    assert kind == "image/jpeg" and open(path, "rb").read().startswith(b"\xff\xd8")
    with pytest.raises(KeyError):
        video_library.poster("movie|inconnu|")


def test_progress_continue_watching_and_next_episode(library):
    video_library.scan()
    data = video_library.overview("rob")
    ignition = next(m for m in data["movies"] if m["title"] == "Ignition")
    video_library.save_progress("rob", ignition["id"], 1800, 8880)
    assert video_library.overview("rob")["continue"][0]["id"] == ignition["id"]
    assert video_library.overview("paul")["continue"] == []  # chacun son avancée
    video_library.save_progress("rob", ignition["id"], 8500, 8880)  # générique de fin : vu
    movie = video_library.movie("rob", ignition["id"])
    assert movie["watched"] and movie["position"] == 0 and video_library.overview("rob")["continue"] == []
    show = video_library.show("rob", "Karavane")
    first = show["seasons"][0]["episodes"][0]
    assert show["next"]["episode"] == 1
    video_library.set_watched("rob", first["id"], True)
    assert video_library.show("rob", "Karavane")["next"]["episode"] == 2
    video_library.set_watched("rob", first["id"], False)
    assert video_library.show("rob", "Karavane")["next"]["episode"] == 1
    with pytest.raises(KeyError):
        video_library.save_progress("rob", "inconnu", 1, 2)
    with pytest.raises(KeyError):
        video_library.show("rob", "Inconnue")


def test_wikipedia_picks_the_film_of_the_right_year(monkeypatch):
    pages = [
        {"key": "Ignition", "title": "Ignition", "description": "page d'homonymie"},
        {
            "key": "Ignition_(film)",
            "title": "Ignition (film)",
            "description": "film de Paul Durand sorti en 2010",
        },
    ]
    calls = []

    def get(url, params=None):
        calls.append(url)
        if "search" in url:
            return {"pages": pages}
        return {
            "title": "Ignition (film)",
            "extract": "Résumé.",
            "description": "film de 2010",
            "originalimage": {"source": "https://upload.wikimedia.org/i.jpg"},
            "content_urls": {"desktop": {"page": "https://fr.wikipedia.org/wiki/Ignition_(film)"}},
        }

    monkeypatch.setattr(wikipedia_info, "_get", get)
    found = wikipedia_info.find("Ignition", 2010)
    assert found["title"] == "Ignition (film)" and found["year"] == 2010 and calls[-1].endswith("Ignition_%28film%29")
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
                "Q25191": {"labels": {"fr": {"value": "Paul Durand"}}},
                "Q38111": {"labels": {"en": {"value": "Léo Moreau"}}},
                "Q8927": {"labels": {}},
            }
        }

    monkeypatch.setattr(wikipedia_info, "_get", get)
    assert wikipedia_info.people("Q25188") == {"directors": ["Paul Durand"], "cast": ["Léo Moreau"]}
    assert wikipedia_info.people("pas-un-id") == {"directors": [], "cast": []}


def test_lists_per_account(library):
    video_library.scan()
    ignition = next(m for m in video_library.overview("rob")["movies"] if m["title"] == "Ignition")
    video_library.set_in_list("rob", "favorites", ignition["id"], True)
    video_library.set_in_list("rob", "favorites", "show:Karavane", True)
    video_library.set_in_list("rob", "later", ignition["id"], True)
    data = video_library.overview("rob")
    assert [v["name"] for v in data["favorites"]] == ["Ignition", "Karavane"]
    assert [v["name"] for v in data["later"]] == ["Ignition"]
    movie = video_library.movie("rob", ignition["id"])
    assert movie["favorite"] and movie["later"] and video_library.show("rob", "Karavane")["favorite"]
    assert video_library.overview("paul")["favorites"] == []  # chacun ses listes
    video_library.set_in_list("rob", "later", ignition["id"], False)
    assert video_library.overview("rob")["later"] == []
    with pytest.raises(ValueError):
        video_library.set_in_list("rob", "poubelle", ignition["id"], True)
    with pytest.raises(KeyError):
        video_library.set_in_list("rob", "favorites", "show:Inconnue", True)
    with pytest.raises(KeyError):
        video_library.set_in_list("rob", "favorites", "inconnu", True)


def test_genres_and_related_films(library, monkeypatch):
    for name in (
        "Intersidéral (2014).mkv",
        "Tenet (2020).mkv",
        "Le Hobbit (2012).mkv",
        "Le Château des Brumes (2001).mkv",
    ):
        (library / "Films" / name).write_bytes(b"x")
    facts = {
        "Ignition": ("Paul Durand", ["Science-fiction", "Action"], ""),
        "Intersidéral": ("Paul Durand", ["Science-fiction"], ""),
        "Tenet": ("Paul Durand", ["Action"], ""),
        "Le Hobbit": ("Peter Jackson", ["Fantasy"], "Terre du Milieu"),
        "Le Château des Brumes": ("Peter Jackson", ["Fantasy"], "Terre du Milieu"),
        "Améthyste": ("Jean-Pierre Garnier", ["Comédie"], ""),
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
    assert films["Ignition"]["length"] == 148 and films["Ignition"]["genres"] == ["Science-fiction", "Action"]
    related = video_library.movie("rob", films["Ignition"]["id"])["related"]
    assert [m["title"] for m in related["director"]] == ["Intersidéral", "Tenet"] and related["saga"] == []
    hobbit = video_library.movie("rob", films["Le Hobbit"]["id"])["related"]
    assert [m["title"] for m in hobbit["saga"]] == ["Le Château des Brumes"] and hobbit[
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
                "Q20": {"labels": {"fr": {"value": "Le Château des Brumes"}}},
            }
        }

    monkeypatch.setattr(wikipedia_info, "_get", get)
    assert wikipedia_info.details("Q1") == {
        "directors": [],
        "cast": [],
        "genres": ["Fantasy"],
        "duration": 178,
        "saga": "Le Château des Brumes",
    }


def test_cards_do_not_look_like_buttons():
    """Une carte voisine (« Du même réalisateur »…) est un lien : elle ne porte aucun attribut que la fiche
    branche à une action (data-watched, data-play, data-list), sinon la toucher envoie « Vu » à une vidéo « 0 »."""
    cards = (pathlib.Path(__file__).parent.parent / "app/static/js/components/video_cards.js").read_text()
    for attribute in ("data-watched=", "data-play=", "data-list="):
        assert attribute not in cards


def test_genres_are_cleaned_even_from_older_cards():
    """« film ou téléfilm d'aventure » → « Aventure » ; les fiches gardées d'avant (« Ou téléfilm d'aventure »)
    sont nettoyées à la lecture, sans doublon ; un genre déjà propre ne change pas."""
    from services import wikipedia_info

    assert wikipedia_info._genre("film ou téléfilm d'aventure") == "Aventure"
    assert wikipedia_info._genre("téléfilm pour enfants") == "Pour enfants"
    assert wikipedia_info._genre("série télévisée dramatique") == "Dramatique"
    assert wikipedia_info.clean_genres(
        ["Comédie", "Ou téléfilm d'aventure", "Aventure", "Ou téléfilm pour enfants"]
    ) == [
        "Comédie",
        "Aventure",
        "Pour enfants",
    ]
