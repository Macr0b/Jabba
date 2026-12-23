"""Menu ••• › Réglages d'un outil (super admin) : les inscriptions de Vaultwarden se lisent dans sa carte."""

from playwright.sync_api import expect
from test_screens import go_to


def test_vaultwarden_settings_panel(page):
    go_to(page, "outils")
    card = page.locator("article.tool", has=page.locator('[data-menu="vaultwarden"]'))
    card.locator('[data-menu="vaultwarden"]').click()
    card.get_by_role("menuitem", name="Réglages").click()
    panel = card.locator(".tool-panel")
    switch = panel.get_by_role("switch", name="Inscriptions ouvertes")
    expect(switch).to_be_visible()
    expect(panel).to_contain_text("Ferme-les une fois ton compte créé")
    expect(panel.get_by_role("switch", name="Mise à jour automatique")).to_have_attribute("aria-checked", "true")


def test_every_tool_can_leave_automatic_updates(page):
    """Tout outil a « Réglages » avec sa mise à jour automatique ; l'éteindre ne coupe que cet outil."""
    go_to(page, "outils")
    card = page.locator("article.tool", has=page.locator('[data-menu="nextcloud"]'))
    card.locator('[data-menu="nextcloud"]').click()
    card.get_by_role("menuitem", name="Réglages").click()
    switch = card.locator(".tool-panel").get_by_role("switch", name="Mise à jour automatique")
    expect(switch).to_have_attribute("aria-checked", "true")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    expect(card.locator(".tool-panel")).to_contain_text("Jabba te prévient quand une nouvelle version sort")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "true")


def test_settings_card_turns_automatic_updates_on_and_off(page):
    go_to(page, "reglages?r=serveur")
    card = page.locator("#maj-outils")
    switch = card.get_by_role("switch", name="Mettre à jour les outils tout seul")
    expect(switch).to_have_attribute("aria-checked", "true")
    expect(card).to_contain_text("Trois jours après la sortie d'une version")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "true")
