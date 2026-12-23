"""Ranger ses outils : le menu (glisser, ou Alt + ↑ ↓) et « Mes outils » de l'Accueil suivent le même ordre ;
pendant le rangement, les petites tuiles prennent des commandes compactes qui restent dans la tuile."""

import pytest
from playwright.sync_api import expect
from test_screens import go_to

TOOLS = ("courses", "taches", "veille")


def _call(page, path):
    page.evaluate(
        "path => fetch(path, {method: 'POST', headers: {'X-Jabba': '1'}, credentials: 'same-origin'})"
        ".then(r => { if (!r.ok) throw new Error(r.status) })",
        path,
    )


@pytest.fixture
def tools(page):
    """Trois outils de Jabba ajoutés le temps du test (les autres tests les veulent absents)."""
    for tool in TOOLS:
        _call(page, f"/api/workbench/{tool}/install")
    page.evaluate(
        "fetch('/api/arrangement/home-tools', {method: 'PUT', headers: {'X-Jabba': '1', "
        "'Content-Type': 'application/json'}, body: JSON.stringify({order: [], hidden_items: []})})"
    )
    page.reload()
    yield page
    for tool in TOOLS:
        _call(page, f"/api/workbench/{tool}/remove")


def _menu(page):
    return page.locator("#nav-tools a").all_inner_texts()


def test_menu_arranged_with_the_keyboard(tools):
    page = tools
    if page.device != "ordinateur":
        pytest.skip("le menu de côté n'existe que sur ordinateur ; le téléphone range depuis l'Accueil")
    go_to(page, "accueil")
    expect(page.locator("#nav-tools a")).to_have_count(3)
    first = _menu(page)[0]
    page.locator("#nav-tools a").first.focus()
    page.keyboard.press("Alt+ArrowDown")
    expect(page.locator("#nav-tools a").nth(1)).to_have_text(first)
    expect(page.locator("#nav-tools a").nth(1)).to_be_focused()
    page.reload()  # gardé sur le serveur
    expect(page.locator("#nav-tools a").nth(1)).to_have_text(first)
    # L'Accueil suit le même ordre.
    go_to(page, "accueil")
    expect(page.locator("#home-tools .app-tile").nth(1)).to_contain_text(first)


def test_home_tiles_arranged_with_compact_controls(tools):
    page = tools
    go_to(page, "accueil")
    expect(page.locator("#home-tools .app-tile")).to_have_count(3)
    first = page.locator("#home-tools .app-tile-name").first.inner_text()
    page.click("#arrange-home")
    tile = page.locator("#home-tools .app-tile").first
    controls = tile.locator(".move-compact")
    expect(controls.locator("button")).to_have_count(3)
    box, inner = tile.bounding_box(), controls.bounding_box()
    assert inner["x"] >= box["x"] and inner["x"] + inner["width"] <= box["x"] + box["width"] + 0.5  # rien ne déborde
    expect(controls.locator("[data-hide]")).to_have_attribute("aria-label", f"Masquer {first}")
    controls.locator("[data-down]").click()
    expect(page.locator("#home-tools .app-tile-name").nth(1)).to_have_text(first)
    page.click("#arrange-home")  # Terminé : enregistré, et le menu suit
    if page.device == "ordinateur":
        expect(page.locator("#nav-tools a").nth(1)).to_have_text(first)
    else:
        expect(page.locator("#tab-tool")).not_to_have_text(first)


def _center(locator):
    box = locator.bounding_box()
    return {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}


def test_tiles_dragged_directly(tools):
    """À la souris : on glisse une tuile, sans passer par « Ranger » ; au doigt : appui long, puis glisser."""
    page = tools
    go_to(page, "accueil")
    names = page.locator("#home-tools .app-tile-name")
    expect(names).to_have_count(3)
    first = names.first.inner_text()
    tiles = page.locator("#home-tools .app-tile")
    if page.device == "ordinateur":
        tiles.first.drag_to(tiles.nth(2))
        expect(page.locator("#arrange-home")).to_have_attribute("aria-pressed", "false")  # pas de mode à ouvrir
    else:
        start, end = _center(tiles.first), _center(tiles.nth(2))
        init = {"pointerType": "touch", "pointerId": 7, "isPrimary": True}
        tiles.first.dispatch_event("pointerdown", {**init, "clientX": start["x"], "clientY": start["y"]})
        expect(page.locator("#arrange-home")).to_have_attribute("aria-pressed", "true")  # l'appui long range
        tiles.first.dispatch_event("pointermove", {**init, "clientX": end["x"], "clientY": end["y"]})
        tiles.first.dispatch_event("pointerup", {**init, "clientX": end["x"], "clientY": end["y"]})
        expect(page).to_have_url(page.root + "/#/accueil")  # le lien sous le doigt ne s'est pas ouvert
        page.click("#arrange-home")  # Terminé
    expect(names.nth(2)).to_have_text(first)
    page.wait_for_timeout(500)
    page.reload()
    expect(page.locator("#home-tools .app-tile-name").nth(2)).to_have_text(first)  # gardé sur le serveur


ALL = ("atelier", "courses", "taches", "papiers", "photos", "veille", "videotheque")


@pytest.fixture
def all_tools(page):
    """Les sept outils de Jabba ajoutés : le menu se regroupe."""
    for tool in ALL:
        _call(page, f"/api/workbench/{tool}/install")
    page.reload()
    yield page
    for tool in ALL:
        _call(page, f"/api/workbench/{tool}/remove")


def test_many_tools_are_grouped(all_tools):
    """Au-delà de trois outils : Médias et papiers, puis Maison et atelier, dans l'ordre rangé ; on range dans son
    groupe (Alt + ↓ sur le dernier d'un groupe ne le fait pas passer dans l'autre). Le téléphone : mêmes groupes dans Plus."""
    page = all_tools
    if page.device != "ordinateur":
        go_to(page, "plus")
        titles = page.locator("#content .shortcut-list .list-title")
        expect(titles.nth(0)).to_have_text("Médias et papiers")
        expect(titles.nth(1)).to_have_text("Maison et atelier")
        return
    go_to(page, "accueil")
    sections = page.locator("#nav-tools .nav-section")
    expect(sections).to_have_text(["Médias et papiers", "Maison et atelier"])
    media = page.locator('#nav-tools a[data-group="media"]')
    expect(media).to_have_count(3)
    last = media.last
    name = last.inner_text()
    last.focus()
    page.keyboard.press("Alt+ArrowDown")
    expect(page.locator('#nav-tools a[data-group="media"]').last).to_have_text(name)  # resté dans son groupe
    page.locator("nav.sidebar").screenshot(path="/tmp/menu-groupes.png")
