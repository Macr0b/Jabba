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
