"""Recherche partout : ⌘K / Ctrl+K ou le bouton du menu, les écrans, le Guide, les fichiers ; ↑ ↓ et Entrée."""

import re

from playwright.sync_api import expect
from test_screens import go_to


def _open(page):
    if page.device == "ordinateur":
        page.keyboard.press("Control+k")
    else:
        go_to(page, "plus")
        page.locator(".palette-open").click()
    expect(page.locator("dialog.palette")).to_be_visible()
    return page.locator("dialog.palette input")


def test_screens_guide_and_keyboard(page):
    go_to(page, "accueil")
    field = _open(page)
    expect(page.locator(".palette-results")).to_contain_text("Tape au moins 2 lettres")
    field.fill("numeriser")  # sans accent
    expect(page.locator(".palette-item").first).to_contain_text("Numériser un papier")
    field.fill("partager dossier")
    guide = page.locator(".palette-group", has_text="Guide")
    expect(guide).to_contain_text("Partager un dossier avec quelqu'un")
    field.fill("reglages alertes")
    expect(page.locator(".palette-item[aria-selected=true]")).to_contain_text("Réglages › Alertes")
    field.press("Enter")
    expect(page).to_have_url(re.compile(r"#/reglages\?r=alertes$"))
    expect(page.locator("dialog.palette")).to_be_hidden()


def test_files_found_and_arrows(page):
    go_to(page, "accueil")
    field = _open(page)
    field.fill("film test")
    files = page.locator(".palette-group", has_text="Fichiers")
    expect(files).to_contain_text("Film test.mkv")
    count = page.locator(".palette-item").count()
    for _ in range(count - 1):
        field.press("ArrowDown")
    expect(page.locator(".palette-item[aria-selected=true]")).to_contain_text("Film test.mkv")
    field.press("Enter")
    expect(page).to_have_url(re.compile(r"#/fichiers\?chemin="))


def test_escape_closes(page):
    if page.device != "ordinateur":
        return
    go_to(page, "fichiers")
    page.locator(".nav-search").click()
    expect(page.locator("dialog.palette")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("dialog.palette")).to_be_hidden()


def test_escape_and_the_close_button_close_it(page):
    """Échap ferme, même avec du texte dans le champ (le champ de recherche ne la garde pas pour se vider), et le
    bouton « Échap » (une croix au doigt) ferme au clic. Pareil pour les fenêtres ordinaires de Jabba."""
    go_to(page, "accueil")
    field = _open(page)
    field.fill("photos")
    if page.device == "ordinateur":
        field.press("Escape")
        expect(page.locator("dialog.palette")).to_be_hidden()
        field = _open(page)
    page.locator("[data-palette-close]").click()
    expect(page.locator("dialog.palette")).to_be_hidden()
    page.evaluate(
        """() => { const d = document.querySelector("#dialog");
           d.querySelector("form").innerHTML = '<input type="search" id="essai">'; d.showModal();
           d.querySelector("#essai").value = "texte"; d.querySelector("#essai").focus(); }"""
    )
    page.keyboard.press("Escape")
    expect(page.locator("#dialog")).to_be_hidden()
