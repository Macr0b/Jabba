"""Les écrans principaux s'affichent et répondent, sur ordinateur et sur téléphone."""

import re
import time
import urllib.parse

from playwright.sync_api import expect
from ui_tools import wait_until


def go_to(page, chemin):
    page.goto(page.root + "/#/" + chemin)
    page.wait_for_timeout(300)


def test_home(page):
    go_to(page, "")
    expect(page.locator("#content h1").first).to_be_visible()


def test_files(page):
    go_to(page, "fichiers?chemin=" + urllib.parse.quote("/Films et séries/Films"))
    expect(page.get_by_text("Film test.mkv")).to_be_visible()


def test_player(page):
    """Le lecteur : vidéo convertie par le serveur, commandes par-dessus l'image, menu, plein écran, ±10 s."""
    go_to(page, "fichiers?chemin=" + urllib.parse.quote("/Films et séries/Films"))
    page.get_by_text("Film test.mkv").click()
    wait_until(
        page,
        "(() => { const v = document.querySelector('#player video'); return v && v.readyState >= 3 && v.currentTime > 0.3; })()",
        timeout=30000,
    )
    commands_seen = page.locator("#player .commands")
    video = page.locator("#player video").bounding_box()
    box = commands_seen.bounding_box()
    assert box["y"] + box["height"] <= video["y"] + video["height"] + 1, "les commandes doivent être sur l'image"
    full_disk = page.locator("#player-fullscreen").bounding_box()
    assert full_disk["x"] > video["x"] + video["width"] * 0.8, "le plein écran doit être en bas à droite"
    page.click("#player-settings")
    expect(page.locator("#player-menu")).to_be_visible()
    page.click("#player-settings")
    expect(page.locator("#player-menu")).to_be_hidden()
    page.click("#player-fullscreen")
    page.wait_for_timeout(400)
    assert page.evaluate("!!document.fullscreenElement || document.querySelector('#player').classList.contains('full')")
    page.click("#player-fullscreen")
    page.wait_for_timeout(400)
    if page.device == "ordinateur":
        before = page.evaluate("+document.querySelector('#player-bar').value")
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(800)
        assert page.evaluate("+document.querySelector('#player-bar').value") >= before + 8
    page.wait_for_timeout(3500)
    assert page.evaluate("document.querySelector('#player').classList.contains('idle')"), (
        "les commandes doivent se cacher pendant la lecture"
    )


def test_system(page):
    go_to(page, "systeme")
    expect(page.locator("#update h2")).to_have_text("Appli Jabba")
    expect(page.locator("#redem")).to_have_count(0)  # les réglages sont dans Réglages
    page.get_by_text("Historique des versions").click()
    expect(page.locator("#versions .version").first.locator(".change-kind").first).to_be_visible()  # par catégorie
    expect(page.locator('#versions .change-kind[data-kind="new"]').first).to_have_text("Nouveau")
    expect(page.locator('#versions .change-kind[data-kind="fixed"]').first).to_have_text("Corrigé")


def test_favorite_tools(page):
    """L'étoile d'une carte de l'Établi met l'outil dans les Favoris, en tuile à un clic ; la retirer l'enlève."""
    go_to(page, "favoris")
    expect(page.locator("#content")).to_contain_text("Pas encore de favori")
    go_to(page, "outils")
    star = page.locator('[data-favorite-tool="jellyfin"]')
    expect(star).to_have_attribute("aria-pressed", "false")
    star.click()
    expect(star).to_have_attribute("aria-pressed", "true")
    expect(star).to_have_attribute("aria-label", "Retirer Jellyfin des favoris")
    go_to(page, "favoris")
    tile = page.locator('#favorites-grid [data-card="jellyfin"]')
    expect(tile).to_contain_text("Jellyfin")
    expect(tile).to_have_attribute("href", "#/ouvrir?outil=jellyfin")
    go_to(page, "outils")
    page.locator('[data-favorite-tool="jellyfin"]').click()
    expect(page.locator('[data-favorite-tool="jellyfin"]')).to_have_attribute("aria-pressed", "false")
    go_to(page, "favoris")
    expect(page.locator("#favorites-grid")).to_have_count(0)


def test_settings_sections(page):
    """Réglages : une rubrique à la fois, gardée dans l'adresse ; chaque carte à sa place."""
    go_to(page, "reglages?r=serveur")
    expect(page.locator("#redem h2")).to_have_text("Redémarrage après une mise à jour")
    expect(page.locator("#redem .badge")).to_be_visible()
    expect(page.locator("#appearance")).to_be_hidden()
    expect(page.locator("#server-tools .tool").first).to_be_visible()
    expect(page.locator("#server-tools [role=switch]")).to_have_count(0)  # pas de curseur sur le système
    page.get_by_role("tab", name="Moi").click()
    expect(page.locator("#appearance")).to_be_visible()
    expect(page).to_have_url(page.root + "/#/reglages?r=moi")
    page.get_by_role("tab", name="Internet").click()
    expect(page.locator("#domain-card")).to_be_visible()


def test_backups(page):
    go_to(page, "sauvegardes")
    expect(page.locator("#content h1").first).to_have_text("Sauvegardes")


def test_nextcloud_accounts_without_nextcloud(page):
    go_to(page, "nuage")
    expect(page.get_by_text("Nextcloud n'est pas allumé")).to_be_visible()


def test_accounts_in_the_menu(page):
    """Les comptes ont leur entrée dans le menu de gauche (ordinateur) et dans Plus (téléphone)."""
    go_to(page, "")
    if page.device == "ordinateur":
        page.locator('.sidebar a[data-page="comptes"]').click()
        expect(page.locator('.sidebar a[data-page="comptes"]')).to_have_attribute("aria-current", "page")
    else:
        go_to(page, "plus")
        page.locator('#content a[href="#/nuage"]').click()
    expect(page).to_have_url(re.compile(r"#/nuage$"))
    go_to(page, "utilisateurs")
    expect(page.locator("#content h1").first).to_have_text("Admins de Jabba")


def test_admins_in_tabs(page):
    """Admins de Jabba : trois onglets ; les boutons des admins vivent sous leur onglet."""
    go_to(page, "utilisateurs")
    tabs = page.locator(".subtabs [role=tab]")
    expect(tabs).to_have_count(3)
    expect(page.locator("#invite")).to_be_visible()
    tabs.nth(2).click()
    expect(page.locator("#devices")).to_be_visible()
    expect(page.locator("#invite")).to_be_hidden()
    tabs.nth(1).click()
    expect(page.get_by_role("heading", name="Qui se connecte")).to_be_visible()
    tabs.nth(0).click()


def test_workbench(page):
    go_to(page, "outils")
    expect(page.locator("#content h1").first).to_have_text("Établi")


SCREENS_ = [
    "accueil",
    "outils",
    "fichiers",
    "disques",
    "invites",
    "nuage",
    "systeme",
    "reglages",
    "favoris",
    "journal",
    "utilisateurs",
    "sauvegardes",
    "corbeille",
    "aide",
    "plus",
]


def test_every_screen_opens_without_error(page):
    """Chaque écran s'affiche (un titre) et aucune erreur JavaScript ne survient (vérifiée à la fin du test)."""
    for ecran in SCREENS_:
        go_to(page, ecran)
        page.wait_for_timeout(400)
        expect(page.locator("#content h1").first).to_be_visible()


def test_tool_usage(page):
    go_to(page, "outils")
    expect(page.locator('[data-usage="nextcloud"]')).to_have_text("Mémoire 610 Mo · processeur 2,4 %")


def test_disk_maintenance(page):
    go_to(page, "disques")
    card = page.locator("#disk-health")
    expect(card).to_contain_text("SSD : TRIM chaque semaine")
    expect(card).to_contain_text("R2-D2 : fragmentation faible")
    expect(card.locator("[data-defragment]")).to_have_count(0)  # rien à défragmenter sous 31


def test_disk_tiles_named(page):
    """Chaque tuile porte le nom de ce qu'elle contient ; le modèle en petit ; démarrage et swap repliés."""
    go_to(page, "disques")
    titles = page.locator("article.disk h2")
    expect(titles).to_have_text(["Disque système", "Disque de données", "R2-D2", "PHOTOS 2019", "Time Machine"])
    system = page.locator("article.disk").first
    expect(system).to_contain_text("Disque interne")
    expect(system).to_contain_text("SSD 128 Go")
    technical = system.locator("details.technical-parts")
    expect(technical).to_contain_text("Partitions techniques (1)")
    expect(technical.locator(".section-part")).to_be_hidden()  # replié par défaut


def test_antivirus_offered_in_the_workbench(page):
    go_to(page, "outils")
    offer = page.locator("#antivirus-offer")
    expect(offer).to_contain_text("Antivirus")
    expect(offer).to_contain_text("mis à l'écart, jamais supprimé")
    expect(offer.locator("#install-antivirus")).to_have_text("Ajouter")


def test_domain_access_in_settings(page):
    """On saisit son domaine, Jabba met Caddy en place et montre les étapes ; on peut refermer."""
    go_to(page, "reglages?r=internet")
    card = page.locator("#domain-card")
    expect(card).to_contain_text("Jabba reste privé")
    card.locator("#domain-name").fill("exemple.fr")
    card.locator("#domain-enable").click()
    expect(card).to_contain_text("En ligne")
    expect(card.get_by_role("link", name="https://cloud.exemple.fr")).to_have_attribute(
        "href", "https://cloud.exemple.fr"
    )
    expect(card).to_contain_text("port externe 443, TCP, vers 192.168.1.20, port 8443")
    # DNS réglé par Jabba : Cloudflare d'abord (un jeton limité au domaine), OVH replié en dessous.
    expect(card.get_by_role("link", name="Créer le jeton chez Cloudflare")).to_have_attribute(
        "href", "https://dash.cloudflare.com/profile/api-tokens"
    )
    expect(card).to_contain_text("Zone spécifique → exemple.fr")
    expect(card.locator("#cf-token")).to_have_attribute("type", "password")
    card.locator("#cf-token").fill("court")
    card.locator("#cf-save").click()
    expect(page.get_by_text("recopie-le en entier")).to_be_visible()  # refusé avant d'appeler Cloudflare
    card.get_by_text("Domaine chez OVH ?").click()
    link = card.get_by_role("link", name="Créer la clé chez OVH")
    expect(link).to_have_attribute(
        "href", re.compile(r"^https://eu\.api\.ovh\.com/createToken/\?GET=%2Fdomain%2Fzone%2Fexemple\.fr%2F%2A")
    )
    expect(card.locator("#ovh-as")).to_have_attribute("type", "password")
    card.locator("#ovh-ak").fill("court")
    card.locator("#ovh-save").click()
    expect(page.get_by_text("recopie-les en entier")).to_be_visible()  # refusé avant d'appeler OVH
    card.locator("#domain-remove").click()
    page.locator("dialog[open]").get_by_role("button", name="Fermer l'accès").click()
    expect(card.locator("#domain-enable")).to_be_visible()


def test_tools_to_enable_and_memory(page):
    """« Ajouter un outil » : rangés par usage, un bouton « Ajouter » et la mémoire qu'ils prendraient."""
    go_to(page, "outils")
    expect(page.locator("#workbench-memory")).to_contain_text("Mémoire du serveur")
    expect(page.locator("#workbench-memory")).to_contain_text("Libre")
    bar = page.locator("#workbench-memory .memory-bar")
    expect(bar).to_have_attribute("role", "img")
    widths = [bar.locator(part).evaluate("e => parseFloat(e.style.width)") for part in (".tools-part", ".system-part")]
    assert 0 < sum(widths) <= 100  # la barre se remplit selon la mémoire utilisée
    for outil in (  # Vaultwarden : déjà installé dans la démo
        "immich",
        "time-machine",
    ):
        expect(page.locator(f'#add-tools [data-enable="{outil}"]')).to_have_text("Ajouter")
    expect(page.locator('#add-tools [data-enable="veille"]')).to_have_text("Ajouter")  # fait partie de Jabba
    expect(page.locator("#add-tools [role=switch]")).to_have_count(0)  # installer n'est pas un curseur
    group_list = page.locator("#add-tools .group-title")
    expect(group_list).to_have_text(
        ["Fichiers et souvenirs", "Films et séries", "Atelier et maison", "Sécurité", "Sauvegarde", "Veille"]
    )
    for retired in ("homebox", "paperless", "changedetection"):  # Jabba le fait lui-même : plus proposé
        expect(page.locator(f'#add-tools [data-enable="{retired}"]')).to_have_count(0)
    expect(page.locator('#add-tools [data-enable="nextcloud"]')).to_have_count(0)  # déjà installé (démo)
    immich = page.locator('[data-offer="immich"]')
    expect(immich).to_contain_text("Prend environ 3,0 Go de mémoire")
    expect(page.locator("#add-tools #antivirus-offer")).to_be_visible()  # rangé dans « Sécurité »
    expect(page.locator('#add-tools input[type="password"]')).to_have_count(0)  # rien à taper
    # Mes outils : le curseur met en pause, et dit ce qu'il fait.
    jellyfin = page.locator('#workbench-grid [data-toggle="jellyfin"]')
    expect(jellyfin).to_have_attribute("aria-label", "Mettre Jellyfin en pause")
    expect(page.locator('#workbench-grid [data-card="jellyfin"]')).to_contain_text("En marche")
    expect(page.get_by_role("link", name="Réglages").last).to_have_attribute("href", "#/reglages?r=serveur")


def test_workshop_log(page):
    """Activée dans l'Établi : on ajoute une machine, on note une intervention, on fait un entretien."""
    import uuid

    machine = "Laser " + uuid.uuid4().hex[:6]  # la démo garde ses données d'un essai à l'autre
    go_to(page, "outils")
    card = page.locator('[data-card="atelier"]')
    page.locator('[data-enable="atelier"], [data-card="atelier"]').first.wait_for()
    if page.locator('[data-enable="atelier"]').count():
        page.locator('[data-enable="atelier"]').click()  # « Ajouter », dans « Ajouter un outil »
    expect(card).to_be_visible()
    card.get_by_role("link", name="Ouvrir").click()
    expect(page.locator(".workshop-tabs [aria-current=page]")).to_have_text("Mes outils")  # l'arrivée
    page.locator(".workshop-tabs").get_by_role("link", name="Machines").click()
    page.get_by_role("button", name="Ajouter une machine").click()
    page.locator("#machine-form input[name=name]").fill(machine)
    page.locator("#machine-form input[name=model]").fill("Speedy 360")
    page.locator("#machine-form").get_by_role("button", name="Ajouter").click()
    expect(page.locator("h1")).to_have_text(machine)
    page.locator("#entry-form input[name=title]").fill("Lentille nettoyée")
    page.locator("#entry-form").get_by_role("button", name="Noter").click()
    expect(page.locator(".workshop-entry")).to_contain_text("Lentille nettoyée")
    identifiant = page.locator(".workshop-entry", has_text="Lentille nettoyée").get_attribute("data-entry")
    note = page.locator(f'.workshop-entry[data-entry="{identifiant}"]')
    note.get_by_role("button", name="Modifier").click()  # corrigée sur place, sans fenêtre par-dessus
    note.locator("input[name=title]").fill("Lentille nettoyée à l'alcool")
    note.locator("input[name=parts]").fill("Coton-tige")
    note.get_by_role("button", name="Enregistrer").click()
    fixed_entry = page.locator(".workshop-entry", has_text="Lentille nettoyée à l'alcool")
    expect(fixed_entry).to_contain_text("Coton-tige")
    expect(fixed_entry).to_contain_text("modifiée")
    note.get_by_role("button", name="Modifier").click()
    note.get_by_role("button", name="Annuler").click()
    expect(page.locator(".workshop-entry form")).to_have_count(0)
    page.locator("#reminder-form input[name=title]").fill("Vider le bac à déchets")
    page.locator("#reminder-form").get_by_role("button", name="Ajouter le rappel").click()
    page.get_by_role("button", name="Fait aujourd'hui").click()
    expect(page.locator(".workshop-entry").first).to_contain_text("Vider le bac à déchets")
    page.locator("#history-bar .history-back").click()
    expect(page.locator(".workshop-machine", has_text=machine)).to_contain_text("Speedy 360")
    go_to(page, "outils")  # l'étoile la met dans les Favoris, comme les autres outils
    page.get_by_role("button", name="Ajouter Atelier aux favoris").click()
    go_to(page, "favoris")
    page.locator('.tool-tile[data-card="atelier"]').click()
    expect(page.locator(".tool-row", has_text=machine)).to_contain_text("Machine")  # Mes outils, avec son état
    go_to(page, "outils")
    page.get_by_role("button", name="Retirer Atelier des favoris").click()
    # désinstallée par le menu « ••• », elle garde tout ; rallumée, elle le retrouve
    page.locator('[data-menu="atelier"]').click()
    page.get_by_role("menuitem", name="Désinstaller").click()
    page.locator("dialog[open]").get_by_role("button", name="Désinstaller").click()
    expect(page.locator('[data-enable="atelier"]')).to_have_text("Ajouter")
    page.locator('[data-enable="atelier"]').click()
    page.locator('[data-card="atelier"]').get_by_role("link", name="Ouvrir").click()
    expect(page.locator(".tool-row", has_text=machine)).to_be_visible()


def test_workshop_stock_and_loans(page):
    """Onglet Stock : catégorie, article avec seuil, − d'un geste, fournisseur avec lien ; onglet Prêts."""
    import uuid

    suffix = uuid.uuid4().hex[:6]  # la démo garde ses données d'un essai à l'autre
    go_to(page, "outils")
    page.locator('[data-enable="atelier"], [data-card="atelier"]').first.wait_for()
    if page.locator('[data-enable="atelier"]').count():
        page.locator('[data-enable="atelier"]').click()
    page.locator('[data-card="atelier"]').get_by_role("link", name="Ouvrir").click()
    page.locator(".workshop-tabs").get_by_role("link", name="Stock").click()
    page.get_by_role("button", name="Catégories").click()
    page.locator("#categories-form input[name=name]").fill("Fraises " + suffix)
    page.locator("#categories-form").get_by_role("button", name="Ajouter").click()
    expect(page.locator("#categories-panel")).to_contain_text("Fraises " + suffix)  # le panneau reste ouvert
    expect(page.locator("#categories-form [data-parent-field]")).to_be_hidden()  # grande catégorie : pas de « Dans »
    page.get_by_role("button", name="Ajouter dans Fraises " + suffix).click()  # « + » : le niveau du dessous, dedans
    expect(page.locator("#categories-form select[name=level]")).to_have_value("2")
    expect(page.locator("#categories-form select[name=parent] option:checked")).to_have_text("Fraises " + suffix)
    page.locator("#categories-form input[name=name]").fill("Carbure " + suffix)
    page.locator("#categories-form").get_by_role("button", name="Ajouter").click()
    expect(page.locator("#categories-panel")).to_contain_text("Carbure " + suffix)
    page.get_by_role("button", name="Emplacements").click()
    expect(page.locator("#categories-panel")).to_be_hidden()  # un seul panneau ouvert à la fois
    page.locator("#places-form input[name=name]").fill("Bac " + suffix)
    page.locator("#places-form").get_by_role("button", name="Ajouter").click()
    expect(page.locator("#places-panel")).to_contain_text("Bac " + suffix)
    page.get_by_role("button", name="Ajouter un article").click()
    form = page.locator("#item-form")
    form.locator("select[name=place]").select_option(label="Bac " + suffix)
    form.locator("input[name=name]").fill("Fraise 6 mm " + suffix)
    form.get_by_label("C'est un outil").check()
    form.locator("select[name=category]").select_option(label="Fraises " + suffix)
    form.locator("input[name=quantity]").fill("3")
    form.locator("input[name=threshold]").fill("2")
    form.get_by_role("button", name="Ajouter").click()
    row = page.locator(".stock-row", has_text="Fraise 6 mm " + suffix)
    expect(page.locator(".stock-group", has=row).locator("h2")).to_have_text("Fraises " + suffix)
    row.get_by_role("button", name="Un de moins").click()
    expect(row.locator(".stock-count")).to_have_text("2 pièces")
    page.locator(".stock-chips").get_by_role("button", name="Fraises " + suffix).click()  # sa grande catégorie seule
    expect(page.locator(".stock-group:visible h2")).to_have_text(["Fraises " + suffix])
    page.locator(".stock-chips").get_by_role("button", name="Tout").click()
    page.locator("#stock-search").fill(suffix)
    expect(page.locator(".stock-row:visible")).to_have_count(1)
    row.get_by_role("link").click()
    expect(page.locator("h1")).to_have_text("Fraise 6 mm " + suffix)
    expect(page.locator(".stock-big")).to_contain_text("À racheter")
    page.get_by_role("button", name="Ajouter un fournisseur").click()
    supplier = page.locator("[data-supplier]").last
    supplier.locator("[data-key=name]").fill("Fraisesonline")
    supplier.locator("[data-key=url]").fill("https://exemple.fr/fraise-6")
    supplier.locator("[data-key=price]").fill("12,90 €")
    page.locator("#edit-item").get_by_role("button", name="Enregistrer").click()
    link = page.locator(".supplier-links a")
    expect(link).to_have_attribute("href", "https://exemple.fr/fraise-6")
    expect(page.locator(".supplier-links")).to_contain_text("12,90 €")
    page.locator("#edit-item input[name=tags]").fill("Usure")
    page.get_by_role("button", name="Ajouter un champ").click()
    page.locator("[data-custom] [data-key=label]").fill("Notice")
    page.locator("[data-custom] [data-key=value]").fill("https://exemple.fr/notice.pdf")
    page.get_by_role("button", name="Ajouter un entretien").click()
    page.locator("[data-task] [data-key=title]").fill("Affûter")
    page.locator("#edit-item").get_by_role("button", name="Enregistrer").click()
    expect(page.locator(".custom-fields a")).to_have_attribute("href", "https://exemple.fr/notice.pdf")
    expect(page.locator(".subtitle .badge", has_text="Usure")).to_be_visible()
    page.locator("li", has_text="Affûter").get_by_role("button", name="Fait").click()
    expect(page.locator("li", has_text="Affûter")).not_to_contain_text("À faire")
    expect(page.locator(".subtitle")).to_contain_text("#")  # numéro d'inventaire
    page.locator(".subtitle").get_by_role("link", name="Bac " + suffix).click()  # la page de l'emplacement
    expect(page.locator("h1")).to_have_text("Bac " + suffix)
    expect(page.locator(".setting-row")).to_contain_text("Fraise 6 mm " + suffix)
    page.locator("#history-bar .history-back").click()  # retour à la fiche de la fraise
    expect(page.locator("h1")).to_contain_text("Fraise 6 mm " + suffix)
    page.locator("#history-bar .history-back").click()
    page.locator(".workshop-tabs").get_by_role("link", name="Inventaire").click()
    expect(page.locator(".inventory-big").first).not_to_have_text("0")
    expect(page.get_by_role("link", name="Exporter (CSV)")).to_have_attribute("href", "/api/workshop/stock/export.csv")
    page.locator(".workshop-tabs").get_by_role("link", name="Prêts").click()
    loans = page.locator("#loan-form")
    loans.locator("input[name=thing]").fill("Serre-joints " + suffix)
    loans.locator("input[name=who]").fill("Paul")
    loans.get_by_role("button", name="Noter le prêt").click()
    loan = page.locator(".setting-row", has_text="Serre-joints " + suffix)
    expect(loan).to_contain_text("Prêté à Paul")
    loan.get_by_role("button", name="Rendu").click()
    expect(page.locator("details", has_text="Rendus")).to_be_visible()
    page.locator(".workshop-tabs").get_by_role("link", name="Mes outils").click()  # prêter d'un geste, depuis l'outil
    tool = page.locator(".tool-row", has_text="Fraise 6 mm " + suffix)
    expect(tool.locator(".badge")).to_have_text("Prêt à servir")
    tool.get_by_role("button", name="Prêter").click()
    tool.locator("input[name=who]").fill("Léa")
    tool.locator("form").get_by_role("button", name="Prêter").click()
    expect(tool.locator(".badge")).to_have_text("Prêté")
    expect(tool).to_contain_text("Prêté à Léa")
    page.locator(".tool-counter", has_text="Prêté").click()  # le compteur filtre la liste
    expect(page.locator(".tool-row:visible .badge")).not_to_contain_text(["Prêt à servir"])
    tool.get_by_role("button", name="Rendu").click()
    expect(tool).to_be_hidden()  # rendu : il quitte la liste « Prêté »
    page.locator(".tool-counter", has_text="Tous").click()
    expect(tool.locator(".badge")).to_have_text("Prêt à servir")
    tool.get_by_label("État de Fraise 6 mm " + suffix).select_option(label="À réparer")
    expect(tool.locator(".badge")).to_have_text("À réparer")


def test_video_library_first_steps(page):
    """La vidéothèque s'active dans l'Établi ; sans dossier, elle propose de les choisir."""
    go_to(page, "outils")
    page.locator('[data-enable="videotheque"], [data-card="videotheque"]').first.wait_for()
    if page.locator('[data-enable="videotheque"]').count():
        page.locator('[data-enable="videotheque"]').click()
    page.locator('[data-card="videotheque"]').get_by_role("link", name="Ouvrir").click()
    folders = page.locator("#video-folders")
    expect(folders.get_by_role("button", name="Ajouter un dossier de films")).to_be_visible()
    # Sans dossier, rien à synchroniser : le bouton n'apparaît qu'avec le premier dossier.
    expect(page.get_by_role("button", name="Synchroniser")).to_have_count(0)


def test_shopping_list(page):
    """Courses : plusieurs articles d'un coup, toucher pour barrer, vider le caddie, puis le retrouver en « Récents »."""
    import uuid

    suffix = uuid.uuid4().hex[:5]  # la démo garde ses données d'un essai à l'autre
    go_to(page, "outils")
    page.locator('[data-enable="courses"], [data-card="courses"]').first.wait_for()
    if page.locator('[data-enable="courses"]').count():
        page.locator('[data-enable="courses"]').click()
    page.locator('[data-card="courses"]').get_by_role("link", name="Ouvrir").click()
    form = page.locator("#shop-add")
    form.locator("input[name=name]").fill(f"lait {suffix}, pain {suffix}")
    form.locator("input[name=store]").fill("Marché " + suffix)
    form.get_by_role("button", name="Ajouter").click()
    group = page.locator(".shop-group", has_text="Marché " + suffix)
    expect(group.locator(".shop-line")).to_have_count(2)
    page.get_by_role("button", name=f"Barrer lait {suffix}").click()
    cart = page.locator(".shop-cart")
    expect(cart).to_contain_text(f"lait {suffix}")
    page.get_by_role("button", name=f"pain {suffix} dans les habituels").click()
    expect(page.get_by_role("button", name=f"pain {suffix} : plus dans les habituels")).to_be_visible()
    cart.get_by_role("button", name="Vider le caddie").click()
    expect(page.locator(".shop-cart")).to_have_count(0)
    page.locator(".shop-chips").get_by_role("button", name=f"+ lait {suffix}").click()  # récent : un toucher
    expect(group.locator(".shop-line", has_text=f"lait {suffix}")).to_be_visible()  # dans son magasin d'avant
    for name in (f"lait {suffix}", f"pain {suffix}"):
        page.get_by_role("button", name=f"Retirer {name}").click()
        expect(page.get_by_role("button", name=f"Retirer {name}")).to_have_count(0)


def test_chores(page):
    """Tâches : en ajouter une, « Fait » vide la jauge et note qui ; annuler ; « À moi » filtre."""
    import uuid

    name = "Arroser " + uuid.uuid4().hex[:5]  # la démo garde ses données d'un essai à l'autre
    go_to(page, "outils")
    page.locator('[data-enable="taches"], [data-card="taches"]').first.wait_for()
    if page.locator('[data-enable="taches"]').count():
        page.locator('[data-enable="taches"]').click()
    page.locator('[data-card="taches"]').get_by_role("link", name="Ouvrir").click()
    page.get_by_role("button", name="Ajouter une tâche").click()
    form = page.locator("#chore-new form")
    form.locator("input[name=name]").fill(name)
    form.locator("input[name=zone]").fill("Extérieur")
    form.locator("input[name=every_days]").fill("4")
    form.get_by_role("button", name="Ajouter").click()
    row = page.locator(".chore", has_text=name)
    expect(row.locator(".badge")).to_have_text("Aujourd'hui")
    row.get_by_role("button", name="Fait").click()
    expect(row.locator(".badge")).to_have_text("Dans 4 j")
    expect(row).to_contain_text("Fait par serveur-demo")
    row.get_by_role("button", name=f"Annuler le dernier « fait » de {name}").click()
    expect(row.locator(".badge")).to_have_text("Aujourd'hui")
    page.locator(".stock-chips").get_by_role("button", name="À moi").click()  # « quelqu'un » : c'est à moi aussi
    expect(row).to_be_visible()
    row.get_by_role("button", name=f"Modifier {name}").click()
    row.get_by_role("button", name="Supprimer").click()
    page.locator("dialog[open]").get_by_role("button", name="Supprimer").click()
    expect(page.locator(".chore", has_text=name)).to_have_count(0)


def test_custom_tool(page):
    """« Un outil à toi » : refusé s'il donne la main sur le serveur ; sinon vérifié puis installé."""
    go_to(page, "outils")
    page.locator(".custom-tool summary").click()
    form = page.locator("#custom-tool-form")
    form.locator("input[name=name]").fill("essai-perso")
    form.locator("textarea[name=compose]").fill("services:\n  a:\n    image: x\n    privileged: true\n")
    form.get_by_role("button", name="Vérifier et installer").click()
    expect(page.locator(".toast").last).to_contain_text("sécurité")
    form.locator("textarea[name=compose]").fill("services:\n  a:\n    image: x\n")
    form.get_by_role("button", name="Vérifier et installer").click()
    expect(page.locator(".toast").last).to_contain_text("Outil installé")


def test_papers_first_steps(page):
    """Papiers : ajouté dans l'Établi, il demande d'abord où ranger (un clic pour « Mes dossiers › Papiers »)."""
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    page.locator('[data-card="papiers"]').get_by_role("link", name="Ouvrir").click()
    expect(page.get_by_role("heading", name="Où ranger tes papiers ?")).to_be_visible()
    expect(page.get_by_role("button", name="Utiliser « Mes dossiers › Papiers »")).to_be_visible()
    # Pas encore de dossier : ni dépôt ni réglages, seulement le choix du dossier.
    expect(page.get_by_role("button", name="Réglages")).to_have_count(0)
    expect(page.get_by_text("Déposer des papiers")).to_have_count(0)
    # Un onglet de frais ouvert trop tôt (lien gardé) mène au même choix, pas à une erreur.
    for tab in ("frais", "km"):
        page.goto(page.root + "/#/papiers?onglet=" + tab)
        expect(page.get_by_role("heading", name="Où ranger tes papiers ?")).to_be_visible()
        expect(page.get_by_role("heading", name="Oups")).to_have_count(0)


def test_back_forward_and_scroll(page):
    """Comme une appli : un nouvel écran s'ouvre en haut ; « ‹ Établi » ramène à l'endroit où on était ;
    après un retour, « › » repart en avant."""
    go_to(page, "outils")
    page.locator("#content h1").first.wait_for()
    expect(page.locator("#history-bar")).to_be_hidden()  # un onglet : point de départ
    page.evaluate("window.scrollTo(0, 300)")
    left = page.evaluate("window.scrollY")
    page.evaluate("location.hash = '#/aide?sujet=inconnu'")
    bar = page.locator("#history-bar")
    expect(bar.get_by_role("link", name="Retour : Établi")).to_be_visible()
    assert page.evaluate("window.scrollY") == 0
    bar.get_by_role("link", name="Retour : Établi").click()
    expect(page).to_have_url(page.root + "/#/outils")
    page.wait_for_timeout(1000)
    assert abs(page.evaluate("window.scrollY") - left) < 5
    page.evaluate("location.hash = '#/aide?sujet=un'")
    expect(bar).to_be_visible()
    page.evaluate("location.hash = '#/aide?sujet=deux'")
    expect(bar.locator(".history-back")).to_be_visible()
    page.go_back()
    bar.locator(".history-forward").click()
    expect(page).to_have_url(page.root + "/#/aide?sujet=deux")


def test_page_watch_add_open_remove(page):
    """Veille des pages : ajoutée dans l'Établi, une page collée, sa fiche (retour « ‹ »), puis supprimée."""
    go_to(page, "outils")
    page.locator('[data-enable="veille"], [data-card="veille"]').first.wait_for()
    if page.locator('[data-enable="veille"]').count():
        page.locator('[data-enable="veille"]').click()
    expect(page.locator('[data-card="veille"]').get_by_role("link", name="Ouvrir")).to_be_visible()
    page.evaluate("location.hash = '#/veille'")
    form = page.locator('[data-watch-form=""]')
    form.get_by_label("Adresse de la page").fill("https://exemple.invalid/annonce")
    form.get_by_label("Nom (facultatif)").fill("Annonce établi")
    form.get_by_label("Que surveiller").select_option("online")
    form.get_by_role("button", name="Surveiller cette page").click()
    card = page.locator(".watch-card", has_text="Annonce établi")
    expect(card).to_be_visible()
    card.locator(".watch-name").click()
    expect(page.locator("h1")).to_have_text("Annonce établi")
    expect(page.locator("#history-bar .history-back")).to_contain_text("Veille des pages")
    page.get_by_role("button", name="Supprimer Annonce établi").click()
    page.get_by_role("dialog").get_by_role("button", name="Supprimer").click()
    expect(page.locator(".watch-card")).to_have_count(0)


def test_papers_fields_and_rules(page):
    """Papiers, Réglages : un champ date qui prévient avant, puis une règle qui le remplit."""
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    expect(page.locator('[data-card="papiers"]').get_by_role("link", name="Ouvrir")).to_be_visible()
    page.evaluate(
        """async () => (await import("/static/js/core/api.js")).api("/api/papers/root",
            { method: "PUT", json: { path: "/Films et séries/Papiers" } })"""
    )
    go_to(page, "papiers")
    page.get_by_role("button", name="Réglages").click()
    form = page.locator("#field-add")
    form.get_by_label("Nom du champ").fill("Fin de garantie")
    form.get_by_label("Type du champ").select_option("date")
    form.get_by_label("Prévenir combien de jours avant").fill("30")
    form.get_by_role("button", name="Ajouter").click()
    expect(page.get_by_text("Date · prévenir 30 j avant")).to_be_visible()
    page.locator("summary", has_text="Ajouter une règle").click()
    rule = page.locator('[data-rule-form=""]')
    rule.get_by_label("Nom de la règle").fill("Achats Darty")
    rule.get_by_label("et son texte contient").fill("darty")
    rule.get_by_label("Fin de garantie").fill("2028-01-01")
    rule.get_by_role("button", name="Ajouter la règle").click()
    expect(page.locator('[data-list-entry^="rules/"]')).to_contain_text("Achats Darty")
    # Rangement par modèle, page intercalaire, et « Tout exporter », dans les mêmes réglages.
    page.locator("[data-template]", has_text="{annee}/{expediteur}/{titre}").click()
    expect(page.get_by_label("Modèle de rangement")).to_have_value("{annee}/{expediteur}/{titre}")
    page.get_by_role("button", name="Enregistrer et tout ranger").click()
    expect(page.get_by_label("Modèle de rangement")).to_have_value("{annee}/{expediteur}/{titre}")
    expect(page.get_by_role("link", name="Page intercalaire à imprimer")).to_have_attribute(
        "href", "/api/papers/separator"
    )
    expect(page.get_by_role("link", name="Télécharger le .zip")).to_have_attribute("href", "/api/papers/export")


def test_fill_and_sign_a_paper(page, tmp_path):
    """Remplir et signer : du texte, une coche, la signature dessinée au doigt, puis la copie signée."""
    from PIL import Image, ImageDraw

    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    expect(page.locator('[data-card="papiers"]').get_by_role("link", name="Ouvrir")).to_be_visible()
    page.evaluate(
        """async () => (await import("/static/js/core/api.js")).api("/api/papers/root",
            { method: "PUT", json: { path: "/Films et séries/Papiers" } })"""
    )
    page.evaluate(
        """async () => (await import("/static/js/core/api.js")).api("/api/papers/signature",
            { method: "PUT", json: { signature: null } })"""
    )  # pas de signature gardée d'un autre test : on la dessine
    sheet = Image.new("RGB", (1240, 1754), "white")
    name = f"contrat-{page.viewport_size['width']}"  # chaque appareil le sien : le serveur de test est partagé
    ImageDraw.Draw(sheet).text((100, 100), f"CONTRAT A SIGNER {name}", fill="black", font_size=60)
    pdf = tmp_path / f"{name}.pdf"
    sheet.save(pdf, "PDF", resolution=150)
    go_to(page, "papiers")
    page.locator("#papers-files").set_input_files(str(pdf))
    page.locator(".paper-card", has_text=name).first.click()
    # « Ouvrir » : dans la visionneuse de Jabba, avec « Fermer » (une appli installée n'a pas de bouton retour)
    page.get_by_role("link", name="Ouvrir", exact=True).click()
    viewer = page.locator("#viewer")
    expect(viewer.locator("iframe")).to_have_attribute("src", re.compile(r"/api/papers/.+/file$"))
    headers = page.evaluate(
        """async (src) => { const r = await fetch(src); return [r.headers.get("x-frame-options"),
            r.headers.get("content-security-policy")]; }""",
        viewer.locator("iframe").get_attribute("src"),
    )
    assert headers == ["SAMEORIGIN", "frame-ancestors 'self'"]  # montrable dans Jabba, jamais ailleurs
    expect(viewer.get_by_role("link", name="Ouvrir à part ↗")).to_have_attribute("target", "_blank")
    viewer.get_by_role("button", name="✕ Fermer").click()
    expect(viewer).to_be_hidden()
    page.get_by_role("link", name="✍️ Remplir et signer").click(timeout=60000)
    expect(page.get_by_role("heading", name="Remplir et signer")).to_be_visible()
    sheet_box = page.locator(".sign-page").first
    expect(sheet_box.locator("img")).to_have_js_property("complete", True)
    box = sheet_box.bounding_box()

    def touch(x, y):  # un toucher sur la page, à cet endroit (en fraction)
        sheet_box.click(position={"x": box["width"] * x, "y": box["height"] * y})

    touch(0.1, 0.3)
    page.locator(".sign-text").fill("Lu et approuvé")
    page.get_by_role("button", name="✍️ Signature").click()
    touch(0.5, 0.35)  # lâche le texte
    touch(0.5, 0.4)
    pad = page.locator("#dialog canvas")
    pad_box = pad.bounding_box()
    page.mouse.move(pad_box["x"] + 30, pad_box["y"] + pad_box["height"] * 0.7)
    page.mouse.down()
    for step in range(1, 12):
        page.mouse.move(pad_box["x"] + 30 + step * 20, pad_box["y"] + pad_box["height"] * (0.3 + 0.4 * (step % 2)))
    page.mouse.up()
    page.get_by_role("button", name="Utiliser cette signature").click()
    expect(page.locator(".sign-item svg")).to_have_count(1)
    expect(page.locator(".sign-text")).to_have_value("Lu et approuvé")
    page.get_by_role("button", name="Enregistrer une copie signée").click()
    expect(page.locator("h1")).to_have_text(f"{name} (signé)", timeout=30000)
    # Qui le voit : « Moi seulement », puis de nouveau tout le monde
    expect(page.locator("#paper-visible")).to_contain_text("Tous ceux qui ont Papiers")
    page.locator("#paper-visible").click()
    page.locator("#dialog").get_by_label("Moi seulement").check()
    page.locator("#dialog").get_by_role("button", name="Enregistrer").click()
    expect(page.locator("#paper-visible")).to_contain_text("Moi seulement")
    page.locator("#paper-visible").click()
    page.locator("#dialog").get_by_label("Tous ceux qui ont Papiers").check()
    page.locator("#dialog").get_by_role("button", name="Enregistrer").click()
    expect(page.locator("#paper-visible")).to_contain_text("Tous ceux qui ont Papiers")


def test_fill_a_pdf_form(page, tmp_path):
    """Un formulaire PDF : ses cases arrivent prêtes (taper dans la case de texte, cocher d'un toucher)."""
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    page.evaluate(
        """async () => (await import("/static/js/core/api.js")).api("/api/papers/root",
            { method: "PUT", json: { path: "/Films et séries/Papiers" } })"""
    )
    name = f"formulaire-{page.viewport_size['width']}"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R 5 0 R] >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Annots [4 0 R 5 0 R] >>",
        b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (nom) /Rect [100 650 300 670] /P 3 0 R >>",
        b"<< /Type /Annot /Subtype /Widget /FT /Btn /T (accord) /Rect [100 600 112 612] /P 3 0 R >>",
    ]
    data = b"%PDF-1.5\n%" + name.encode() + b"\n"
    for number, body in enumerate(objects, 1):
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    pdf = tmp_path / f"{name}.pdf"
    pdf.write_bytes(data + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n")
    go_to(page, "papiers")
    page.locator("#papers-files").set_input_files(str(pdf))
    page.locator(".paper-card", has_text=name).first.click()
    # « Ouvrir » : dans la visionneuse de Jabba, avec « Fermer » (une appli installée n'a pas de bouton retour)
    page.get_by_role("link", name="Ouvrir", exact=True).click()
    viewer = page.locator("#viewer")
    expect(viewer.locator("iframe")).to_have_attribute("src", re.compile(r"/api/papers/.+/file$"))
    headers = page.evaluate(
        """async (src) => { const r = await fetch(src); return [r.headers.get("x-frame-options"),
            r.headers.get("content-security-policy")]; }""",
        viewer.locator("iframe").get_attribute("src"),
    )
    assert headers == ["SAMEORIGIN", "frame-ancestors 'self'"]  # montrable dans Jabba, jamais ailleurs
    expect(viewer.get_by_role("link", name="Ouvrir à part ↗")).to_have_attribute("target", "_blank")
    viewer.get_by_role("button", name="✕ Fermer").click()
    expect(viewer).to_be_hidden()
    page.get_by_role("link", name="✍️ Remplir et signer").click(timeout=60000)
    expect(page.locator(".sign-field")).to_have_count(2)
    page.get_by_label("nom").fill("Camille Martin")
    page.get_by_role("checkbox", name="accord").click()
    expect(page.get_by_role("checkbox", name="accord")).to_have_attribute("aria-checked", "true")
    page.get_by_role("button", name="Enregistrer une copie signée").click()
    expect(page.locator("h1")).to_have_text(f"{name} (signé)", timeout=30000)


def test_papers_file_into_a_new_folder(page, tmp_path):
    """« Ranger dans… » : sur la fiche, créer « Admin › Comptabilité » sur le moment et y ranger le papier."""
    from PIL import Image

    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    expect(page.locator('[data-card="papiers"]').get_by_role("link", name="Ouvrir")).to_be_visible()
    page.evaluate(
        """async () => (await import("/static/js/core/api.js")).api("/api/papers/root",
            { method: "PUT", json: { path: "/Films et séries/Papiers" } })"""
    )
    photo = tmp_path / "facture.jpg"
    Image.new("RGB", (600, 800), "white").save(photo)
    go_to(page, "papiers")
    page.locator("#papers-files").set_input_files(str(photo))
    page.locator(".paper-card", has_text="facture").first.click()
    page.locator("#paper-folder").click()
    dialog = page.locator("#dialog")
    dialog.get_by_role("button", name="＋ Nouveau dossier ici").click()
    dialog.get_by_label("Nom du nouveau dossier").fill("Admin")
    dialog.get_by_role("button", name="Créer").click()
    expect(dialog.locator(".chosen-path")).to_contain_text("Papiers › Admin")  # on entre dans le dossier créé
    dialog.get_by_role("button", name="＋ Nouveau dossier ici").click()
    dialog.get_by_label("Nom du nouveau dossier").fill("Comptabilité")
    dialog.get_by_role("button", name="Créer").click()
    expect(dialog.locator(".chosen-path")).to_contain_text("Admin › Comptabilité")
    dialog.locator(".folder-row", has_text="Dossier parent").click()  # on remonte, on redescend
    dialog.locator("[data-open='Admin/Comptabilité'].folder-row").click()
    dialog.get_by_role("button", name="Ranger dans Comptabilité").click()
    expect(page.locator("#paper-folder")).to_contain_text("Admin › Comptabilité")
    expect(page.locator("code")).to_contain_text("Papiers/Admin/Comptabilité/facture.jpg")


def test_scanner_live_camera_and_card_mode(page):
    """Numériser avec la caméra dans Jabba : elle s'ouvre, « Prendre » ajoute une page, « Terminé » la
    referme ; le mode Carte se choisit d'un toucher."""
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    expect(page.locator('[data-card="papiers"]').get_by_role("link", name="Ouvrir")).to_be_visible()
    go_to(page, "papiers?numeriser")
    page.get_by_role("button", name="📷 Scanner (capture automatique)").click()
    camera = page.get_by_role("dialog", name="Appareil photo")
    expect(camera).to_be_visible()
    camera.get_by_role("button", name="Auto").click()  # la mire bouge : on déclenche à la main
    expect(camera.get_by_role("button", name="Auto")).to_have_attribute("aria-pressed", "false")
    camera.get_by_role("button", name="Prendre").click()
    expect(camera.locator(".scan-hint")).to_contain_text("Page 1 prise")
    camera.get_by_role("button", name="Terminé").click()
    expect(camera).to_have_count(0)
    expect(page.locator(".scan-page")).to_have_count(1)
    page.get_by_role("button", name="Carte (recto + verso sur une page)").click()
    expect(page.get_by_role("button", name="Carte (recto + verso sur une page)")).to_have_attribute(
        "aria-pressed", "true"
    )
    expect(page.locator(".scan-page")).to_have_count(1)  # la page prise est restée


def test_scanner_finds_the_sheet(page, tmp_path):
    """Numériser : la photo d'une feuille posée de travers ; Jabba trouve ses 4 coins (à quelques % près)."""
    from PIL import Image, ImageDraw

    photo = tmp_path / "feuille.jpg"
    image = Image.new("RGB", (1600, 2100), (60, 50, 40))
    quad = [(240, 200), (1360, 280), (1440, 1920), (160, 1840)]
    ImageDraw.Draw(image).polygon(quad, fill=(230, 225, 215))
    image.save(photo)
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    expect(page.locator('[data-card="papiers"]').get_by_role("link", name="Ouvrir")).to_be_visible()
    go_to(page, "papiers?numeriser")
    page.locator("#scan-photos").set_input_files(str(photo))
    expect(page.locator(".scan-page")).to_have_count(1)
    expect(page.locator(".scan-result:not(.loading) img")).to_be_visible()  # le résultat, calculé par le serveur
    page.get_by_role("button", name="Recadrer").click()
    points = page.locator(".scan-page polygon").get_attribute("points").split()
    found = [tuple(float(v) / 1000 for v in point.split(",")) for point in points]
    for (x, y), (ex, ey) in zip(found, quad):
        assert abs(x - ex / 1600) < 0.03 and abs(y - ey / 2100) < 0.03, (found, quad)
    page.get_by_role("button", name="Valider les coins").click()
    expect(page.locator(".scan-result:not(.loading) img")).to_be_visible()
    expect(page.get_by_role("button", name="Terminer (1 page)")).to_be_visible()
    # La gomme : un rectangle tracé sur l'aperçu, « ↶ » le retire
    expect(page.locator(".scan-result.loading")).to_have_count(0)  # l'aperçu est arrivé
    page.get_by_role("button", name="Gomme").click()
    page.locator(".scan-eraser svg").scroll_into_view_if_needed()
    box = page.locator(".scan-eraser svg").bounding_box()
    middle_x, middle_y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(middle_x - 40, middle_y - 30)
    page.mouse.down()
    page.mouse.move(middle_x + 40, middle_y + 30, steps=4)
    page.mouse.up()
    expect(page.get_by_role("button", name="Retirer la dernière zone gommée")).to_be_visible()
    expect(page.locator(".scan-eraser rect")).to_have_count(1)
    page.get_by_role("button", name="Fin de la gomme").click()
    expect(page.locator(".scan-eraser")).to_have_count(0)
    page.get_by_role("button", name="Retirer la dernière zone gommée").click()
    expect(page.get_by_role("button", name="Retirer la dernière zone gommée")).to_have_count(0)
    # Livre ouvert : le trait de coupure au milieu
    page.get_by_role("button", name="Livre ouvert (2 pages par photo)").click()
    expect(page.locator(".scan-page.book")).to_have_count(1)
    page.get_by_role("button", name="Document", exact=True).click()
    # « Sur cet appareil » : pas de « Ranger dans… », le PDF prêt, puis enregistré (ici, téléchargé)
    page.get_by_role("button", name="📱 Sur cet appareil").click()
    expect(page.locator("#scan-folder")).to_have_count(0)
    page.get_by_placeholder("Titre (facultatif)").fill("Bail")
    page.get_by_role("button", name="Terminer (1 page)").click()
    expect(page.get_by_role("heading", name="PDF prêt")).to_be_visible()
    expect(page.locator(".subtitle")).to_contain_text("Bail.pdf")
    page.evaluate("delete window.showSaveFilePicker")
    with page.expect_download() as download:
        page.get_by_role("button", name="Enregistrer…").click()
    assert download.value.suggested_filename == "Bail.pdf"
    page.get_by_role("button", name="Nouveau scan").click()
    expect(page.locator(".scan-page")).to_have_count(0)
    page.reload()
    page.locator("#scan-photos").set_input_files(str(photo))
    expect(page.get_by_role("button", name="📱 Sur cet appareil")).to_have_attribute("aria-pressed", "true")  # retenu
    page.get_by_role("button", name="🗄️ Dans Papiers").click()
    expect(page.locator("#scan-folder")).to_be_visible()
    page.get_by_role("button", name="Retirer la page 1").click()
    expect(page.locator(".scan-page")).to_have_count(0)
    # Depuis l'ordinateur : un PDF donne ses pages, à recadrer comme des photos
    from PIL import Image as PilImage

    pdf = tmp_path / "deux-pages.pdf"
    first, second = PilImage.new("RGB", (620, 877), "white"), PilImage.new("RGB", (620, 877), "white")
    first.save(pdf, "PDF", save_all=True, append_images=[second])
    page.locator("#scan-photos").set_input_files(str(pdf))
    expect(page.locator(".scan-page")).to_have_count(2)
    expect(page.get_by_role("button", name="Terminer (2 pages)")).to_be_visible()


def test_workbench_card_menus(page):
    """« ••• » sur chaque carte : Aide et Informations s'ouvrent dans la carte ; Désinstaller seulement pour ce que Jabba a installé."""
    go_to(page, "outils")
    jellyfin = page.locator("article.tool", has=page.locator('[data-menu="jellyfin"]'))
    jellyfin.locator('[data-menu="jellyfin"]').click()
    menu = jellyfin.get_by_role("menu")
    expect(menu).to_be_visible()
    expect(menu.get_by_role("menuitem")).to_have_text(
        [
            "Identifiants",
            "Installer sur cet appareil",
            "Redémarrer",
            "Mettre à jour",
            "Journaux",
            "Configuration",
            "Réglages",
            "Accès",
            "Aide",
            "Informations",
            "Désinstaller",
        ]
    )  # installé à la main, il se désinstalle quand même (ses réglages restent)
    menu.get_by_role("menuitem", name="Journaux").click()  # ce que Dockge montrait, dans la carte
    expect(jellyfin.locator(".tool-logs")).to_contain_text("Démarrage terminé")
    jellyfin.locator(".logs-tools input[type=search]").fill("écoute")
    expect(jellyfin.locator(".tool-logs")).not_to_contain_text("Démarrage terminé")
    jellyfin.locator('[data-menu="jellyfin"]').click()
    menu.get_by_role("menuitem", name="Configuration").click()
    expect(jellyfin.locator(".tool-logs")).to_contain_text("••••••")
    jellyfin.get_by_role("button", name="Modifier").click()  # avec garde-fous : copie, vérification, retour
    expect(jellyfin.locator(".config-edit textarea[name=compose]")).to_contain_text("image:")
    jellyfin.get_by_role("button", name="Vérifier et appliquer").click()
    expect(jellyfin.locator("[data-result]")).to_have_text("Appliqué : l'outil est reparti.")
    jellyfin.locator('[data-menu="jellyfin"]').click()
    menu.get_by_role("menuitem", name="Accès").click()
    expect(jellyfin.locator(".tool-panel")).to_contain_text("Qui peut ouvrir Jellyfin")
    expect(jellyfin.locator(".access-choice")).to_be_hidden()  # tous les comptes, par défaut
    jellyfin.get_by_label("Seulement…").check()
    expect(jellyfin.get_by_label("Super admins")).to_be_visible()
    jellyfin.locator('[data-menu="jellyfin"]').click()
    menu.get_by_role("menuitem", name="Aide").click()
    expect(menu).to_be_hidden()
    expect(jellyfin.locator(".tool-panel")).to_contain_text("films et séries")
    jellyfin.locator('[data-menu="jellyfin"]').click()
    jellyfin.get_by_role("menuitem", name="Informations").click()
    expect(jellyfin.locator(".tool-panel")).to_contain_text("Conteneurs")
    page.keyboard.press("Escape")
    immich = page.locator('[data-offer="immich"]')
    immich.locator('[data-menu="immich"]').click()
    expect(immich.get_by_role("menuitem")).to_have_text(["Aide", "Informations"])  # pas encore installé
    page.keyboard.press("Escape")
    expect(immich.get_by_role("menu")).to_be_hidden()


CLOUD_READY = {
    "state": {"present": True, "ready": True, "default_quota": "5 GB"},
    "rank": "super",
    "cap_gb": 50,
    "accounts": [],
    "groups": [],
    "ranks_enabled": False,
    "ranks": [],
    "creator": True,
    "charter": "",
    "default_charter": "",
    "charter_max": 1500,
    "folders": [],
    "modes": {"read": {"name": "Lecture", "detail": ""}},
    "all": "membres",
    "promised": 0,
    "space": None,
}


def test_shared_folders_load(page):
    """La liste « Dossiers partagés » restait sur « Chargement… » (jamais demandée) : corrigé en 0.14."""
    import json

    page.route("**/api/cloud", lambda route: route.fulfill(json=CLOUD_READY))
    share = {
        "shares": [{"id": "p1", "name": "Plans", "path": "/Plans", "group": "membres", "mode": "read"}],
        "modes": {"read": "Lecture"},
    }
    page.route("**/api/shares", lambda route: route.fulfill(body=json.dumps(share), content_type="application/json"))
    go_to(page, "nuage")
    page.locator('[data-tab-btn="partage"]').click()
    expect(page.locator("#shares-list")).not_to_contain_text("Chargement…")


def test_ad_blocker_device_by_device(page):
    """AdGuard : menu « ••• » → Appareils ; un interrupteur par appareil, rien n'est filtré sans le choisir."""
    go_to(page, "outils")
    card = page.locator("article.tool", has=page.locator('[data-menu="adguard-home"]'))
    card.locator('[data-menu="adguard-home"]').click()
    expect(card.get_by_role("menuitem")).to_have_text(
        [
            "Appareils",
            "Identifiants",
            "Installer sur cet appareil",
            "Redémarrer",
            "Mettre à jour",
            "Journaux",
            "Configuration",
            "Réglages",
            "Accès",
            "Aide",
            "Informations",
            "Désinstaller",
        ]
    )
    card.get_by_role("menuitem", name="Appareils").click()
    panel = card.locator(".tool-panel")
    expect(panel).to_contain_text("Un nouvel appareil passe sans filtre")
    tv = panel.get_by_role("switch", name="Bloqueur de pubs pour television")
    expect(tv).to_have_attribute("aria-checked", "false")
    expect(panel.get_by_role("switch", name="Bloqueur de pubs pour macbook")).to_have_attribute("aria-checked", "true")
    expect(panel).to_contain_text("Tailscale · 100.64.0.2")
    tv.click()
    expect(tv).to_have_attribute("aria-checked", "true")
    tv.click()  # et on le rééteint : la démo reste comme au départ pour les autres tests
    expect(tv).to_have_attribute("aria-checked", "false")


def test_tool_logins(page):
    """Le compte que Jabba a créé dans l'outil : identifiant et mot de passe, masqué puis affiché, à copier."""
    go_to(page, "outils")
    card = page.locator("article.tool", has=page.locator('[data-menu="adguard-home"]'))
    card.locator('[data-menu="adguard-home"]').click()
    card.get_by_role("menuitem", name="Identifiants").click()
    panel = card.locator(".tool-panel")
    expect(panel).to_contain_text("admin")
    expect(panel).not_to_contain_text("demo-adguard-home")
    panel.get_by_role("button", name="Afficher").click()
    expect(panel).to_contain_text("demo-adguard-home")
    expect(panel.get_by_role("button", name="Copier")).to_have_count(2)


def test_old_window_reloads_after_an_update(page):
    """Une fenêtre ouverte avant une mise à jour se recharge seule, une fois, quand le serveur est plus récent."""
    go_to(page, "outils")
    loads = []
    page.on("load", lambda: loads.append(1))

    def newer_server(route):
        answer = route.fetch()
        route.fulfill(response=answer, headers={**answer.headers, "x-jabba-version": "99.0.0"})

    page.route("**/api/**", newer_server)
    go_to(page, "systeme")
    page.wait_for_timeout(1500)
    assert len(loads) == 1  # rechargée une fois, pas en boucle
    expect(page.locator("main")).to_be_visible()
    page.unroute("**/api/**")


def test_logins_noted_in_jabba(page):
    """Un outil où l'on a créé son compte soi-même : on note l'identifiant et le mot de passe, Jabba les garde."""
    go_to(page, "outils")
    card = page.locator("article.tool", has=page.locator('[data-menu="vaultwarden"]'))
    card.locator('[data-menu="vaultwarden"]').click()
    card.get_by_role("menuitem", name="Identifiants").click()
    panel = card.locator(".tool-panel")
    expect(panel).to_contain_text("Jabba les garde pour toi")
    secret = panel.locator('[data-field="mot_de_passe"]')
    assert secret.get_attribute("type") == "text"  # pas un champ « mot de passe » : le trousseau ne s'en mêle pas
    panel.locator('[data-field="identifiant"]').fill("rob")
    secret.fill("mon secret")
    panel.get_by_role("button", name="Enregistrer").click()
    expect(panel).to_contain_text("Le compte que tu as noté pour Vaultwarden")
    expect(panel).not_to_contain_text("mon secret")
    panel.get_by_role("button", name="Afficher").click()
    expect(panel).to_contain_text("mon secret")
    panel.get_by_role("button", name="Modifier").click()
    expect(panel.locator('[data-field="identifiant"]')).to_have_value("rob")
    panel.get_by_role("button", name="Annuler").click()
    panel.get_by_role("button", name="Oublier").click()
    expect(panel.locator('[data-field="identifiant"]')).to_have_value("")


def test_install_a_tool_as_an_app(page):
    """« Installer sur cet appareil » : les clics à faire dans ce navigateur et un lien pour ouvrir l'outil."""
    go_to(page, "outils")
    card = page.locator("article.tool", has=page.locator('[data-menu="adguard-home"]'))
    card.locator('[data-menu="adguard-home"]').click()
    card.get_by_role("menuitem", name="Installer sur cet appareil").click()
    panel = card.locator(".tool-panel")
    expect(panel).to_contain_text("devient une appli à part")
    expect(panel.locator("strong")).to_contain_text("Dans ")  # les clics propres au navigateur utilisé
    link = panel.get_by_role("link", name="Ouvrir AdGuard Home dans le navigateur")
    expect(link).to_have_attribute("target", "_blank")
    expect(link).to_have_attribute("href", "https://jabba.exemple.ts.net:3000")


def test_courses_install_as_its_own_app(page):
    """Courses (comme Papiers, Tâches, Atelier…) : « Installer sur cet appareil » mène à sa propre appli."""
    go_to(page, "outils")
    page.locator('[data-enable="courses"], [data-menu="courses"]').first.wait_for()
    if page.locator('[data-enable="courses"]').count():
        page.locator('[data-enable="courses"]').click()
    card = page.locator("article.tool", has=page.locator('[data-menu="courses"]'))
    card.locator('[data-menu="courses"]').click()
    card.get_by_role("menuitem", name="Installer sur cet appareil").click()
    link = card.locator(".tool-panel").get_by_role("link", name="Ouvrir Courses dans le navigateur")
    expect(link).to_have_attribute("href", "/appli/courses")


def test_arrange_the_workbench_cards(page):
    """« Ranger » : une carte descend avec ↓, « Terminé » enregistre, l'ordre revient au rechargement."""
    go_to(page, "outils")
    grid = page.locator("#workbench-grid")
    expect(grid.locator(":scope > article").first).to_be_visible()
    first_ = grid.locator(":scope > article").first.evaluate(
        "e => e.dataset.card || e.dataset.offer || e.dataset.builtin"
    )
    page.get_by_role("button", name="Ranger").click()
    expect(grid).to_have_class(re.compile("arranging"))
    grid.locator(":scope > article").first.locator("[data-down]").click()
    second = (
        grid.locator(":scope > article").nth(1).evaluate("e => e.dataset.card || e.dataset.offer || e.dataset.builtin")
    )
    assert second == first_
    page.get_by_role("button", name="Terminé").click()
    expect(page.get_by_role("button", name="Ranger")).to_be_visible()
    page.reload()
    expect(grid.locator(":scope > article").first).to_be_visible()
    rank = (
        grid.locator(":scope > article").nth(1).evaluate("e => e.dataset.card || e.dataset.offer || e.dataset.builtin")
    )
    assert rank == first_  # gardé sur le serveur
    # Remise en place pour les autres tests : la carte remonte.
    page.get_by_role("button", name="Ranger").click()
    grid.locator(":scope > article").nth(1).locator("[data-up]").click()
    page.get_by_role("button", name="Terminé").click()
    expect(page.get_by_role("button", name="Ranger")).to_be_visible()


def test_hide_a_card_and_arrange_home(page):
    """« Masquer » cache la carte hors rangement ; « Afficher » la remet. L'Accueil se range aussi."""
    go_to(page, "outils")
    grid = page.locator("#workbench-grid")
    card = grid.locator('[data-card="vaultwarden"]')
    expect(card).to_be_visible()
    page.get_by_role("button", name="Ranger").click()
    card.get_by_role("button", name="Masquer").click()
    page.get_by_role("button", name="Terminé").click()
    expect(card).to_be_hidden()
    page.reload()
    expect(grid.locator(":scope > article").first).to_be_visible()
    expect(grid.locator('[data-card="vaultwarden"]')).to_be_hidden()  # gardé sur le serveur
    page.get_by_role("button", name="Ranger").click()
    grid.locator('[data-card="vaultwarden"]').get_by_role("button", name="Afficher").click()
    page.get_by_role("button", name="Terminé").click()
    expect(grid.locator('[data-card="vaultwarden"]')).to_be_visible()

    # l'accueil : tes outils en grandes tuiles, rangeables ; les mesures sont dans Système
    go_to(page, "accueil")
    expect(page.locator("#home-tools .app-tile").first).to_be_visible()
    go_to(page, "systeme")
    expect(page.locator("#system-measures [data-card]")).to_have_count(4)
    expect(page.locator("#system-measures")).to_contain_text("Processeur")


def test_tool_addresses(page):
    """Une adresse à part par outil : on colle une clé Tailscale, Jabba crée les adresses puis l'oublie.
    (En dernier : les liens des outils changent ensuite pour la suite de la démo.)"""
    go_to(page, "reglages?r=internet")
    card = page.locator("#addresses-card")
    expect(card).to_contain_text("AdGuard Home")
    if page.viewport_size["width"] < 700:  # même serveur de démo pour les deux écrans : déjà créées au 1er passage
        expect(card).to_contain_text("adguard-home.exemple.ts.net")
        return
    expect(card).to_contain_text("À créer")
    link = card.get_by_role("link", name="Ouvrir la page des clés Tailscale")
    expect(link).to_have_attribute("href", "https://login.tailscale.com/admin/settings/keys")
    key = card.locator("#addresses-key")
    assert key.get_attribute("type") == "text"  # pas un champ « mot de passe » : le trousseau ne s'en mêle pas
    key.fill("pas-une-cle")
    card.get_by_role("button", name="Créer les adresses").click()
    expect(page.get_by_text("commence par « tskey-api- »")).to_be_visible()
    key.fill("tskey-api-kDemo123456-AbCdEfGhIjKl")
    card.get_by_role("button", name="Créer les adresses").click()
    expect(page.locator("#addresses-card")).to_contain_text("adguard-home.exemple.ts.net", timeout=15000)
    expect(page.locator("#addresses-card #addresses-key")).to_have_count(0)  # tout est créé : plus rien à coller
    go_to(page, "outils")
    outil = page.locator("article.tool", has=page.locator('[data-menu="adguard-home"]'))
    expect(outil.get_by_role("link", name="Ouvrir")).to_have_attribute("href", "https://adguard-home.exemple.ts.net")


def test_my_codes(page):
    """Système → Mes codes : trois groupes, ce que fait chaque code, jamais sa valeur."""
    go_to(page, "reglages?r=securite")
    card = page.locator("#mes-codes")
    expect(card).to_contain_text("À garder dans ton trousseau")
    expect(card).to_contain_text("Gardés par Jabba")
    expect(card).to_contain_text("Tu peux les supprimer de ton trousseau")
    expect(card).to_contain_text("Mot de passe du serveur")
    expect(card).to_contain_text("Compte AdGuard Home")
    expect(card).not_to_contain_text("demo-adguard-home")  # le mot de passe de la démo n'apparaît jamais


def test_paused_tools_after_running_ones(page):
    """Établi : un outil en pause passe après ceux qui tournent, chacun gardant l'ordre rangé."""
    go_to(page, "outils")
    order = page.evaluate(
        """async () => {
          const base = document.querySelector('script[type=module][src*="main.js"]').src.replace(/main\\.js.*$/, "");
          const { applyArrangement } = await import(base + "components/card_order.js");
          const grille = document.createElement("div");
          for (const [id, pause] of [["a", true], ["b", false], ["c", true], ["d", false]]) {
            const carte = document.createElement("article");
            carte.dataset.card = id;
            if (pause) carte.classList.add("off");
            grille.appendChild(carte);
          }
          const rangement = { order: ["c", "a", "d", "b"], hidden_items: [] };
          applyArrangement(grille, rangement, { pausedLast: true });
          const apres = [...grille.children].map((c) => c.dataset.card).join("");
          applyArrangement(grille, rangement);
          return [apres, [...grille.children].map((c) => c.dataset.card).join("")];
        }"""
    )
    assert order == ["dbca", "cadb"]  # ailleurs (Accueil) : l'ordre rangé seul


def test_connect_a_device_to_nextcloud(page):
    """Nextcloud → « Connecter un ordinateur ou un téléphone » : les étapes de cet appareil, l'adresse à coller."""
    go_to(page, "outils")
    card = page.locator("article.tool", has=page.locator('[data-menu="nextcloud"]'))
    card.locator('[data-menu="nextcloud"]').click()
    card.get_by_role("menuitem", name="Connecter un ordinateur ou un téléphone").click()
    panel = card.locator(".tool-panel")
    expect(panel).to_contain_text("Sur cet appareil")
    expect(panel).to_contain_text("Tout synchroniser")  # ordinateur de test (Linux) : le dossier synchronisé
    adresse = panel.locator("[data-address]")
    expect(adresse).to_have_value(re.compile(r"^https://"))
    expect(panel).to_contain_text("qu'avec Tailscale allumé")  # démo : pas de domaine ouvert
    panel.get_by_text("iPhone / iPad").click()
    expect(panel.get_by_role("link", name="Nextcloud sur l'App Store")).to_have_attribute(
        "href", "https://apps.apple.com/app/id1125420102"
    )


def test_printable_codes_sheet(page):
    """Mes codes → « Fiche à imprimer » : les codes à garder, une ligne vide chacun, et rien d'autre à l'impression."""
    go_to(page, "reglages?r=securite")
    page.evaluate("window.print = () => { window.imprime = true; }")
    card = page.locator("#mes-codes")
    card.get_by_role("button", name="Fiche à imprimer").click()
    assert page.evaluate("window.imprime") is True
    sheet = page.locator("#codes-sheet")
    expect(sheet).to_be_hidden()  # à l'écran : rien ne change
    page.emulate_media(media="print")
    expect(sheet).to_be_visible()
    expect(sheet).to_contain_text("Mot de passe du serveur")
    expect(sheet).to_contain_text("Compte Tailscale")
    assert sheet.locator(".blank-line").count() >= 3
    expect(page.locator("main")).to_be_hidden()  # seule la fiche s'imprime
    page.emulate_media(media="screen")


def test_invite_someone_with_tools(page):
    """« Inviter quelqu'un » : le choix des outils à ouvrir aussi, puis le message prêt à envoyer."""
    go_to(page, "utilisateurs")
    page.get_by_role("button", name="Inviter quelqu'un").click()
    dialog = page.locator("#dialog")
    dialog.get_by_label("Pour qui (facultatif)").fill("Camille")
    dialog.get_by_role("button", name="Créer le lien").click()
    page.wait_for_timeout(500)
    if dialog.get_by_role("heading", name="Lui ouvrir aussi…").count():  # des outils ont leur adresse
        dialog.locator("[name=tools]").first.check()
        dialog.get_by_role("button", name="Créer le lien").click()
    expect(dialog.get_by_role("heading", name="Invitation prête")).to_be_visible()
    expect(dialog.locator("textarea")).to_contain_text("Salut Camille")
    expect(dialog.locator("textarea")).to_contain_text("/invitation?code=")


def test_tool_folders_move_like_a_dropbox_folder(page, tmp_path):
    """Réglages › Serveur › Dossiers des outils : le dossier des papiers déménage, les papiers suivent."""
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    name = f"Papiers-{page.viewport_size['width']}"
    page.evaluate(
        f"""async () => {{
            const {{ api }} = await import("/static/js/core/api.js");
            await api("/api/files/folder", {{ method: "POST", json: {{ path: "/Films et séries/{name}" }} }}).catch(() => {{}});
            await api("/api/files/folder", {{ method: "POST", json: {{ path: "/Films et séries/Rangement" }} }}).catch(() => {{}});
            await api("/api/papers/root", {{ method: "PUT", json: {{ path: "/Films et séries/{name}" }} }});
        }}"""
    )
    go_to(page, "reglages?r=serveur")
    row = page.locator('[data-folder="papiers"]')
    expect(row).to_contain_text(f"Films et séries › {name}")
    row.get_by_role("button", name="Déplacer…").click()
    page.locator("#dialog .folder-row", has_text="Rangement").click()
    page.locator("#dialog").get_by_role("button", name="Mettre ici").click()
    page.locator("#dialog").get_by_role("button", name="Déménager").click()
    expect(row).to_contain_text(f"Films et séries › Rangement › {name}", timeout=20000)
    go_to(page, "papiers")
    expect(page.get_by_text(f"Rangés dans Films et séries/Rangement/{name}")).to_be_visible()


def test_home_shows_what_waits_today(page):
    """Accueil : « Aujourd'hui » dit ce qui attend (tâches, prêts) et mène au bon écran."""
    go_to(page, "accueil")
    card = page.locator("#home-today")
    expect(card).to_contain_text("Aujourd'hui")
    expect(card.locator(".health-row")).to_have_count(2)
    card.locator(".health-row").first.click()
    expect(page).to_have_url(page.root + "/#/taches")


def test_home_shows_server_health(page):
    """Accueil : la santé du serveur ; ce qui est à regarder passe en premier, et mène à la bonne page."""
    go_to(page, "accueil")
    card = page.locator("#home-health")
    expect(card).to_contain_text("Santé du serveur")
    expect(card).to_contain_text("1 point(s) à regarder")
    first = card.locator(".health-row").first
    expect(first).to_have_attribute("data-health", "mises-a-jour")
    first.click()
    expect(page).to_have_url(page.root + "/#/systeme")


def test_a_deadline_found_in_a_paper(page, tmp_path):
    """Une échéance repérée dans le texte : « Me prévenir » en fait une date avec rappel sur la fiche."""
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    page.evaluate(
        """async () => (await import("/static/js/core/api.js")).api("/api/papers/root",
            { method: "PUT", json: { path: "/Films et séries/Papiers" } })"""
    )
    name = f"facture-{page.viewport_size['width']}"
    text = f"Facture {name} : montant a payer avant le 31/12/2030 par virement."
    stream = f"BT /F1 11 Tf 40 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = b"%PDF-1.4\n"
    for number, body in enumerate(objects, 1):
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    (tmp_path / f"{name}.pdf").write_bytes(data + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n")
    go_to(page, "papiers")
    page.locator("#papers-files").set_input_files(str(tmp_path / f"{name}.pdf"))
    page.locator(".paper-card", has_text=name).first.click()
    found = page.locator(".paper-deadline")
    expect(found).to_contain_text("Paiement à faire : 31 décembre 2030", timeout=60000)
    found.get_by_role("button", name="Me prévenir").click()
    expect(page.locator(".paper-deadline")).to_have_count(0)
    expect(page.get_by_label("Paiement à faire")).to_have_value("2030-12-31")


def test_disks_say_who_wakes_them(page):
    """Disques : l'état en direct (en veille depuis…) et « Qui réveille ce disque ? »."""
    go_to(page, "disques")
    expect(page.locator(".disk-sleep-state").first).to_contain_text("En veille depuis 2 h")
    page.get_by_text("Qui réveille ce disque ? (3 derniers réveils)").click()
    wakes = page.locator(".disk-wakes", has_text="Qui réveille").locator("li")
    expect(wakes).to_have_count(3)
    expect(wakes.first).to_contain_text("Jellyfin")
    expect(wakes.nth(2)).to_contain_text("il était au repos")
    # les écoutes de 60 s : qui s'en sert vraiment, et quels dossiers
    page.get_by_text("Qui s'en sert vraiment ? (2 écoutes de 60 s)").click()
    listens = page.locator(".disk-wakes", has_text="Qui s'en sert vraiment").locator("li")
    expect(listens.first).to_contain_text("Jellyfin : 214 accès (Films › Film test, Séries)")
    expect(listens.nth(1)).to_contain_text("rien lu pendant 60 s")
    # le bilan sur 30 jours : une barre par jour, qui réveille le plus, les habitudes et quoi en faire
    report = page.locator(".disk-report").first
    expect(report.locator("summary")).to_contain_text("Bilan sur 30 jours · en veille 19,4 h par jour")
    report.locator("summary").click()
    expect(report.locator(".report-bar")).to_have_count(30)
    expect(report).to_contain_text("Qui le réveille le plus : Sauvegarde (30)")
    expect(report.locator(".report-habit").nth(1)).to_contain_text("heures de travail")


def test_encrypt_the_data_disk_then_unlock(page):
    """Disques : chiffrer le disque de données (démo), puis l'Accueil demande la phrase après « redémarrage »."""
    go_to(page, "disques")
    card = page.locator("#disk-encryption")
    expect(card).to_contain_text("Chiffrement du disque de données")
    expect(card).to_contain_text("Les disques externes restent lisibles partout")
    if card.get_by_role("button", name="Chiffrer…").count():
        card.get_by_role("button", name="Chiffrer…").click()
        dialog = page.locator("dialog[open]")
        expect(dialog).to_contain_text("Perdue, tes données sont perdues")
        dialog.get_by_label("Phrase", exact=True).fill("une phrase de démo")
        dialog.get_by_label("La même, encore une fois").fill("une phrase de démo")
        dialog.get_by_label("Je l'ai rangée dans mon gestionnaire de mots de passe").check()
        dialog.get_by_role("button", name="Chiffrer", exact=True).click()
        expect(card).to_contain_text("🔒 Chiffré")
        go_to(page, "accueil")
        unlock = page.locator("#home-unlock")
        expect(unlock).to_contain_text("Disque de données verrouillé")
        unlock.get_by_label("Phrase du disque de données").fill("une phrase de démo")
        unlock.get_by_role("button", name="Déverrouiller").click()
        expect(page.locator(".toast").last).to_contain_text("Données rouvertes")
    else:
        expect(card).to_contain_text("🔒 Chiffré")
    go_to(page, "accueil")
    expect(page.locator("#home-unlock")).to_be_hidden()


def test_files_on_my_devices(page):
    """Fichiers → « Sur mes appareils » : les étapes de chaque appareil, à la demande ☁️ ou tout en local,
    l'adresse de ce serveur à copier, et quoi faire si l'appli vise une ancienne adresse."""
    go_to(page, "fichiers")
    page.get_by_role("button", name="Autres actions").click()  # dans le menu « ••• » de l'en-tête
    page.get_by_role("menuitem", name="Sur mes appareils").click()
    expect(page).to_have_url(page.root + "/#/connecter")
    screen = page.locator("#connect-device")
    expect(screen).to_contain_text("Sur cet appareil")
    address = screen.locator("[data-address]").input_value()
    assert address.startswith("https://")
    screen.get_by_text("Déjà connecté, mais").click()
    expect(screen.locator(".connect-repair")).to_contain_text(address)
    screen.locator("summary", has_text="Mac").click()
    mac = screen.locator("details", has=page.locator("summary", has_text="Mac"))
    expect(mac.locator('ol[data-mode="cloud"]')).to_contain_text("barre latérale du Finder")
    expect(mac.locator('ol[data-mode="local"]')).to_be_hidden()
    mac.get_by_label("Tout sur cet ordinateur", exact=False).check()
    expect(mac.locator('ol[data-mode="local"]')).to_contain_text("Ajouter une synchronisation de dossier")
    expect(mac.locator('ol[data-mode="cloud"]')).to_be_hidden()


def test_photos_first_steps_and_copy_to_a_key(page):
    """Photos : ajouté dans l'Établi, il demande où ranger le dossier, explique comment brancher le téléphone,
    puis « Copier sur une clé » fait une copie vérifiée (clé de démo)."""
    go_to(page, "outils")
    page.locator('[data-enable="photos"], [data-card="photos"]').first.wait_for()
    if page.locator('[data-enable="photos"]').count():
        page.locator('[data-enable="photos"]').click()
    page.locator('[data-card="photos"]').get_by_role("link", name="Ouvrir").click()
    choose = page.get_by_role("heading", name="Où ranger tes photos ?")
    choose.or_(page.get_by_role("tab", name="Bilan")).first.wait_for()
    if choose.count():
        page.get_by_role("button", name="Choisir le dossier…").click()
        page.locator("dialog[open] [data-go]", has_text="Films et séries").click()
        page.get_by_role("button", name="Mettre Photos ici").click()
    # quatre onglets ; l'écran long du téléphone ne montre qu'un onglet à la fois
    page.get_by_role("tab", name="Bilan").click()
    expect(page.get_by_role("heading", name="Bilan")).to_be_visible()
    expect(page.locator("#photos-showcase")).to_be_hidden()
    arrival = page.locator(".photos-arrival")
    if arrival.get_attribute("open") is None:
        page.get_by_text("Faire arriver tes photos").click()
    expect(arrival).to_contain_text("Films et séries › Photos › À ranger")
    # Immich en vitrine : pas installé dans la démo, la carte renvoie à l'Établi
    page.get_by_role("tab", name="Immich").click()
    expect(page.locator("#photos-showcase")).to_contain_text("se branche tout seul ici")
    expect(page.locator("#photos-showcase").get_by_role("link", name="Voir l'Établi")).to_be_visible()
    page.get_by_role("tab", name="Bilan").click()
    key = page.locator("#photos-key")
    expect(key).to_contain_text("Clé de démo")
    key.get_by_role("button", name="Copier").click()
    expect(key).to_contain_text("Copie vérifiée", timeout=20000)
    expect(key).to_contain_text("Dernière copie")


def test_photos_cleanup_shows_the_choice_then_merges(page, tmp_path):
    """Ménage : un doublon exact et une copie réduite ; la version gardée et pourquoi, un autre choix possible,
    puis « Fusionner » met le reste à la corbeille."""
    from PIL import Image, ImageDraw

    test_photos_first_steps_and_copy_to_a_key(page)  # Photos activé, son dossier choisi
    folder = f"/Films et séries/Photos/Vacances {page.viewport_size['width']}"
    page.evaluate(
        """async (path) => { await fetch("/api/files/folder", {method: "POST",
           headers: {"X-Jabba": "1", "Content-Type": "application/json"}, body: JSON.stringify({path})}); }""",
        folder,
    )
    image = Image.new("RGB", (640, 480), (page.viewport_size["width"] % 256, 90, 160))  # une par écran
    draw = ImageDraw.Draw(image)
    for step in range(6):
        shift = (page.viewport_size["width"] * (step + 1)) % 120  # des formes à part pour chaque écran
        draw.ellipse((20 + step * 95, shift, 90 + step * 95, 150 + shift), fill=(step * 40, 200, 90))
    image.save(tmp_path / "plage.jpg", quality=92)
    (tmp_path / "plage-copie.jpg").write_bytes((tmp_path / "plage.jpg").read_bytes())
    image.resize((320, 240)).save(tmp_path / "plage-whatsapp.jpg", quality=50)
    page.goto(page.root + "/#/fichiers?chemin=" + urllib.parse.quote(folder))
    page.set_input_files(
        "#choices", [str(tmp_path / name) for name in ("plage.jpg", "plage-copie.jpg", "plage-whatsapp.jpg")]
    )
    expect(page.locator(".item")).to_have_count(3)
    go_to(page, "menage")
    page.locator("#dup-prepare").click()  # « Préparer maintenant » ou « Relire le dossier maintenant »
    here = folder.rsplit("/", 1)[1]
    exact = page.locator('.dup-section[data-kind="exact"] .dup-group', has_text=here)
    expect(exact).to_have_count(1, timeout=30000)
    expect(exact.locator(".dup-item.kept")).to_contain_text("Gardée : la plus ancienne")
    similar = page.locator('.dup-section[data-kind="similar"] .dup-group', has_text=here)
    expect(similar.locator(".dup-item.kept")).to_contain_text("Gardée : plus grande définition")
    similar.locator(".dup-item", has_text="plage-whatsapp.jpg").click()  # garder l'autre : mon choix
    similar = page.locator('.dup-section[data-kind="similar"] .dup-group', has_text=here)
    expect(similar.locator(".dup-item.kept")).to_contain_text("ton choix")
    exact.get_by_role("button", name="Fusionner").click()
    expect(page.locator(".toast").last).to_contain_text("1 fichier(s) à la corbeille")
    gone = page.locator('.dup-section[data-kind="exact"] .dup-group', has_text=folder.rsplit("/", 1)[1])
    expect(gone).to_have_count(0)


def test_photos_sort_files_a_burst_trashes_and_undoes(page, tmp_path):
    """Trier : une rafale de deux (on en jette une), un nouveau dossier, la corbeille puis « Annuler », le
    dossier récent en bouton, et « Tout est rangé ! »."""
    from PIL import Image

    test_photos_first_steps_and_copy_to_a_key(page)  # Photos activé, son dossier choisi
    width = page.viewport_size["width"]
    year = 1990 + width // 100  # des dates à part pour chaque écran
    inbox = f"/Films et séries/Photos/À ranger/Tri {width}"
    page.evaluate(
        """async (path) => { await fetch("/api/files/folder", {method: "POST",
           headers: {"X-Jabba": "1", "Content-Type": "application/json"}, body: JSON.stringify({path})}); }""",
        inbox,
    )
    for name, when, color in (("a", "07:14 10:00:00", 40), ("b", "07:14 10:00:01", 90), ("c", "07:15 09:00:00", 160)):
        exif = Image.Exif()
        exif[0x8769] = {0x9003: f"{year}:{when}"}
        Image.new("RGB", (64, 48), (color, width % 256, 120)).save(tmp_path / f"{name}-{width}.jpg", exif=exif)
    page.goto(page.root + "/#/fichiers?chemin=" + urllib.parse.quote(inbox))
    page.set_input_files("#choices", [str(tmp_path / f"{name}-{width}.jpg") for name in "abc"])
    expect(page.locator(".item")).to_have_count(3)
    page.evaluate(
        """async () => { await fetch("/api/photos/arrivals", {method: "POST", headers: {"X-Jabba": "1"}}); }"""
    )
    go_to(page, "trier")
    photo = page.locator("#sort-photo figcaption")
    expect(photo).to_contain_text(f"a-{width}.jpg")
    expect(page.locator(".sort-burst-item")).to_have_count(2)  # la rafale : a et b
    page.locator(".sort-burst-item").nth(1).click()  # b à jeter
    expect(page.locator(".sort-burst")).to_contain_text("1 gardée(s)")
    page.locator("#sort-new").click()
    page.get_by_label("Dossier").fill(f"Tri {width}/Plage")
    page.get_by_role("button", name="Ranger", exact=True).click()
    expect(photo).to_contain_text(f"c-{width}.jpg")
    page.locator("#sort-trash").click()
    expect(page.get_by_role("heading", name="Tout est rangé !")).to_be_visible()
    page.locator("#sort-undo").click()
    expect(photo).to_contain_text(f"c-{width}.jpg")
    page.locator(".sort-folder", has_text=f"Tri {width} › Plage").click()
    expect(page.get_by_role("heading", name="Tout est rangé !")).to_be_visible()
    expect(page.locator(".sort-done")).to_contain_text("triée(s) en")
    page.goto(page.root + "/#/fichiers?chemin=" + urllib.parse.quote(f"/Films et séries/Photos/Tri {width}/Plage"))
    expect(page.locator(".item")).to_have_count(2)  # a et c ; b est dans la corbeille


def _invoice_pdf(path, text):
    """Une facture inventée en PDF (une ligne de texte par ligne), comme le texte d'une photo."""
    from services import expense_pdf

    canvas = expense_pdf.Canvas()
    for index, line in enumerate(text.strip("\n").splitlines()):
        canvas.text(20, 560 - index * 9, re.sub(r"\s+", " ", line).strip(), 6)
    path.write_bytes(canvas.pdf())


def test_expense_sheet_and_mileage_in_papers(page, tmp_path):
    """Papiers › Notes de frais : la facture déposée remplit la fiche, « Générer » la range dans Papiers ;
    Frais kilométriques : un trajet aller-retour au barème."""
    from test_expense_reader import SHOP

    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    page.evaluate(
        """async () => (await import("/static/js/core/api.js")).api("/api/papers/root",
            { method: "PUT", json: { path: "/Films et séries/Papiers" } })"""
    )
    page.goto(page.root + "/#/papiers?onglet=frais")
    expect(page.locator(".papers-tab.active")).to_have_text("Notes de frais")
    settings = page.locator("#expense-settings")
    page.locator("#expenses-page").wait_for()
    if not settings.is_visible():
        page.get_by_text("Réglages de la fiche").click()  # déjà réglée : repliée
    # « Lire ma carte d'identité » : la bande du bas remplit « NOM Prénom » (à vérifier, puis Enregistrer)
    card_name = f"carte-id-{page.viewport_size['width']}"
    _invoice_pdf(
        tmp_path / f"{card_name}.pdf", f"{card_name}\nIDFRA<<<<<<<<<<<<<<<<<<<<<<<<\nTESTEUR<<CAMILLE<ANNE<<<<<<<<<"
    )
    settings.locator('[data-card-read="identity"]').set_input_files(str(tmp_path / f"{card_name}.pdf"))
    expect(settings.get_by_label("Nom / Prénom")).to_have_value("TESTEUR Camille", timeout=30000)
    settings.get_by_label("Nom / Prénom").fill("Nom Test")
    settings.get_by_label("Le gérant").fill("Gérant Test")
    settings.get_by_role("button", name="Enregistrer").click()
    name = f"facture-{page.viewport_size['width']}"
    _invoice_pdf(tmp_path / f"{name}.pdf", SHOP.replace("0457700012345", f"04577000{page.viewport_size['width']}"))
    page.locator("#expense-file").set_input_files(str(tmp_path / f"{name}.pdf"))
    card = page.locator(".expense-invoice").first
    expect(card.get_by_label("Vendeur")).to_have_value("Brico du Coin", timeout=30000)
    expect(card.locator(".expense-lines tbody tr")).to_have_count(2)
    expect(page.locator(".expense-totals")).to_contain_text("51,70 €")
    page.get_by_role("link", name="Frais kilométriques").click()
    # « Lire la carte grise » : immatriculation, marque et modèle, puissance fiscale (P.6), électrique (P.3)
    vehicle = page.locator("#mileage-vehicle")
    if not vehicle.is_visible():
        page.get_by_text("Véhicule et calcul").click()
    grey = f"carte-grise-{page.viewport_size['width']}"
    _invoice_pdf(tmp_path / f"{grey}.pdf", f"{grey}\nA ZZ-987-YY\nD.1 MARQUETEST\nD.3 MODELE\nP.3 EL\nP.6 4")
    vehicle.locator('[data-card-read="vehicle"]').set_input_files(str(tmp_path / f"{grey}.pdf"))
    expect(vehicle.get_by_label("Immatriculation")).to_have_value("ZZ-987-YY", timeout=30000)
    expect(vehicle.get_by_label("Véhicule")).to_have_value("MARQUETEST MODELE")
    expect(vehicle.get_by_label("Puissance fiscale (carte grise, P.6)")).to_have_value("4")
    expect(vehicle.get_by_label("Voiture électrique (+20 % au barème)")).to_be_checked()
    trip = page.locator("#mileage-trip")
    trip.get_by_label("Départ").fill("Ville A")
    trip.get_by_label("Arrivée").fill("Ville B")
    trip.get_by_label("Distance en km").fill("73")
    trip.get_by_role("button", name="Ajouter").click()
    expect(page.locator(".mileage-trips")).to_contain_text("146")
    expect(page.locator("#expense-with-km")).to_be_checked()
    page.get_by_role("button", name="Générer la fiche").click()
    expect(page).to_have_url(re.compile(r"#/papiers\?doc="), timeout=30000)
    expect(page.locator("h1")).to_contain_text("Note de frais NDF-")


def test_my_signature_fits_into_the_signature_fields(page, tmp_path):
    """Réglages › Moi › Ma signature : dessinée une fois ; dans un formulaire, « Signer dans les cases » la cale
    dans chaque case de signature, puis la copie signée."""
    go_to(page, "outils")
    page.locator('[data-enable="papiers"], [data-card="papiers"]').first.wait_for()
    if page.locator('[data-enable="papiers"]').count():
        page.locator('[data-enable="papiers"]').click()
    page.evaluate(
        """async () => { const { api } = await import("/static/js/core/api.js");
            await api("/api/papers/root", { method: "PUT", json: { path: "/Films et séries/Papiers" } });
            await api("/api/papers/signature", { method: "PUT", json: { signature: null } });
            await api("/api/papers/signature", { method: "PUT", json: { signature: null, mark: "initials" } }); }"""
    )
    go_to(page, "reglages")
    card = page.locator("#my-signature")
    card.get_by_role("button", name="Dessiner ma signature").click()
    pad = page.locator("#dialog canvas")
    pad_box = pad.bounding_box()
    page.mouse.move(pad_box["x"] + 30, pad_box["y"] + pad_box["height"] * 0.7)
    page.mouse.down()
    for step in range(1, 12):
        page.mouse.move(pad_box["x"] + 30 + step * 20, pad_box["y"] + pad_box["height"] * (0.3 + 0.4 * (step % 2)))
    page.mouse.up()
    page.get_by_role("button", name="Utiliser cette signature").click()
    expect(card.locator(".my-signature svg")).to_have_count(1)
    name = f"bon-pour-accord-{page.viewport_size['width']}"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Annots [4 0 R 5 0 R] >>",
        b"<< /Type /Annot /Subtype /Widget /FT /Sig /T (Sig1) /Rect [320 100 540 160] /P 3 0 R >>",
        b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (Signature du client) /Rect [60 100 260 150] >>",
    ]
    data = b"%PDF-1.5\n%" + name.encode() + b"\n"
    for number, body in enumerate(objects, 1):
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    (tmp_path / f"{name}.pdf").write_bytes(data + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n")
    go_to(page, "papiers")
    page.locator("#papers-files").set_input_files(str(tmp_path / f"{name}.pdf"))
    page.locator(".paper-card", has_text=name).first.click()
    # « Ouvrir » : dans la visionneuse de Jabba, avec « Fermer » (une appli installée n'a pas de bouton retour)
    page.get_by_role("link", name="Ouvrir", exact=True).click()
    viewer = page.locator("#viewer")
    expect(viewer.locator("iframe")).to_have_attribute("src", re.compile(r"/api/papers/.+/file$"))
    headers = page.evaluate(
        """async (src) => { const r = await fetch(src); return [r.headers.get("x-frame-options"),
            r.headers.get("content-security-policy")]; }""",
        viewer.locator("iframe").get_attribute("src"),
    )
    assert headers == ["SAMEORIGIN", "frame-ancestors 'self'"]  # montrable dans Jabba, jamais ailleurs
    expect(viewer.get_by_role("link", name="Ouvrir à part ↗")).to_have_attribute("target", "_blank")
    viewer.get_by_role("button", name="✕ Fermer").click()
    expect(viewer).to_be_hidden()
    page.get_by_role("link", name="✍️ Remplir et signer").click(timeout=60000)
    expect(page.locator(".sign-slot")).to_have_count(2)
    page.get_by_role("button", name="✍️ Signer dans les cases (2)").click()
    expect(page.locator(".sign-slot")).to_have_count(0)
    expect(page.locator(".sign-item svg")).to_have_count(2)
    page.get_by_role("button", name="✒️ Parapher toutes les pages").click()  # pas encore de paraphe : on le dessine
    pad_box = page.locator("#dialog canvas").bounding_box()
    page.mouse.move(pad_box["x"] + 20, pad_box["y"] + pad_box["height"] * 0.7)
    page.mouse.down()
    for step in range(1, 6):
        page.mouse.move(pad_box["x"] + 20 + step * 25, pad_box["y"] + pad_box["height"] * (0.3 + 0.4 * (step % 2)))
    page.mouse.up()
    page.get_by_role("button", name="Utiliser ce paraphe").click()
    expect(page.locator(".sign-item svg")).to_have_count(3)  # une page : un paraphe en bas à droite
    page.get_by_role("button", name="Enregistrer une copie signée").click()
    expect(page.locator("h1")).to_have_text(f"{name} (signé)", timeout=30000)


def test_inner_screens_lean_on_the_back_bar(page):
    """Journal, Corbeille, Trier : le retour passe par la barre du haut (le parent déclaré), sans bouton « ← »
    en double dans l'en-tête."""
    go_to(page, "outils")
    page.locator('[data-enable="photos"], [data-card="photos"]').first.wait_for()
    if page.locator('[data-enable="photos"]').count():
        page.locator('[data-enable="photos"]').click()  # Trier est un écran de Photos
        expect(page.locator('[data-card="photos"]')).to_be_visible()
    for screen, parent in (("journal", "Système"), ("corbeille", "Fichiers"), ("trier", "Photos")):
        page.goto(page.root + "/#/" + screen)
        page.reload()
        expect(page.locator("#content a[hidden][data-parent]")).to_have_text(parent)
        expect(page.locator(".history-back")).to_be_visible()
        expect(page.locator("#content .header a.btn:not(.guide-q)")).to_have_count(0)


def test_guest_folder_fits_on_one_line(page):
    """Invités : chaque dossier partagé garde son nom, ses droits et sa croix sur une ligne, téléphone compris."""
    go_to(page, "invites")
    row = page.locator(".row.guest-folder").first
    expect(row.locator("select")).to_be_visible()
    tops = row.evaluate(
        "(row) => [row.querySelector('.name'), row.querySelector('select'), row.querySelector('[data-remove]')]"
        ".map((el) => Math.round(el.getBoundingClientRect().top / 20))"
    )
    assert max(tops) - min(tops) <= 1, tops


def test_a_button_waiting_for_the_server_shows_it(page):
    """Un bouton qui attend le serveur est marqué occupé (aria-busy) jusqu'à la réponse, sans code dans l'écran."""
    page.route("**/api/disks/health/check", lambda route: (time.sleep(1.2), route.continue_()))
    go_to(page, "disques")
    button = page.locator("#check-health")
    button.click()
    expect(button).to_have_attribute("aria-busy", "true")
    expect(page.locator("#check-health:not([aria-busy])")).to_be_visible(timeout=10000)
