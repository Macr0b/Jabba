"""Aller chercher une page web publique sans danger (veille des prix, veille des pages).

Seulement http(s), vers une adresse publique : jamais la box, le serveur, le réseau de la maison ni
Tailscale (sinon une page surveillée pourrait servir à fouiller la maison). Les redirections sont
vérifiées une à une (une page publique ne peut pas renvoyer vers la box), la taille et la durée sont
limitées.

Sommaire :
  USER_AGENT, MAX_BYTES, TIMEOUT
  public(url)          : vrai si l'adresse mène à une adresse publique
  fetch(url)           : le HTML de la page (ValueError avec la raison sinon)
  probe(url)           : le site répond-il ? {ok, status, ms, error} (pour « en ligne ou pas »)
  interne : _open
"""

import contextlib
import ipaddress
import socket
import time
from urllib.parse import urljoin, urlparse

import httpx

USER_AGENT = "Mozilla/5.0 (compatible; Jabba/1.0; veille)"
MAX_BYTES = 3 * 1024 * 1024
TIMEOUT = 20
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5", "Accept": "text/html,*/*"}


def public(url):
    """Vrai si le lien mène à une adresse publique (pas la box, pas le serveur, pas Tailscale)."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except OSError:
        return False
    return bool(addresses) and all(ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses)


@contextlib.contextmanager
def _open(url):
    """La réponse finale, après au plus 5 redirections vérifiées une à une."""
    for _ in range(6):
        if not public(url):
            raise ValueError("adresse refusée (pas une page publique)")
        with httpx.stream("GET", url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get("location", ""))
                continue
            yield response
            return
    raise ValueError("trop de redirections")


def fetch(url):
    """Le HTML de la page ; ValueError avec la raison sinon."""
    with _open(url) as response:
        if response.status_code >= 400:
            raise ValueError(f"la page répond {response.status_code}")
        body = b""
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                break
        return body.decode(response.encoding or "utf-8", errors="replace")


def probe(url):
    """Le site répond-il ? Un code d'erreur (500…) ou pas de réponse : non. Le temps est celui de la réponse."""
    start = time.monotonic()
    try:
        with _open(url) as response:
            ms = round((time.monotonic() - start) * 1000)
            ok = response.status_code < 400
            return {
                "ok": ok,
                "status": response.status_code,
                "ms": ms,
                "error": "" if ok else f"répond {response.status_code}",
            }
    except ValueError as error:
        return {"ok": False, "status": None, "ms": None, "error": str(error)}
    except httpx.HTTPError as error:
        reason = "trop long à répondre" if isinstance(error, httpx.TimeoutException) else "ne répond pas"
        return {"ok": False, "status": None, "ms": None, "error": reason}
