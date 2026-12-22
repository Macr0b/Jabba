"""Vidéothèque : la fiche d'un film. La démo n'a pas de films : la fiche est imitée. Lecture en grand, puis trois
bascules (vu, favori, plus tard) qui disent leur état ; les genres en petites étiquettes qui mènent au filtre ;
rien ne déborde au téléphone."""

import json

from playwright.sync_api import expect
from test_screens import test_video_library_first_steps

MOVIE = {
    "id": "f1",
    "name": "Un film d'essai",
    "year": 1998,
    "length": 96,
    "path": "/Films et séries/Films/essai.mkv",
    "poster": "",
    "poster_v": 0,
    "watched": False,
    "favorite": True,
    "later": False,
    "position": 4620,
    "genres": ["Comédie", "Aventure", "Pour enfants"],
    "summary": "Une fourmi part chercher de l'aide pour sauver sa colonie.",
    "directors": ["Une réalisatrice"],
    "cast": ["Un acteur", "Une actrice"],
    "saga": "",
    "related": {},
    "wiki": "",
}


def test_movie_page(page):
    sent = []

    def lists(route):
        sent.append(json.loads(route.request.post_data))
        route.fulfill(body="{}", content_type="application/json")

    page.route(
        "**/api/videos/movie/f1", lambda route: route.fulfill(body=json.dumps(MOVIE), content_type="application/json")
    )
    page.route("**/api/videos/list", lists)
    test_video_library_first_steps(page)  # la vidéothèque activée
    page.goto(page.root + "/#/videotheque?film=f1")
    expect(page.get_by_role("heading", name="Un film d'essai")).to_be_visible()
    expect(page.locator(".video-play .btn-primary")).to_contain_text("Reprendre à 1 h 17")
    toggles = page.locator(".video-toggles .video-toggle")
    expect(toggles).to_have_count(3)
    expect(page.get_by_role("button", name="Dans mes favoris")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("button", name="Déjà vu")).to_have_attribute("aria-pressed", "false")
    expect(page.locator(".video-genre")).to_have_text(["Comédie", "Aventure", "Pour enfants"])
    expect(page.locator(".video-genre").first).to_have_attribute("href", "#/videotheque?genre=Com%C3%A9die")
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= page.viewport_size["width"], "la fiche déborde"
    if page.device != "ordinateur":  # au doigt : les trois bascules sur une seule ligne
        boxes = [toggles.nth(i).bounding_box() for i in range(3)]
        assert len({round(box["y"]) for box in boxes}) == 1
    page.screenshot(path=f"/tmp/film-{page.viewport_size['width']}.png", full_page=True)
    page.get_by_role("button", name="À regarder plus tard").click()
    for _ in range(50):  # la demande part après le clic : on lui laisse le temps d'arriver
        if sent:
            break
        page.wait_for_timeout(100)
    assert sent and sent[0] == {"list": "later", "key": "f1", "on": True}
