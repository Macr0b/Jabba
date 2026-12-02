"""L'entrée DNS du domaine tenue à jour par Jabba, chez le fournisseur du DNS : Cloudflare ou OVH.

Un seul fournisseur à la fois : enregistrer un jeton Cloudflare fait oublier la clé OVH (le DNS a
déménagé ; la clé reste à révoquer chez OVH, Réglages → Sécurité → Mes codes le rappelle). Chaque heure, si l'adresse
de la box a changé, l'entrée suit et une alerte le dit.

Sommaire :
  provider()           : "cloudflare", "ovh" ou None (personne ne règle le DNS)
  sync_now(settings)   : règle l'entrée tout de suite ; "cree" | "corrige" | "deja" | None (rien à faire)
  watch(now)           : chaque heure, si l'accès par le domaine est actif
  ERRORS               : les refus possibles des deux fournisseurs
"""

import time

from services import cloudflare_dns, notifications, ovh_dns

WATCH_SECONDS = 3600
ERRORS = (cloudflare_dns.CloudflareError, ovh_dns.OvhError)
NAMES = {"cloudflare": "Cloudflare", "ovh": "OVH"}
_STATE = {"last": 0.0}


def provider():
    if cloudflare_dns.is_ready():
        return "cloudflare"
    if ovh_dns.is_ready():
        return "ovh"
    return None


def sync_now(settings):
    from services import domain_access  # évite l'import circulaire (domain_access se sert de ce module)

    chosen = provider()
    if not chosen or not settings.get("active") or not settings.get("domain"):
        return None
    module = cloudflare_dns if chosen == "cloudflare" else ovh_dns
    return module.sync(settings["domain"], settings.get("prefix") or "cloud", domain_access.public_ip())


def watch(now=None):
    """Chaque heure : si l'adresse de la box a changé, l'entrée DNS suit (une alerte le dit)."""
    from services import domain_access

    now = now or time.time()
    if now - _STATE["last"] < WATCH_SECONDS or not provider():
        return None
    _STATE["last"] = now
    try:
        result = sync_now(domain_access.read())
    except ERRORS as error:
        notifications.send("security", "Domaine : DNS pas à jour", str(error), "/#/reglages?r=serveur", family="system")
        return None
    if result == "corrige":
        notifications.send(
            "updates",
            "Domaine : adresse de la box changée",
            f"Jabba a corrigé l'entrée DNS chez {NAMES[provider()]} ; le domaine suit dans l'heure.",
            "/#/reglages?r=serveur",
            family="system",
        )
    return result
