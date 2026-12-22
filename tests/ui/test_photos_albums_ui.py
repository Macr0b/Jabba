"""Photos › Albums partagés : sans Nextcloud, une seule chose à faire (l'Établi) ; avec, on choisit l'album dans
Photos, on crée le groupe « Famille » d'un geste, on choisit « proposer des photos », et l'album s'affiche avec
de quoi arrêter le partage. Nextcloud est imité (la démo n'en a pas) ; le service est testé à part."""

import json
import uuid

from playwright.sync_api import expect
from test_photos_print_ui import _two_photos
from test_screens import go_to, test_photos_first_steps_and_copy_to_a_key

CLOUD = {
    "state": "ok",
    "rank": "super",
    "groups": [{"id": "membres"}],
    "all": "membres",
    "ranks": [],
    "ranks_enabled": False,
}


def test_without_nextcloud_one_action(page):
    test_photos_first_steps_and_copy_to_a_key(page)
    go_to(page, "photos")
    page.get_by_role("tab", name="Partager").click()
    card = page.locator("#photos-albums")
    expect(card).to_contain_text("ajoute d'abord Nextcloud")
    expect(card.locator("button")).to_have_count(0)


def test_share_an_album_with_a_new_group(page, tmp_path):
    test_photos_first_steps_and_copy_to_a_key(page)
    name = uuid.uuid4().hex[:6]
    _two_photos(page, tmp_path, f"/Films et séries/Photos/Famille {name}")
    shared = []
    sent = {}

    def albums(route):
        if route.request.method == "POST":
            sent.update(json.loads(route.request.post_data))
            shared.append(
                {
                    "pair": "p1",
                    "album": sent["album"],
                    "group": sent["group"],
                    "mode": sent["mode"],
                    "deposits": "À ranger/x - ajouter des photos",
                    "missing": False,
                }
            )
            return route.fulfill(body=json.dumps(shared[-1]), content_type="application/json")
        modes = {"view": "Voir", "contribute": "Voir et ajouter des photos"}
        route.fulfill(body=json.dumps({"albums": shared, "modes": modes}), content_type="application/json")

    page.route("**/api/cloud", lambda route: route.fulfill(body=json.dumps(CLOUD), content_type="application/json"))
    page.route("**/api/cloud/groups", lambda route: route.fulfill(body='{"ok": true}', content_type="application/json"))
    page.route("**/api/photos/albums", albums)
    go_to(page, "photos")
    page.get_by_role("tab", name="Partager").click()
    page.locator("#photos-albums").get_by_role("button", name="Partager un album").click()
    dialog = page.locator("dialog[open]")
    expect(dialog.get_by_role("button", name="Partager ce dossier")).to_be_disabled()  # la racine ne se partage pas
    expect(dialog.locator("[data-go]", has_text="À ranger")).to_have_count(0)
    dialog.locator("[data-go]", has_text=f"Famille {name}").click()
    dialog.get_by_role("button", name="Partager ce dossier").click()
    page.get_by_role("button", name=f"Nouveau groupe « Famille {name} »…").click()
    page.locator("dialog[open] input[name=field]").fill("Famille")
    page.get_by_role("button", name="Créer").click()
    page.get_by_role("button", name="Voir l'album et y proposer des photos (tu les tries avant)").click()
    row = page.locator(".album-row")
    expect(row).to_contain_text(f"Famille {name}")
    expect(row).to_contain_text("Voir et ajouter des photos")
    assert sent == {"album": f"Famille {name}", "group": "Famille", "mode": "contribute"}
    expect(row.get_by_role("button", name="Arrêter")).to_be_visible()


def test_the_guide_opens_the_right_tab(page):
    """« Montre-moi » dans le Guide : l'endroit est dans un onglet caché, l'onglet s'ouvre."""
    test_photos_first_steps_and_copy_to_a_key(page)  # Photos s'ouvre sur un autre onglet
    page.goto(page.root + "/#/aide?f=photos-albums")
    page.locator("#guide-show").click()
    expect(page.locator("#photos-albums")).to_be_visible()
    expect(page.get_by_role("tab", name="Partager")).to_have_attribute("aria-selected", "true")
