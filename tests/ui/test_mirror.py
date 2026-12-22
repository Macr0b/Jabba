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


def test_raid6_offered_with_two_free_disks(page):
    """Deux disques libres (la démo en a) : la carte propose le RAID 6, dit ce qu'on gagne, ce que ça coûte, et
    demande confirmation avant de vider les deux disques."""
    go_to(page, "disques")
    grow = page.locator("#mirror-card .mirror-grow")
    expect(grow).to_contain_text("deux pannes en même temps")
    expect(grow).to_contain_text("/dev/sdd (baie 3) et /dev/sde (baie 4)")
    expect(grow).to_contain_text("pas une sauvegarde")
    grow.get_by_role("button", name="Passer en RAID 6…").click()
    dialog = page.locator("#dialog")
    expect(dialog).to_contain_text("Les deux disques libres sont vidés")
    dialog.get_by_role("button", name="Annuler").click()
    expect(dialog).to_be_hidden()
