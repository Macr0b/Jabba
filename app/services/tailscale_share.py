"""Pour une invitation : un lien Tailscale qui partage le serveur avec la personne invitée.

Jabba ne s'ouvre que par Tailscale. Plutôt que de faire entrer la personne dans tout ton réseau Tailscale
(elle verrait tes autres appareils, et elle compte comme un utilisateur de plus), Jabba partage
seulement ce serveur, comme « Share… » dans la console Tailscale : elle garde son propre compte
Tailscale (gratuit), et ne voit que le serveur. Un lien, qui ne sert qu'une fois.
Il faut la clé d'accès à l'API Tailscale (carte « Adresses des outils ») ; sans elle, la carte
d'invitation dit où le faire à la main.

Sommaire :
  MACHINES_PAGE      : la page des machines dans la console Tailscale (« Share… », à la main)
  share_link()       : {"url": lien de partage} ou {"error": pourquoi pas, "page": MACHINES_PAGE}
  interne : _server_device
"""

from security import guard
from services import tool_addresses

MACHINES_PAGE = "https://login.tailscale.com/admin/machines"


def _server_device():
    """La machine Tailscale de ce serveur (son nom court est celui du serveur)."""
    host = guard.hostname().lower()
    devices = (tool_addresses._api("GET", "/tailnet/-/devices") or {}).get("devices", [])
    for device in devices:
        if str(device.get("hostname", "")).lower() == host or str(device.get("name", "")).lower().startswith(
            host + "."
        ):
            return device
    raise tool_addresses.AddressError("Ce serveur n'apparaît pas dans Tailscale.")


def share_link():
    try:
        device = _server_device()
        invites = tool_addresses._api(
            "POST", f"/device/{device['id']}/device-invites", [{"multiUse": False, "allowExit": False}]
        )
        url = (invites or [{}])[0].get("inviteUrl", "")
    except (tool_addresses.AddressError, KeyError, IndexError, AttributeError) as error:
        return {"error": str(error) or "Tailscale n'a pas donné de lien.", "page": MACHINES_PAGE}
    if not url.startswith("https://"):
        return {"error": "Tailscale n'a pas donné de lien.", "page": MACHINES_PAGE}
    return {"url": url}
