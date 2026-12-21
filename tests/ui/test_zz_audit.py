"""Audit des règles d'ergonomie de Jabba, écran par écran, sur ordinateur et sur téléphone (dernier fichier des
essais de l'interface : il ajoute les outils de l'Établi pour voir leurs écrans).

Les règles (voir CLAUDE.md, « Ergonomie ») :
- rien ne déborde : pas de défilement de côté, aucun élément qui sort de l'écran ;
- un titre (h1) par écran, et son bouton « ? » vers la fiche du Guide ;
- dans un écran à onglets, les boutons vivent sous les onglets : aucun bouton principal dans l'en-tête ;
- un seul bouton principal visible à la fois (les petits boutons d'une ligne, comme « Accepter », à part) ;
- un écran vide n'affiche pas de compteurs à zéro.

Sommaire :
  SCREENS, NO_GUIDE   : les écrans audités ; ceux sans fiche du Guide (le Guide lui-même, Plus)
  audit(page)         : les écarts de l'écran affiché
  test_*              : l'ajout des outils, puis l'audit de chaque écran
"""

import pytest
from playwright.sync_api import expect
from test_screens import go_to

SCREENS = (
    "accueil fichiers photos videotheque atelier papiers courses taches veille outils disques sauvegardes "
    "nuage utilisateurs invites systeme reglages journal corbeille favoris connecter plus aide imprimer"
).split()
NO_GUIDE = {"aide", "plus", "journal"}
TOOLS = ("atelier", "courses", "taches", "videotheque", "veille", "papiers", "photos")

AUDIT_SCRIPT = """() => {
  const gaps = [];
  const visible = (el) => el.offsetParent !== null && el.getClientRects().length > 0;
  const width = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > width + 1) gaps.push("défilement de côté");
  document.querySelectorAll("#content *").forEach((el) => {
    if (!visible(el) || el.closest("[hidden], dialog, pre, table")) return;
    // dans une rangée qu'on fait glisser exprès (onglets, grilles) : voulu
    for (let up = el.parentElement; up && up.id !== "content"; up = up.parentElement)
      if (["auto", "scroll"].includes(getComputedStyle(up).overflowX)) return;
    const box = el.getBoundingClientRect();
    if (box.width > 0 && box.right > width + 1 && getComputedStyle(el).position !== "fixed")
      gaps.push("déborde : " + (el.id ? "#" + el.id : el.className || el.tagName));
  });
  const content = document.querySelector("#content");
  if (!content.querySelector("h1")) gaps.push("pas de titre");
  const tabs = content.querySelector(".subtabs");
  if (tabs && [...content.querySelectorAll(":scope > .header .btn-primary")].some(visible))
    gaps.push("bouton principal dans l'en-tête d'un écran à onglets");
  const primaries = [...content.querySelectorAll(".btn-primary:not(.btn-small)")].filter(visible);
  if (primaries.length > 1) gaps.push("plusieurs boutons principaux : " + primaries.map((b) => b.textContent.trim()).join(" / "));
  content.querySelectorAll(".tool-counters").forEach((box) => {
    const numbers = [...box.querySelectorAll("strong, .counter-value, b")].map((n) => parseInt(n.textContent, 10));
    if (numbers.length && numbers.every((n) => n === 0) && visible(box)) gaps.push("compteurs tous à zéro");
  });
  return [...new Set(gaps)].slice(0, 8);
}"""


def audit(page):
    return page.evaluate(AUDIT_SCRIPT)


def test_0_add_the_tools(page):
    """Les outils de l'Établi, ajoutés pour voir leurs écrans (la démo les démarre vides)."""
    go_to(page, "outils")
    for tool in TOOLS:
        page.evaluate(
            "id => fetch('/api/workbench/' + id + '/install', {method: 'POST', headers: {'X-Jabba': '1'}})", tool
        )
    page.wait_for_timeout(1500)


@pytest.mark.parametrize("screen", SCREENS)
def test_screen_follows_the_rules(page, screen):
    go_to(page, screen)
    expect(page.locator("#content h1").first).to_be_visible()
    page.wait_for_timeout(700)  # les morceaux chargés après coup (santé, compteurs…)
    gaps = audit(page)
    if screen not in NO_GUIDE and not page.locator("#content .guide-q").count():
        gaps.append("pas de bouton « ? » vers le Guide")
    assert not gaps, f"{screen} ({page.device}) : " + " ; ".join(gaps)
