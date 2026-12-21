"""Disques › Miroir : la carte n'apparaît qu'avec un miroir (la démo en a un, en bonne santé)."""

from playwright.sync_api import expect
from test_screens import go_to


def test_mirror_card_shows_both_disks(page):
    go_to(page, "disques")
    card = page.locator("#mirror-card")
    expect(card).to_be_visible()
    expect(card).to_contain_text("Tout va bien")
    expect(card.locator(".mirror > .mirror-members > .mirror-member")).to_have_count(2)
    # un miroir en bonne santé : pas de « Retirer » en vue, seulement dans « Un disque faiblit ? »
    expect(card.locator(".mirror > .mirror-members [data-retire]")).to_have_count(0)
    card.locator(".mirror-weak summary").click()
    expect(card.locator(".mirror-weak [data-retire]")).to_have_count(2)
    expect(card.locator(".mirror-replace")).to_have_count(0)  # rien à remplacer
