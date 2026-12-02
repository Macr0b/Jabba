"""Lire le prix et la disponibilité d'une page produit, comme la « Restock & Price Detection » de
changedetection.io : par les données que la boutique publie elle-même dans sa page, pas par des
sélecteurs fragiles.

Dans l'ordre : JSON-LD (schema.org Product / Offer / AggregateOffer, y compris dans @graph), puis
microdonnées (itemprop="price", itemprop="availability"), puis balises meta (product:price:amount,
og:price:amount, product:availability). Rien de trouvé : price None (« prix illisible sur cette page »).

Sommaire :
  parse(html)        : {"price", "currency", "in_stock", "title"} (None quand on ne sait pas)
  number(text)       : « 1 234,56 € » → 1234.56 ; « 1,234.56 » → 1234.56
  interne : _json_ld, _offers, _availability, _meta, _microdata, _first
"""

import html as html_lib
import json
import re

SCRIPT = re.compile(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)
META = re.compile(r"<meta\s[^>]*>", re.I)
ATTR = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')
ITEMPROP = re.compile(r"<[^>]*itemprop=[\"'](price|availability|priceCurrency)[\"'][^>]*>([^<]{0,60})", re.I)
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
IN_STOCK = ("instock", "in stock", "en stock", "disponible", "limitedavailability", "onlineonly", "instoreonly")
OUT_OF_STOCK = ("outofstock", "out of stock", "soldout", "rupture", "discontinued", "indisponible", "backorder")


def number(text):
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text) if text > 0 else None
    cleaned = re.sub(r"[^\d,.]", "", str(text or ""))
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:  # le dernier séparateur est celui des décimales
        decimal = "," if cleaned.rfind(",") > cleaned.rfind(".") else "."
        cleaned = cleaned.replace("." if decimal == "," else ",", "").replace(decimal, ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".") if len(cleaned.split(",")[-1]) <= 2 else cleaned.replace(",", "")
    elif cleaned.count(".") > 1:
        cleaned = cleaned.replace(".", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if value > 0 else None


def _availability(value):
    text = str(value or "").lower().replace("https://schema.org/", "").replace("http://schema.org/", "")
    if any(word in text for word in OUT_OF_STOCK):
        return False
    if any(word in text for word in IN_STOCK):
        return True
    return None


def _offers(node, found):
    """Parcourt le JSON-LD et garde chaque offre (ou produit) qui donne un prix."""
    if isinstance(node, list):
        for child in node:
            _offers(child, found)
        return
    if not isinstance(node, dict):
        return
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    price = node.get("price", node.get("lowPrice"))
    if price is None and isinstance(node.get("priceSpecification"), dict):
        price = node["priceSpecification"].get("price")
    if any(k in ("Offer", "AggregateOffer", "Product") for k in kinds) and number(price):
        found.append(
            {
                "price": number(price),
                "currency": node.get("priceCurrency") or "",
                "in_stock": _availability(node.get("availability")),
            }
        )
    for key in ("@graph", "offers", "mainEntity", "itemOffered"):
        if key in node:
            _offers(node[key], found)


def _json_ld(page):
    found = []
    for block in SCRIPT.findall(page):
        try:
            _offers(json.loads(html_lib.unescape(block.strip()), strict=False), found)
        except ValueError:
            continue
    return found[0] if found else None


def _meta(page):
    values = {}
    for tag in META.findall(page):
        attrs = {m.group(1).lower(): m.group(3) if m.group(3) is not None else m.group(4) for m in ATTR.finditer(tag)}
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        if key and "content" in attrs:
            values.setdefault(key, attrs["content"])
    price = _first(values, ("product:price:amount", "og:price:amount", "price"))
    if not number(price):
        return None
    return {
        "price": number(price),
        "currency": _first(values, ("product:price:currency", "og:price:currency", "pricecurrency")) or "",
        "in_stock": _availability(_first(values, ("product:availability", "og:availability", "availability"))),
    }


def _first(values, keys):
    return next((values[key] for key in keys if values.get(key)), None)


def _microdata(page):
    values = {}
    for match in ITEMPROP.finditer(page):
        tag, text = match.group(0), match.group(2)
        attrs = {m.group(1).lower(): m.group(3) if m.group(3) is not None else m.group(4) for m in ATTR.finditer(tag)}
        values.setdefault(match.group(1).lower(), attrs.get("content") or attrs.get("href") or text)
    if not number(values.get("price")):
        return None
    return {
        "price": number(values["price"]),
        "currency": values.get("pricecurrency", ""),
        "in_stock": _availability(values.get("availability")),
    }


def parse(page):
    page = page or ""
    result = _json_ld(page) or _microdata(page) or _meta(page) or {"price": None, "currency": "", "in_stock": None}
    if result["in_stock"] is None:  # la disponibilité peut être ailleurs que le prix
        result["in_stock"] = (_microdata(page) or _meta(page) or {}).get("in_stock")
    title = TITLE.search(page)
    result["title"] = html_lib.unescape(re.sub(r"\s+", " ", title.group(1))).strip()[:200] if title else ""
    return result
