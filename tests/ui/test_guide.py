"""Le Guide : les fiches par catégorie, la recherche, « Me montrer », le bouton « ? » des écrans ;
sur téléphone, la liste puis la fiche seule."""

import re

from playwright.sync_api import expect
from test_screens import go_to


def test_guide_opens_on_a_topic(page):
    go_to(page, "aide")
    expect(page.locator("#content h1").first).to_have_text("Guide")
    if page.device == "ordinateur":
        expect(page.locator(".guide-title")).to_have_text("Jabba en bref")
        expect(page.locator(".guide-link[aria-current=page]")).to_have_text("Jabba en bref")
    else:
        expect(page.locator(".guide-topic")).to_be_hidden()  # la liste seule
    page.locator('.guide-link[data-topic="share"]').click()
    expect(page.locator(".guide-title")).to_have_text("Partager un dossier avec quelqu'un")
    expect(page.locator(".guide-steps li")).to_have_count(4)
    expect(page.locator(".guide-tip")).to_contain_text("Bon à savoir")
    page.locator(".guide-page.next").click()
    expect(page.locator(".guide-title")).to_have_text("Tes fichiers sur tes appareils")
    if page.device != "ordinateur":
        expect(page.locator(".guide-side")).to_be_hidden()
        page.locator(".guide-back").click()
        expect(page.locator(".guide-side")).to_be_visible()


def test_guide_search(page):
    """Tous les mots tapés doivent s'y trouver, sans compter les accents ; Entrée ouvre la première fiche."""
    go_to(page, "aide")
    search = page.locator("#guide-search")
    search.fill("facture")
    visible = page.locator(".guide-link:visible")
    expect(visible.first).to_be_visible()
    assert all("frais" in text.lower() or "papiers" in text.lower() for text in visible.all_inner_texts())
    search.fill("cle usb photos")  # « clé » sans accent
    expect(page.locator('.guide-link[data-topic="photos"]')).to_be_visible()
    search.fill("zzz introuvable")
    expect(page.locator("#guide-none")).to_be_visible()
    expect(page.locator(".guide-cat:visible")).to_have_count(0)
    search.fill("qui reveille disque")
    search.press("Enter")
    expect(page).to_have_url(page.root + "/#/aide?f=disks")
    expect(page.locator("#guide-search")).to_have_value("qui reveille disque")  # la recherche reste


def test_guide_show_me(page):
    """« Me montrer » ouvre l'écran et fait clignoter l'endroit dont parle la fiche."""
    go_to(page, "aide?f=guests")
    page.locator("#guide-show").click()
    expect(page).to_have_url(page.root + "/#/invites")
    expect(page.locator("#active-switch")).to_have_class(re.compile(r"\bguide-flash\b"))


def test_question_button_opens_the_topic(page):
    go_to(page, "fichiers")
    button = page.locator("#content .header .guide-q")
    expect(button).to_have_attribute("aria-label", "Guide : Envoyer et ranger des fichiers")
    button.click()
    expect(page.locator(".guide-title")).to_have_text("Envoyer et ranger des fichiers")
    go_to(page, "corbeille")
    expect(page.locator("#content .header .guide-q")).to_have_count(1)


def test_unreachable_links_to_its_topic(page):
    go_to(page, "aide?f=unreachable")
    expect(page.locator(".guide-title")).to_have_text("Jabba ne s'ouvre pas ou dit « injoignable »")
    expect(page.locator("#guide-show")).to_have_count(0)  # rien à montrer : c'est du dépannage


def test_guide_button_stands_out_on_first_visits(page):
    """Les premières visites d'un écran, le « ? » se montre (« Guide » sur ordinateur, un point sur téléphone) ; il
    redevient discret dès que la fiche est ouverte, ou après trois visites ; rien n'est ajouté au milieu de l'écran."""
    page.evaluate("() => localStorage.removeItem('jabba-guide-vu')")
    go_to(page, "disques")
    button = page.locator("#content .header .guide-q")
    expect(button).to_have_class(re.compile("guide-q-new"))
    if page.device == "ordinateur":
        expect(button).to_contain_text("Guide")
    button.click()
    expect(page).to_have_url(re.compile(r"#/aide\?f="))
    go_to(page, "disques")
    expect(page.locator("#content .header .guide-q")).not_to_have_class(re.compile("guide-q-new"))
    for _ in range(4):  # sans l'ouvrir : discret après trois visites
        go_to(page, "sauvegardes")
        go_to(page, "systeme")
    expect(page.locator("#content .header .guide-q")).not_to_have_class(re.compile("guide-q-new"))
