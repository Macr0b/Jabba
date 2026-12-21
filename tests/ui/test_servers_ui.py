"""Mes serveurs : le nom du serveur et sa couleur sous « Jabba » (ou en haut de Plus sur téléphone), et la liste
des autres serveurs qui se règle dans Réglages › Serveur."""

from playwright.sync_api import expect
from test_screens import go_to


def test_server_name_then_add_another_server(page):
    go_to(page, "reglages?r=serveur")
    card = page.locator("#mes-serveurs")
    expect(card).to_contain_text("Mes serveurs")
    card.locator("input[name=url]").fill("serveur-fablab.exemple.ts.net")
    card.get_by_role("button", name="Ajouter").last.click()
    expect(card).to_contain_text("https://serveur-fablab.exemple.ts.net")
    if page.device == "ordinateur":
        switch = page.locator(".sidebar .server-switch")
    else:
        go_to(page, "plus")
        switch = page.locator("#content .server-switch")
    expect(switch).to_contain_text("serveur-demo")
    switch.click()
    expect(page.locator("dialog[open]")).to_contain_text("serveur-fablab")
    page.locator("dialog[open]").get_by_role("button", name="Fermer").click()
    go_to(page, "reglages?r=serveur")
    page.on("dialog", lambda dialog: dialog.accept())
    card.locator("[data-server-remove]").click()
    page.locator("dialog[open] .btn-primary, dialog[open] .btn-danger").first.click()
    expect(card).to_contain_text("Aucun autre serveur")
