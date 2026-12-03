"""Vidéothèque : la bonne fiche (« Noah » n'est pas « Noah Beck »), « Corriger la fiche », genres
comptés pour les rangées façon Netflix, et le son recalé dans le lecteur."""

import pytest
from test_video_library import library  # noqa: F401 — la même vidéothèque de test

from services import papers_snippet, video_fix, video_library, video_player, wikipedia_info


def test_a_page_named_like_someone_else_is_not_the_film():
    tiktok = {"key": "Noah_Beck", "title": "Noah Beck", "description": "personnalité", "excerpt": "il tourne un film"}
    film = {"key": "Noah_(film)", "title": "Noah (film)", "description": "film de Darren Aronofsky sorti en 2014"}
    assert wikipedia_info._pick([tiktok, film], 2014, "movie", "fr", "Noah")["key"] == "Noah_(film)"
    assert wikipedia_info._pick([tiktok], None, "movie", "fr", "Noah") is None  # mieux rien qu'une mauvaise fiche
    amelie = {"key": "x", "title": "Le Fabuleux Destin d'Amélie Poulain", "description": "film français de 2001"}
    assert wikipedia_info._pick([amelie], 2001, "movie", "fr", "Le fabuleux destin d'Amelie Poulain")  # accents, casse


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
    _fake_wikipedia(monkeypatch, {"Inception": _page("Inception Beck"), "Amélie": _page("Amélie (film)")})
    video_library.enrich(limit=10)
    state = video_library._read()
    key = next(i["info"] for i in state["items"].values() if i["title"] == "Inception")
    old = {**state["info"][key]}
    old.pop("checked")  # une fiche d'avant la recherche stricte
    state["info"][key] = old
    video_library._write(state)
    _fake_wikipedia(monkeypatch, {"Inception": _page("Inception (film)")})
    assert video_library.enrich(limit=10) == 1  # seule la fiche douteuse est revérifiée
    assert video_library._read()["info"][key]["title"] == "Inception (film)"
    movie_id = next(i for i, item in video_library._read()["items"].items() if item["title"] == "Inception")
    monkeypatch.setattr(wikipedia_info, "summary", lambda language, page: _page("Inception (choisi)"))
    info = video_fix.choose({"movie": movie_id}, "fr", "Inception_(film)")
    assert info["chosen"] and info["title"] == "Inception (choisi)"
    _fake_wikipedia(monkeypatch, {"Inception": _page("Autre")})
    video_library.enrich(limit=10)
    assert video_library._read()["info"][key]["title"] == "Inception (choisi)"  # plus jamais remplacée seule
    assert not video_fix.clear({"show": "Kaamelott"})["found"]
    with pytest.raises(KeyError):
        video_fix.choose({"movie": "inconnu"}, "fr", "x")


def test_genre_counts_for_the_rows(library, monkeypatch):  # noqa: F811
    video_library.scan()
    _fake_wikipedia(monkeypatch, {"Inception": _page("Inception"), "Amélie": _page("Amélie")})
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
    text = "Facture EDF.\fÉchéance : 12/04/2024, montant 45 €."
    parts = papers_snippet.snippet(text, ["echeance"])
    assert ["Échéance", True] in parts and "".join(p for p, _ in parts).startswith("Facture EDF. Échéance")
    assert papers_snippet.snippet(text, ["absent"]) == []
    long = "mot " * 100 + "trouve " + "mot " * 100
    parts = papers_snippet.snippet(long, ["trouve"])
    assert parts[0][0] == "…" and parts[-1][0].endswith("…") and len("".join(p for p, _ in parts)) < 260
