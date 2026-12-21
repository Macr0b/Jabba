"""Double vérification dans le navigateur : visage simulé (authentificateur virtuel de Chromium) et appli d'authentification."""

import os
import sys
import time

import pytest
from playwright.sync_api import expect
from ui_tools import wait_until

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "app"))
from security import totp  # noqa: E402


@pytest.fixture
def localhost_page(browser, jabba_app):
    """Une page sur « localhost » (une clé d'accès refuse une adresse IP), avec un visage simulé."""
    pw, b = browser
    ctx = b.new_context(viewport={"width": 1280, "height": 800}, permissions=["clipboard-read", "clipboard-write"])
    p = ctx.new_page()
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None)
    cdp = ctx.new_cdp_session(p)
    cdp.send("WebAuthn.enable")
    cdp.send(
        "WebAuthn.addVirtualAuthenticator",
        {
            "options": {
                "protocol": "ctap2",
                "transport": "internal",
                "hasResidentKey": True,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        },
    )
    p.root = jabba_app.replace("127.0.0.1", "localhost")
    yield p
    # On retire tout, pour que les autres tests se connectent avec le seul mot de passe. Les clés de la réponse
    # sont vérifiées : un nettoyage qui ne trouve rien à retirer laisserait la double vérification aux tests suivants.
    left = p.evaluate(
        """async () => {
          const h = {"X-Jabba": "1"};
          const state = await (await fetch("/api/two-factor")).json();
          if (!("keys" in state) || !("app" in state)) return "réponse inattendue : " + Object.keys(state).join(", ");
          for (const key of state.keys) await fetch(`/api/two-factor/key/${key.id}/remove`, {method: "POST", headers: h});
          if (state.app) await fetch("/api/two-factor/app/remove", {method: "POST", headers: h});
          const after = await (await fetch("/api/two-factor")).json();
          return after.keys.length || after.app ? "encore active" : "";
        }"""
    )
    ctx.close()
    assert not left, "Double vérification pas retirée après le test : " + left
    assert not errors, "Erreurs JavaScript : " + " | ".join(errors)


def log_in(p):
    p.goto(f"{p.root}/?r={time.time()}#/reglages?r=securite")  # vraie recharge, même après une déconnexion
    p.wait_for_selector("#login", state="attached")
    p.evaluate("document.querySelector('#login').click()")
    window = p.locator("dialog[open]")
    # la fenêtre affiche bien son texte et ses boutons (régression corrigée en 0.13.0)
    expect(window.locator("p").first).to_contain_text("La connexion reste mémorisée 30 jours")
    expect(window.locator("button.link")).to_have_text("Mot de passe oublié ?")
    expect(window.locator("button.btn-primary")).to_have_text("Continuer")
    p.fill("input[name=username]", "serveur-demo")
    p.fill("input[name=password]", "demo-mot-de-passe")
    # on attend la réponse : la fenêtre se ferme avant, et recharger trop tôt couperait la connexion
    with p.expect_response(lambda r: "/api/admin/login" in r.url):
        p.press("input[name=password]", "Enter")


def test_face_id_and_app(localhost_page):
    p = localhost_page
    log_in(p)
    wait_until(p, "!document.querySelector('dialog[open]')")
    p.goto(p.root + "/#/reglages?r=securite")
    expect(p.locator("#double h2")).to_have_text("Double vérification")

    # visage simulé
    p.click("#add-key")
    expect(p.locator("dialog[open] input[name=name]")).to_have_value(
        "Mac" if "Macintosh" in p.evaluate("navigator.userAgent") else "Clé d'accès"
    )
    p.fill("dialog[open] input[name=name]", "Ordinateur de test")
    p.click("dialog[open] button.btn-primary")
    expect(p.locator("dialog[open] .recovery-codes li")).to_have_count(10)
    p.click("dialog[open] button.btn-primary")
    expect(p.locator("#double")).to_contain_text("Ordinateur de test")
    expect(p.locator("#double")).to_contain_text("10 restants")

    # appli d'authentification
    p.click("#add-app")
    expect(p.locator("dialog[open] img.qr-two-factor")).to_be_visible()
    wait_until(p, "document.querySelector('dialog[open] img.qr-two-factor').naturalWidth > 0")
    secret = p.locator("dialog[open] .key-text").inner_text().replace(" ", "")
    p.fill("#app-code", "000000")
    p.click("dialog[open] button.btn-primary")
    expect(p.locator(".toast").last).to_contain_text("Code incorrect")
    p.fill("#app-code", totp.code_at(secret, time.time()))
    p.click("dialog[open] button.btn-primary")
    wait_until(p, "!document.querySelector('dialog[open]')")
    expect(p.locator("#double")).to_contain_text("Appli d'authentification")
    expect(p.locator("#add-app")).to_have_count(0)

    # déconnexion, puis connexion avec le visage simulé
    p.evaluate("fetch('/api/admin/logout', {method: 'POST', headers: {'X-Jabba': '1'}})")
    p.wait_for_timeout(300)
    log_in(p)
    expect(p.locator("dialog[open] h2")).to_have_text("Deuxième vérification")
    expect(p.locator("#other-code")).to_have_text("Utiliser un code de secours")
    p.click("#with-key")
    wait_until(p, "!document.querySelector('dialog[open]')")
    p.wait_for_timeout(500)
    p.goto(p.root + "/#/reglages?r=securite")
    expect(p.locator("#who")).to_contain_text("serveur-demo")

    # puis avec l'appli : le code du créneau suivant (celui d'avant a servi)
    p.evaluate("fetch('/api/admin/logout', {method: 'POST', headers: {'X-Jabba': '1'}})")
    p.wait_for_timeout(300)
    log_in(p)
    expect(p.locator("dialog[open] h2")).to_have_text("Deuxième vérification")
    p.fill("#two-factor-code", totp.code_at(secret, time.time() + 30))
    p.click("dialog[open] button[value=yes]")
    wait_until(p, "!document.querySelector('dialog[open]')")
    p.wait_for_timeout(500)
    p.goto(p.root + "/#/reglages?r=securite")
    expect(p.locator("#double")).to_contain_text("Active")
