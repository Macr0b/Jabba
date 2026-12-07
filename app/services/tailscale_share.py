"""Pour une invitation : un lien Tailscale qui partage le serveur avec la personne invitée.

Jabba ne s'ouvre que par Tailscale. Plutôt que de faire entrer la personne dans tout ton réseau Tailscale
(elle verrait tes autres appareils, et elle compte comme un utilisateur de plus), Jabba partage
seulement ce serveur, comme « Share… » dans la console Tailscale : elle garde son propre compte
Tailscale (gratuit), et ne voit que le serveur. Un lien, qui ne sert qu'une fois.
Il faut la clé d'accès à l'API Tailscale (carte « Adresses des outils ») ; sans elle, la carte
d'invitation dit où le faire à la main.

Les outils qui ont leur propre adresse (Jellyfin, Immich…) sont chacun une petite machine Tailscale à part :
pour que la personne les ouvre aussi, chacun reçoit son propre lien de partage (un clic de plus pour elle).

Sommaire :
  MACHINES_PAGE      : la page des machines dans la console Tailscale (« Share… », à la main)
  share_link()       : {"url": lien de partage} ou {"error": pourquoi pas, "page": MACHINES_PAGE}
  shareable_tools(installed) : les outils dont l'adresse peut être partagée [{id, name}]
  tool_links(tools, installed) : [{id, name, url | error}] un lien par outil choisi
  interne : _server_device, _invite, _tool_device
"""

from urllib.parse import urlparse

from host import catalog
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


def _invite(device):
    """Un lien de partage à usage unique pour cette machine (sans sortie Internet par elle)."""
    try:
        invites = tool_addresses._api(
            "POST", f"/device/{device['id']}/device-invites", [{"multiUse": False, "allowExit": False}]
        )
        url = (invites or [{}])[0].get("inviteUrl", "")
    except (tool_addresses.AddressError, KeyError, IndexError, AttributeError) as error:
        return {"error": str(error) or "Tailscale n'a pas donné de lien.", "page": MACHINES_PAGE}
    if not url.startswith("https://"):
        return {"error": "Tailscale n'a pas donné de lien.", "page": MACHINES_PAGE}
    return {"url": url}


def share_link():
    try:
        device = _server_device()
    except tool_addresses.AddressError as error:
        return {"error": str(error), "page": MACHINES_PAGE}
    return _invite(device)


def shareable_tools(installed):
    """Les outils installés qui ont leur propre adresse Tailscale."""
    return [
        {"id": tool, "name": catalog.OPTIONAL_TOOLS.get(tool, {}).get("name", tool)}
        for tool in sorted(set(installed) & set(tool_addresses.TARGETS))
        if tool_addresses.address(tool)
    ]


def _tool_device(tool, devices):
    host = urlparse(tool_addresses.address(tool) or "").hostname or ""
    found = next((d for d in devices if str(d.get("name", "")).rstrip(".").lower() == host.lower()), None)
    if not host or found is None:
        raise tool_addresses.AddressError("Son adresse n'apparaît pas dans Tailscale.")
    return found


def tool_links(tools, installed):
    """Un lien de partage par outil choisi (seulement ceux qui ont une adresse : les autres sont ignorés)."""
    allowed = {tool["id"]: tool["name"] for tool in shareable_tools(installed)}
    names = [tool for tool in (tools if isinstance(tools, list) else []) if isinstance(tool, str)]
    chosen = [tool for tool in dict.fromkeys(names) if tool in allowed]
    if not chosen:
        return []
    try:
        devices = (tool_addresses._api("GET", "/tailnet/-/devices") or {}).get("devices", [])
    except tool_addresses.AddressError as error:
        return [{"id": tool, "name": allowed[tool], "error": str(error)} for tool in chosen]
    links = []
    for tool in chosen:
        try:
            links.append({"id": tool, "name": allowed[tool], **_invite(_tool_device(tool, devices))})
        except tool_addresses.AddressError as error:
            links.append({"id": tool, "name": allowed[tool], "error": str(error)})
    return links
