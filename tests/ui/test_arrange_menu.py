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
