"""Recherche partout (⌘K) : chaque outil répond selon ses règles ; un outil absent ou fermé ne répond pas."""

import pytest
from fastapi import HTTPException

from routes import find


class FakeRequest:
    class state:
        name = "rob"


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.setattr(find.guard, "require_admin", lambda request: None)
    monkeypatch.setattr(find.papers_access, "who", lambda request: "rob")
    for module in (find.papers_routes, find.workshop_routes, find.video_routes):
        monkeypatch.setattr(module, "_ready", lambda request: None)
    monkeypatch.setattr(
        find.papers,
        "overview",
        lambda q, filters, viewer: {"documents": [{"id": "d1", "title": "Facture électricité", "date": "2026-11-02"}]},
    )
    monkeypatch.setattr(find.workshop, "machines", lambda: [{"id": "m1", "name": "Laser", "model": "Speedy 360"}])
    monkeypatch.setattr(
        find.workshop_stock,
        "overview",
        lambda: {"items": [{"id": "i1", "name": "Vis M4", "asset": "000-001"}, {"id": "i2", "name": "Colle"}]},
    )
    monkeypatch.setattr(
        find.video_library,
        "overview",
        lambda user: {
            "movies": [{"id": "v1", "name": "Le Grand Voyage", "year": 2020, "cast": ["Une Actrice"]}],
            "shows": [{"name": "Une Série", "cast": []}],
        },
    )


def test_each_tool_answers_with_links(tools):
    groups = {group["id"]: group for group in find.find(FakeRequest(), q="vis")["groups"]}
    assert groups["stock"]["items"] == [{"title": "Vis M4", "detail": "000-001", "href": "#/atelier?article=i1"}]
    assert groups["papers"]["items"][0]["href"] == "#/papiers?doc=d1"  # les papiers cherchent eux-mêmes
    assert "machines" not in groups and "videos" not in groups


def test_accents_and_people_and_numbers(tools):
    assert find.find(FakeRequest(), q="actrice")["groups"][-1]["items"][0]["href"] == "#/videotheque?film=v1"
    assert find.find(FakeRequest(), q="speedy")["groups"][1]["items"][0]["title"] == "Laser"
    assert find.find(FakeRequest(), q="000-001")["groups"][-1]["items"][0]["title"] == "Vis M4"


def test_a_closed_tool_stays_silent(tools, monkeypatch):
    def closed(request):
        raise HTTPException(403, "Pas d'accès")

    monkeypatch.setattr(find.workshop_routes, "_ready", closed)
    ids = [group["id"] for group in find.find(FakeRequest(), q="vis")["groups"]]
    assert ids == ["papers"]
    assert find.find(FakeRequest(), q="v")["groups"] == []  # une lettre : rien
