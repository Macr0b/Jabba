"""Vidéothèque : la bonne fiche (« Orion » n'est pas « Orion Dupont »), « Corriger la fiche », genres
comptés pour les rangées par genre, et le son recalé dans le lecteur."""

import pytest
from test_video_library import library  # noqa: F401 — la même vidéothèque de test

from services import papers_snippet, video_fix, video_library, video_player, wikipedia_info


def test_a_page_named_like_someone_else_is_not_the_film():
    person = {
        "key": "Orion_Dupont",
        "title": "Orion Dupont",
        "description": "personnalité",
        "excerpt": "il tourne un film",
    }
    film = {"key": "Orion_(film)", "title": "Orion (film)", "description": "film de Hugo Lefèvre sorti en 2014"}
    assert wikipedia_info._pick([person, film], 2014, "movie", "fr", "Orion")["key"] == "Orion_(film)"
    assert wikipedia_info._pick([person], None, "movie", "fr", "Orion") is None  # mieux rien qu'une mauvaise fiche
    amethyste = {"key": "x", "title": "Le Merveilleux Été d'Améthyste", "description": "film français de 2001"}
    assert wikipedia_info._pick([amethyste], 2001, "movie", "fr", "Le merveilleux ete d'Amethyste")  # accents, casse


def _fake_wikipedia(monkeypatch, found):
    monkeypatch.setattr(wikipedia_info, "find", lambda title, year, kind: found.get(title))
    monkeypatch.setattr(wikipedia_info, "download_image", lambda url, path: False)
    monkeypatch.setattr(
        wikipedia_info,
        "details",
        lambda qid, kind: {"directors": [], "cast": [], "genres": ["Drame"], "duration": None, "saga": ""},
    )


def _page(title):
    return {"title": title, "summary": "…", "year": None, "url": "", "image_url": "", "wikidata": ""}


def test_old_wrong_pages_are_checked_once_then_fixed_by_hand(library, monkeypatch):  # noqa: F811
    video_library.scan()
    _fake_wikipedia(monkeypatch, {"Ignition": _page("Ignition Beck"), "Améthyste": _page("Améthyste (film)")})
    video_library.enrich(limit=10)
    state = video_library._read()
    key = next(i["info"] for i in state["items"].values() if i["title"] == "Ignition")
    old = {**state["info"][key]}
    old.pop("checked")  # une fiche d'avant la recherche stricte
    state["info"][key] = old
    video_library._write(state)
    _fake_wikipedia(monkeypatch, {"Ignition": _page("Ignition (film)")})
    assert video_library.enrich(limit=10) == 1  # seule la fiche douteuse est revérifiée
    assert video_library._read()["info"][key]["title"] == "Ignition (film)"
    movie_id = next(i for i, item in video_library._read()["items"].items() if item["title"] == "Ignition")
    monkeypatch.setattr(wikipedia_info, "summary", lambda language, page: _page("Ignition (choisi)"))
    info = video_fix.choose({"movie": movie_id}, "fr", "Ignition_(film)")
    assert info["chosen"] and info["title"] == "Ignition (choisi)"
    _fake_wikipedia(monkeypatch, {"Ignition": _page("Autre")})
    video_library.enrich(limit=10)
    assert video_library._read()["info"][key]["title"] == "Ignition (choisi)"  # plus jamais remplacée seule
    assert not video_fix.clear({"show": "Karavane"})["found"]
    with pytest.raises(KeyError):
        video_fix.choose({"movie": "inconnu"}, "fr", "x")


def test_genre_counts_for_the_rows(library, monkeypatch):  # noqa: F811
    video_library.scan()
    _fake_wikipedia(monkeypatch, {"Ignition": _page("Ignition"), "Améthyste": _page("Améthyste")})
    video_library.enrich(limit=10)
    assert video_library.overview("rob")["genre_counts"] == {"Drame": 2}


def test_sound_is_kept_on_the_video_clock():
    media = {
        "video": {"codec": "h264", "pix_fmt": "yuv420p", "index": 0, "width": 1920, "height": 1080},
        "audios": [{"index": 1, "codec": "dts", "channel_count": 6}],
        "subtitles": [],
    }
    command, _ = video_player._ffmpeg_command(media, 90.0, 1, "/tmp/lecture")
    assert command[command.index("-af") + 1] == video_player.AUDIO_FILTER
    assert "+genpts" in command and command.index("+genpts") < command.index("ENTREE")


def test_search_shows_where_the_words_are():
    text = "Facture ELEC.\fÉchéance : 12/04/2024, montant 45 €."
    parts = papers_snippet.snippet(text, ["echeance"])
    assert ["Échéance", True] in parts and "".join(p for p, _ in parts).startswith("Facture ELEC. Échéance")
    assert papers_snippet.snippet(text, ["absent"]) == []
    long = "mot " * 100 + "trouve " + "mot " * 100
    parts = papers_snippet.snippet(long, ["trouve"])
    assert parts[0][0] == "…" and parts[-1][0].endswith("…") and len("".join(p for p, _ in parts)) < 260
