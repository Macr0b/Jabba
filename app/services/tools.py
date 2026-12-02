"""Outils du serveur : les projets Docker (Jellyfin, Nextcloud…) et leurs icônes.

Sommaire :
  NAMES, RETIRED, SYSTEM_TOOLS, BEHIND_THE_SCENES, PORTS, NEVER_ON_WIFI, FALLBACK_ICONS, OUTSIDE_APP : réglages connus
  list_tools : les outils installés, avec leur état
  find_tool : un outil par son identifiant
  find_icon : l'icône d'un outil (site de l'outil, sinon icône de secours)
  interne : _in_app, _projects, _asleep, _state, _is_custom, _tool
"""

import json
import re
from urllib.parse import urljoin

import httpx

import config
from host import actions_tools, catalog, commands
from services import custom_tools, frame_check, tool_addresses, tool_credentials
from services.service_error import ServiceError

# ---------------------------------------------------------------- outils (Docker)
NAMES = {
    "jellyfin": ("Jellyfin", "Films et séries"),
    "nextcloud": ("Nextcloud", "Fichiers, photos, agenda"),
    "antivirus": ("Antivirus", "Analyse les fichiers déposés par les invités (ClamAV)"),
    "jabba-app": ("Appli Jabba", "Cette appli"),
    "adresses": ("Adresses", "Les adresses https des outils"),
    "acces-domaine": ("Accès par le domaine", "Ouvre Nextcloud depuis Internet, en HTTPS (Caddy)"),
    **{tool_id: (tool["name"], tool["role"]) for tool_id, tool in catalog.OPTIONAL_TOOLS.items()},
}
# Outils retirés du catalogue parce que Jabba les fait lui-même : encore installés chez quelqu'un, leur carte
# dit par quoi ils sont remplacés, et « Désinstaller » les retire en entier (outil d'une ancienne version).
RETIRED = {
    "ntfy": ("ntfy", "Retiré de Jabba (les alertes passent par l'appli elle-même) : à désinstaller"),
    "homebox": ("Homebox", "Remplacé par la Mémoire d'atelier (outils, stock, prêts) : à désinstaller"),
    "paperless": ("Paperless", "Remplacé par Papiers, intégré à Jabba : à désinstaller"),
    "changedetection": ("changedetection.io", "Remplacé par la Veille des pages, intégrée à Jabba : à désinstaller"),
    "dockge": (
        "Dockge",
        "Remplacé par « Journaux » et « Configuration » dans le menu ••• de chaque outil : à désinstaller",
    ),
}
# Outils du système : toujours actifs, sans interrupteur.
SYSTEM_TOOLS = {"jabba-app", "adresses"}
# Rouages réglés ailleurs, cachés de l'Établi : « acces-domaine » (Caddy) se règle dans Réglages › Serveur
# (carte « Accès par le domaine ») et se met à jour tout seul (services/tool_updates.py).
BEHIND_THE_SCENES = {"acces-domaine"}
# Conteneur « adresse » (Tailscale) qui suit l'interrupteur de chaque outil (adresse à part :
# services/tool_addresses.py).
ADRESSES = {
    "nextcloud": "adresse-nextcloud",
    "jellyfin": "adresse-jellyfin",
    **{tool_id: f"adresse-{tool_id}" for tool_id in tool_addresses.TARGETS},
}
# Où chaque outil range son icône : l'appli affiche le logo servi par l'outil lui-même.
# Port local de chaque outil : l'appli y va chercher le logo que l'outil fournit lui-même.
PORTS = {
    "jellyfin": 8096,
    "nextcloud": 8081,
    "dockge": 5001,  # retiré, mais tant qu'il est là, son port reste fermé au Wi-Fi des invités
    **{tool_id: tool["port_local"] for tool_id, tool in catalog.OPTIONAL_TOOLS.items() if tool["port_local"]},
}
# Jamais ouverts aux invités du Wi-Fi : ils donnent la main sur le serveur (Dockge, tant qu'il est là).
NEVER_ON_WIFI = {"dockge"}
FALLBACK_ICONS = [
    "/web/favicon.png",
    "/web/favicon.ico",
    "/favicon.ico",
    "/favicon.png",
    "/static/img/icons/favicon-32x32.png",
    "/core/img/favicon.ico",
    "/icon.svg",
]
# Ouverts dans un onglet à part (Nextcloud ; les outils en option refusent souvent d'être affichés dans une autre page).
# Jamais dans un cadre : Nextcloud a son propre écran (Fichiers). Ceux de l'Établi : voir frame_check.
OUTSIDE_APP = {"nextcloud"}
# Connus pour s'ouvrir dans un cadre de Jabba, sans avoir à le vérifier.
ALWAYS_IN_APP = {"jellyfin"}


def _in_app(pid):
    """Dans un cadre de Jabba : les outils connus pour l'accepter, et ceux de l'Établi qui n'interdisent rien."""
    if pid in OUTSIDE_APP:
        return False
    if pid in ALWAYS_IN_APP:
        return True
    if pid in catalog.OPTIONAL_TOOLS:
        return frame_check.allows_framing(catalog.OPTIONAL_TOOLS[pid]["port_local"])
    return True


def _projects(output):
    """Les conteneurs Docker (une ligne JSON chacun), rangés par pile : {nom: {id, folder, containers}}."""
    projects = {}
    for line in output.splitlines():
        container = json.loads(line)
        labels = dict(label.split("=", 1) for label in container.get("Labels", "").split(",") if "=" in label)
        project_name = labels.get("com.docker.compose.project", container["Names"])
        folder = labels.get("com.docker.compose.project.working_dir", "")
        project = projects.setdefault(project_name, {"id": project_name, "folder": folder, "containers": []})
        project["containers"].append(
            {"name": container["Names"], "state": container["State"], "status": container["Status"]}
        )
    return projects


def _asleep(projects):
    """Marque les adresses à part (« adresse-<outil> ») arrêtées parce que leur outil l'est, ou n'est plus là.

    L'ancienne pile « adresses » du guide les regroupe : désactiver ou désinstaller un outil arrête son
    adresse, et la pile semblait alors à moitié en panne (alerte « Adresses en panne » à tort)."""
    for project in projects.values():
        for container in project["containers"]:
            tool = container["name"].removeprefix("adresse-")
            if tool != container["name"] and container["state"] != "running":
                owner = projects.get(tool)
                container["asleep"] = owner is None or _state(owner["containers"]) != "active"
    return projects


def _state(containers):
    """active, partial, stopped, ou down (un conteneur qui redémarre en boucle)."""
    containers = [container for container in containers if not container.get("asleep")] or containers
    if any("restarting" in container["state"] for container in containers):
        return "down"
    states = {container["state"] for container in containers}
    if states == {"running"}:
        return "active"
    return "partial" if "running" in states else "stopped"


def _is_custom(pid, folder):
    """Une pile de /opt/stacks que Jabba ne connaît pas : un outil à toi (ajouté ici, ou autrefois avec Dockge)."""
    known = pid in NAMES or pid in RETIRED or pid in actions_tools.KNOWN_STACKS or pid.startswith("adresse")
    return not known and folder.startswith("/opt/stacks/")


def _tool(pid, project):
    custom = _is_custom(pid, project["folder"])
    name, role = NAMES.get(pid) or RETIRED.get(pid) or (custom_tools.describe(pid) if custom else (pid, ""))
    return {
        "id": pid,
        "name": name,
        "role": role,
        "state": _state(project["containers"]),
        "link": tool_addresses.address(pid) or config.LINKS.get(pid),
        "folder": project["folder"],
        "containers": project["containers"],
        "editable": pid != "jabba-app" and bool(project["folder"]),
        "system": pid in SYSTEM_TOOLS or pid in BEHIND_THE_SCENES,
        "icon": pid in PORTS,
        "in_app": _in_app(pid),
        # Outil en option publié sur Tailscale : l'écran en déduit son adresse (même serveur, ce port).
        "port_https": (catalog.OPTIONAL_TOOLS.get(pid) or {}).get("port_https"),
        "optional": pid in catalog.OPTIONAL_TOOLS,
        # Outil retiré de Jabba (ntfy, Homebox, Dockge, Paperless, changedetection) : « Désinstaller » le retire en entier.
        "leftover": pid in RETIRED,
        # Outil à toi : « Désinstaller » le retire en entier aussi, données comprises (dit avant).
        "custom": custom,
        # Menu « Identifiants » : le compte créé par Jabba, ou celui que tu y notes (tool_credentials.py).
        "credentials": pid in tool_credentials.STORABLE,
        "jabba_credentials": tool_credentials.created_by_jabba(pid),
    }


def list_tools():
    if config.DEMO:
        from services.demo_data import TOOLS

        return [
            {
                **tool,
                "link": tool_addresses.address(tool["id"]) or tool.get("link"),
                "credentials": tool["id"] in tool_credentials.STORABLE,
                "jabba_credentials": tool_credentials.created_by_jabba(tool["id"]),
            }
            for tool in TOOLS
        ]
    code, output, error_output = commands.run_action("list_containers")
    if code != 0:
        raise ServiceError(500, "Docker ne répond pas : " + error_output[:200])
    return [
        _tool(pid, project)
        for pid, project in sorted(_asleep(_projects(output)).items())
        if not pid.startswith("adresse-")  # l'adresse à part d'un outil : fait partie de l'outil
    ]


def find_tool(pid):
    for tool in list_tools():
        if tool["id"] == pid:
            if not tool["editable"]:
                raise ServiceError(400, "Cet outil ne se gère pas depuis l'appli.")
            if not re.fullmatch(r"/[\w./-]+", tool["folder"]):
                raise ServiceError(400, "Dossier inattendu.")
            return tool
    raise ServiceError(404, "Outil inconnu")


ICONS_CACHE = {}
RE_LINK = re.compile(r"<link[^>]+>", re.I)


def find_icon(pid):
    base = f"http://127.0.0.1:{PORTS[pid]}/"
    with httpx.Client(timeout=5, follow_redirects=True) as container:
        candidates = []
        try:
            page = container.get(base)
            for tag_name in RE_LINK.findall(page.text):
                relative_path = re.search(r'rel=["\']([^"\']+)', tag_name, re.I)
                href = re.search(r'href=["\']([^"\']+)', tag_name, re.I)
                if relative_path and href and "icon" in relative_path.group(1).lower():
                    priority = 0 if "apple-touch" in relative_path.group(1).lower() else 1
                    candidates.append((priority, urljoin(str(page.url), href.group(1))))
        except httpx.HTTPError:
            pass
        urls = [candidate_url for _, candidate_url in sorted(candidates)] + [
            urljoin(base, project) for project in FALLBACK_ICONS
        ]
        for candidate_url in urls:
            try:
                response = container.get(candidate_url)
            except httpx.HTTPError:
                continue
            media_type = response.headers.get("content-type", "").split(";")[0]
            if (
                response.status_code == 200
                and media_type.startswith("image/")
                and 0 < len(response.content) < 2_000_000
            ):
                return response.content, media_type
    return None
