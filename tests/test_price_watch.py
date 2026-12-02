"""Veille des prix : lire le prix d'une page produit, garder l'historique, alerter (baisse, prix voulu, retour en stock)."""

import pytest

from services import price_parse, price_watch, shopping, workshop, workshop_loans, workshop_stock

JSON_LD = """<html><head><title>Fraise 6 mm | Outillage</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@graph": [{"@type": "WebPage"},
 {"@type": "Product", "name": "Fraise", "offers": {"@type": "Offer", "price": "12.90", "priceCurrency": "EUR",
  "availability": "https://schema.org/InStock"}}]}</script></head></html>"""
MICRODATA = '<div><span itemprop="price" content="1 249,00">1 249,00 €</span><link itemprop="availability" href="http://schema.org/OutOfStock"></div>'
META = '<meta property="product:price:amount" content="8,50"><meta property="product:price:currency" content="EUR">'


def test_reads_json_ld_microdata_then_meta():
    assert price_parse.parse(JSON_LD) == {
        "price": 12.9,
        "currency": "EUR",
        "in_stock": True,
        "title": "Fraise 6 mm | Outillage",
    }
    assert price_parse.parse(MICRODATA)["price"] == 1249.0 and price_parse.parse(MICRODATA)["in_stock"] is False
    assert price_parse.parse(META)["price"] == 8.5
    assert price_parse.parse("<p>rien</p>")["price"] is None


def test_numbers_in_both_styles():
    assert price_parse.number("1 234,56 €") == 1234.56
    assert price_parse.number("1,234.56") == 1234.56
    assert price_parse.number("12.90") == 12.9
    assert price_parse.number("1.234") == 1.234 and price_parse.number("1.234.567") == 1234567
    assert price_parse.number("gratuit") is None and price_parse.number(0) is None


def test_only_public_addresses(monkeypatch):
    def resolve(address):
        return lambda host, port: [(None, None, None, None, (address, port))]

    monkeypatch.setattr(price_watch.socket, "getaddrinfo", resolve("192.168.1.10"))
    assert not price_watch._public("https://box.example/")  # la box : jamais
    monkeypatch.setattr(price_watch.socket, "getaddrinfo", resolve("127.0.0.1"))
    assert not price_watch._public("http://localhost:8000/")
    monkeypatch.setattr(price_watch.socket, "getaddrinfo", resolve("100.64.0.3"))
    assert not price_watch._public("https://serveur.tailnet/")  # Tailscale non plus
    monkeypatch.setattr(price_watch.socket, "getaddrinfo", resolve("93.184.216.34"))
    assert price_watch._public("https://boutique.example/fraise")
    assert not price_watch._public("file:///etc/passwd")


@pytest.fixture
def shop(tmp_path, monkeypatch):
    for module, name in (
        (workshop, "atelier.json"),
        (workshop_stock, "atelier-stock.json"),
        (workshop_loans, "atelier-prets.json"),
        (price_watch, "veille-prix.json"),
        (shopping, "courses.json"),
    ):
        monkeypatch.setattr(module, "STATE_FILE", str(tmp_path / name))
    monkeypatch.setattr(price_watch.config, "DEMO", False)
    workshop.set_enabled(True)
    sent = []
    monkeypatch.setattr(price_watch.notifications, "send", lambda *a, **k: sent.append(a))
    pages = {}
    monkeypatch.setattr(price_watch, "_fetch", lambda url: pages[url])
    return pages, sent


def _offer(price, stock="InStock"):
    return f'<script type="application/ld+json">{{"@type": "Offer", "price": "{price}", "availability": "{stock}"}}</script>'


def test_drop_target_and_back_in_stock_alerts(shop):
    pages, sent = shop
    supplier = {"name": "Outillage", "url": "https://outillage.example/fraise", "target": "10 €"}
    item = workshop_stock.add_item({"name": "Fraise 6 mm", "suppliers": [supplier]})
    pages[supplier["url"]] = _offer("12.90")
    assert price_watch.watch() == []  # première lecture : rien à comparer
    pages[supplier["url"]] = _offer("12.50")
    assert price_watch.check(supplier["url"]) == []  # −3 % : sous le seuil de 5 %
    pages[supplier["url"]] = _offer("9.90")
    link = price_watch.watched()[0]
    events = price_watch.check(supplier["url"], link)
    assert events[0].startswith("Prix en baisse de 21 %") and events[1].startswith("Prix voulu atteint")
    pages[supplier["url"]] = _offer("9.90", "OutOfStock")
    price_watch.check(supplier["url"], link)
    pages[supplier["url"]] = _offer("9.90")
    assert price_watch.check(supplier["url"], link) == ["De retour en stock"]
    [view] = price_watch.summary()
    assert view["price"] == 9.9 and view["lowest"] == 9.9 and view["in_stock"] is True
    assert [point[1] for point in view["history"]] == [12.9, 12.5, 9.9, 9.9, 9.9]  # rupture, puis retour
    price_watch.check_item(item["id"])  # « Vérifier maintenant » : même prix, rien de plus
    assert len(sent) == 0  # check() seul n'envoie rien ; watch() et check_item() envoient


def test_unreadable_page_is_said_plainly(shop):
    pages, _ = shop
    supplier = {"name": "Site", "url": "https://site.example/p"}
    workshop_stock.add_item({"name": "Colle", "suppliers": [supplier]})
    pages[supplier["url"]] = "<p>pas de données produit</p>"
    price_watch.watch()
    assert price_watch.summary()[0]["error"] == "prix illisible sur cette page"


def test_shopping_picks_the_cheapest_supplier_in_stock(shop):
    pages, _ = shop
    shopping.set_enabled(True)
    cher = {"name": "Cher", "url": "https://cher.example/vis"}
    rupture = {"name": "Rupture", "url": "https://rupture.example/vis"}
    pas_cher = {"name": "Pas cher", "url": "https://pascher.example/vis"}
    workshop_stock.add_item({"name": "Vis", "quantity": 1, "threshold": 5, "suppliers": [cher, rupture, pas_cher]})
    pages.update({cher["url"]: _offer("9"), rupture["url"]: _offer("3", "OutOfStock"), pas_cher["url"]: _offer("5")})
    for supplier in (cher, rupture, pas_cher):
        price_watch.check(supplier["url"])
    [line] = shopping.overview()["stock"]
    assert line["store"] == "Pas cher" and line["seen_price"] == 5.0
