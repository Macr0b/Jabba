"""Veille des prix (dans la mémoire d'atelier) : Jabba relit chaque jour les liens fournisseurs du stock.

Inspirée de Keepa (un historique du prix, un « prix voulu » qui déclenche une alerte, et une alerte
quand le produit revient en stock) et de changedetection.io (le prix lu dans les données que la boutique
publie, services/price_parse.py ; un seuil en % pour ignorer les petites variations).
Rien à régler : chaque fournisseur avec un lien est surveillé. Alertes :
  - baisse de prix de 5 % ou plus ;
  - prix voulu atteint (champ « Prix voulu » du fournisseur) ;
  - retour en stock.
Sécurité : seulement http(s), vers une adresse publique (jamais le réseau de la maison ni le serveur),
redirections vérifiées une à une, 3 Mo au plus, 20 s au plus.

Fichier : veille-prix.json → {"links": {url: {history: [{at, price, in_stock}], checked, error, currency, title}}}

Sommaire :
  DROP_PERCENT, CHECK_EVERY, PER_ROUND
  watched()                 : les liens à surveiller (article, fournisseur, lien, prix voulu)
  summary()                 : pour chaque lien : prix, variation, plus bas, dispo, historique, erreur
  views()                   : la même chose, par lien seulement
  check(url, link)          : lit la page maintenant ; renvoie les alertes à envoyer
  check_item(item_id)       : « Vérifier maintenant » sur la fiche d'un article
  watch()                   : la surveillance (quelques liens à la fois, chacun une fois par jour)
  interne : _read, _write, _public, _fetch, _view, _events, _tell, _money
"""

import ipaddress
import os
import socket
import threading
import time
from urllib.parse import urljoin, urlparse

import httpx

import config
from services import json_files, notifications, price_parse, workshop, workshop_stock

STATE_FILE = os.path.join(workshop.DATA_DIR, "veille-prix.json")
DROP_PERCENT = 5
CHECK_EVERY = 24 * 3600
PER_ROUND = 6
MAX_BYTES = 3 * 1024 * 1024
MAX_POINTS = 120
USER_AGENT = "Mozilla/5.0 (compatible; Jabba/1.0; veille des prix d'un atelier)"
_lock = threading.Lock()


def _read():
    state = json_files.load(STATE_FILE, {}) or {}
    state.setdefault("links", {})
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


def watched():
    links = []
    for item in workshop_stock.overview()["items"]:
        for supplier in item.get("suppliers", []):
            if supplier.get("url", "").startswith(("http://", "https://")):
                links.append(
                    {
                        "item": item["id"],
                        "name": item["name"],
                        "supplier": supplier.get("name") or urlparse(supplier["url"]).hostname,
                        "url": supplier["url"],
                        "target": price_parse.number(supplier.get("target")),
                    }
                )
    return links


# ---------------------------------------------------------------- lecture de la page
def _public(url):
    """Vrai si le lien mène à une adresse publique (pas la box, pas le serveur, pas Tailscale)."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except OSError:
        return False
    return bool(addresses) and all(ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses)


def _fetch(url):
    """Le HTML de la page, en suivant au plus 5 redirections vérifiées ; ValueError avec la raison sinon."""
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5", "Accept": "text/html"}
    for _ in range(6):
        if not _public(url):
            raise ValueError("adresse refusée (pas une page publique)")
        with httpx.stream("GET", url, headers=headers, timeout=20, follow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get("location", ""))
                continue
            if response.status_code >= 400:
                raise ValueError(f"la page répond {response.status_code}")
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    break
            return body.decode(response.encoding or "utf-8", errors="replace")
    raise ValueError("trop de redirections")


# ---------------------------------------------------------------- historique et alertes
def _money(value, currency):
    symbol = {"EUR": "€", "USD": "$", "GBP": "£", "": "€"}.get(currency.upper(), currency)
    return f"{value:,.2f}".replace(",", " ").replace(".", ",") + f" {symbol}"


def _events(before, after, link):
    """Ce qui mérite une alerte entre deux lectures."""
    events = []
    old, new = before.get("price"), after.get("price")
    if old and new and new <= old * (1 - DROP_PERCENT / 100):
        percent = round(100 * (old - new) / old)
        events.append(
            f"Prix en baisse de {percent} % : {_money(old, after['currency'])} → {_money(new, after['currency'])}"
        )
    target = link.get("target")
    if target and new and new <= target and not (old and old <= target):
        events.append(
            f"Prix voulu atteint : {_money(new, after['currency'])} (voulu : {_money(target, after['currency'])})"
        )
    if before.get("in_stock") is False and after.get("in_stock") is True:
        events.append("De retour en stock")
    return events


def check(url, link=None):
    link = link or {"url": url}
    try:
        found = price_parse.parse(_fetch(url))
        error = "" if found["price"] else "prix illisible sur cette page"
    except (httpx.HTTPError, ValueError) as problem:
        found, error = (
            {"price": None, "currency": "", "in_stock": None, "title": ""},
            str(problem) or "page injoignable",
        )
    with _lock:
        state = _read()
        entry = state["links"].setdefault(url, {"history": []})
        before = entry["history"][-1] if entry["history"] else {}
        entry.update(checked=time.time(), error=error)
        if found["price"] or found["in_stock"] is not None:
            entry.update(currency=found["currency"] or entry.get("currency", ""), title=found["title"])
            point = {"at": time.time(), "price": found["price"], "in_stock": found["in_stock"]}
            if (before.get("price"), before.get("in_stock")) == (point["price"], point["in_stock"]):
                before["at"] = point["at"]  # même prix : on ne garde que la date
            else:
                entry["history"] = (entry["history"] + [point])[-MAX_POINTS:]
        events = _events(before, {**found, "currency": entry.get("currency", "")}, link) if not error else []
        _write(state)
    return events


def _tell(link, events):
    for event in events:
        notifications.send(
            "workshop",
            f"{link['name']} chez {link['supplier']}",
            event,
            f"/#/atelier?article={link['item']}",
            family="workshop",
        )


def check_item(item_id):
    workshop_stock.item(item_id)  # KeyError si l'article n'existe pas
    for link in watched():
        if link["item"] == item_id:
            _tell(link, check(link["url"], link))
    return summary()


def _view(entry):
    history = entry.get("history", [])
    prices = [point["price"] for point in history if point["price"]]
    last = history[-1] if history else {}
    previous = next((p["price"] for p in reversed(history[:-1]) if p["price"]), None)
    change = round(100 * (last["price"] - previous) / previous) if last.get("price") and previous else None
    return {
        "price": last.get("price"),
        "currency": entry.get("currency", ""),
        "in_stock": last.get("in_stock"),
        "change": change,
        "lowest": min(prices) if prices else None,
        "checked": entry.get("checked"),
        "error": entry.get("error", ""),
        "history": [[round(point["at"]), point["price"]] for point in history if point["price"]][-60:],
    }


def views():
    """Ce qui a été lu, par lien (pour les Courses : choisir le fournisseur le moins cher)."""
    return {url: _view(entry) for url, entry in _read()["links"].items()}


def summary():
    links = _read()["links"]
    return [{**link, **_view(links.get(link["url"], {}))} for link in watched()]


def watch():
    """Quelques liens à la fois (les plus anciens d'abord), chacun une fois par jour."""
    if config.DEMO or not workshop.is_enabled():
        return []
    links = _read()["links"]
    due = [link for link in watched() if time.time() - links.get(link["url"], {}).get("checked", 0) >= CHECK_EVERY]
    due.sort(key=lambda link: links.get(link["url"], {}).get("checked", 0))
    sent = []
    for link in due[:PER_ROUND]:
        events = check(link["url"], link)
        _tell(link, events)
        sent += events
    return sent
