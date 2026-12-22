"""Photos › À imprimer : une sélection créée, des photos cochées dans leur dossier, le nombre de tirages réglé,
puis la sélection copiée sur la clé de démo ; supprimer la sélection ne touche à aucune photo."""

import re
import urllib.parse
import uuid

from playwright.sync_api import expect
from test_screens import go_to, test_photos_first_steps_and_copy_to_a_key


def _two_photos(page, tmp_path, folder):
    from PIL import Image

    page.evaluate(
        """async (path) => { await fetch("/api/files/folder", {method: "POST",
           headers: {"X-Jabba": "1", "Content-Type": "application/json"}, body: JSON.stringify({path})}); }""",
        folder,
    )
    width = folder.rsplit(" ", 1)[1]
    for name, color in (("phare", 40), ("port", 200)):
        Image.new("RGB", (64, 48), (color, int(width, 16) % 256, 90)).save(tmp_path / f"{name}-{width}.jpg")
    page.goto(page.root + "/#/fichiers?chemin=" + urllib.parse.quote(folder))
    page.set_input_files("#choices", [str(tmp_path / f"{name}-{width}.jpg") for name in ("phare", "port")])
    expect(page.locator(".item")).to_have_count(2)
    page.evaluate(
        """async () => { await fetch("/api/photos/prepare", {method: "POST", headers: {"X-Jabba": "1"}}); }"""
    )


def test_print_selection_from_folder_to_key(page, tmp_path):
    test_photos_first_steps_and_copy_to_a_key(page)  # Photos activé, son dossier choisi
    width = uuid.uuid4().hex[:6]  # deux téléphones ont la même largeur d'écran : un nom à part pour chaque essai
    album = f"Tirages {width}"
    _two_photos(page, tmp_path, f"/Films et séries/Photos/{album}")
    go_to(page, "photos")
    page.get_by_role("tab", name="Partager").click()
    page.get_by_role("link", name="Ouvrir À imprimer").click()
    page.locator("#print-new").click()
    page.locator("dialog[open] input[name=field]").fill(f"Mamie {width}")
    page.get_by_role("button", name="Créer").click()
    expect(page.get_by_role("heading", name=f"Mamie {width}")).to_be_visible()
    expect(page.locator("#print-key")).to_have_count(0)  # rien à copier tant que la sélection est vide
    page.locator("#print-add").click()
    page.locator("dialog[open] [data-go]", has_text=album).click()
    expect(page.locator("dialog[open] .print-pick")).to_have_count(2, timeout=20000)
    page.locator("dialog[open] .print-pick", has_text=f"phare-{width}.jpg").locator("input").check()
    page.locator("dialog[open] .print-pick", has_text=f"port-{width}.jpg").locator("input").check()
    page.get_by_role("button", name="Ajouter (2)").click()
    expect(page.locator(".print-item")).to_have_count(2)
    phare = page.locator(".print-item", has_text=f"phare-{width}.jpg")
    phare.get_by_role("button", name="Un tirage de plus").click()
    expect(phare.locator("output")).to_have_text("2")
    expect(page.locator(".subtitle")).to_contain_text("2 photo(s) · 3 tirage(s)")
    page.locator(".print-item", has_text=f"port-{width}.jpg").get_by_role("button", name="Retirer").click()
    expect(page.locator(".print-item")).to_have_count(1)
    page.locator("#print-key").click()
    dialog = page.locator("dialog[open]")
    expect(dialog).to_contain_text("Jabba - À imprimer")
    dialog.get_by_role("button", name="Copier").click()
    expect(dialog).to_contain_text("Copie vérifiée", timeout=20000)
    dialog.get_by_role("button", name="Fermer").click()
    # la liste des sélections, puis la suppression : la photo reste dans son dossier
    go_to(page, "imprimer")
    expect(page.locator(".print-list-card", has_text=f"Mamie {width}")).to_contain_text("1 photo(s) · 2 tirage(s)")
    page.locator(".print-list-card", has_text=f"Mamie {width}").click()
    page.locator(".print-actions [data-menu]").click()
    page.get_by_role("menuitem", name="Supprimer la sélection").click()
    page.locator("dialog[open]").get_by_role("button", name="Supprimer").click()
    expect(page).to_have_url(re.compile(r"#/imprimer$"))  # revenu à la liste avant d'aller ailleurs
    expect(page.locator(".print-list-card", has_text=f"Mamie {width}")).to_have_count(0)
    page.goto(page.root + "/#/fichiers?chemin=" + urllib.parse.quote(f"/Films et séries/Photos/{album}"))
    expect(page.locator(".item")).to_have_count(2)
