"""Outils à activer en option dans l'Établi (Vaultwarden, Immich, Time Machine…) et la mémoire.

Le catalogue et les fichiers d'installation sont fixés dans host/catalog.py : ici, on dit ce qui
est installé, ce que chaque outil prendrait en mémoire, et on lance l'installation (tâche longue).
Retirer un outil arrête ses conteneurs mais garde ses données.

Sommaire :
  menu_tools(favorites)  : les outils de l'appli ajoutés, pour le menu (favoris d'abord), nom court, et leur
                           groupe du menu (« media » : Médias et papiers ; « home » : Maison et atelier)
  menu_offers()          : ceux qu'on peut encore ajouter (nom, à quoi ils servent)
  BUILT_IN               : les outils qui font partie de l'appli (mémoire d'atelier, courses, tâches, papiers, photos, veille, vidéothèque), sans conteneur
  memory_budget(usage)   : mémoire du serveur (totale, utilisée, prise par les outils, libre)
  catalog(installed)     : les outils en option, installés ou non, avec la mémoire qu'ils prendraient
  install(name, who)     : installation en tâche longue ; le compte de l'outil (AdGuard,
                           Time Machine) reçoit un mot de passe tiré au sort, rien à taper
  remove(name, who)      : retrait (données gardées)
  remove_leftover(name, who) : retrait complet d'un outil que Jabba ne connaît plus (ntfy…)
"""

import interface_files

from host import actions, actions_tools
from host import catalog as host_catalog
from services import (
    background_tasks,
    chores,
    custom_tools,
    measurements,
    page_watch,
    papers,
    photos,
    shopping,
    tool_addresses,
    tool_credentials,
    tool_setup,
    video_library,
    workshop,
)

GIGA = 1024**3
# Outils de l'appli elle-même : rien à installer sur le serveur, juste un écran de plus.
BUILT_IN = {
    "atelier": {
        "short": "Atelier",
        "group": "home",
        "name": "Atelier",
        "role": "Le carnet de chaque machine, le stock (avec ce qu'il faut racheter) et les prêts",
        "page": "#/atelier",
        "active": workshop.is_enabled,
        "enable": workshop.set_enabled,
    },
    "courses": {
        "short": "Courses",
        "group": "home",
        "name": "Courses",
        "role": "La liste de courses de la maison, partagée ; ce qui manque au stock s'y ajoute tout seul",
        "page": "#/courses",
        "active": shopping.is_enabled,
        "enable": shopping.set_enabled,
    },
    "taches": {
        "short": "Tâches",
        "group": "home",
        "name": "Tâches",
        "role": "Ce qui revient à la maison et à l'atelier : qui, tous les combien, ce qui est en retard",
        "page": "#/taches",
        "active": chores.is_enabled,
        "enable": chores.set_enabled,
    },
    "papiers": {
        "short": "Papiers",
        "group": "media",
        "name": "Papiers",
        "role": "Tes documents lus, rangés et retrouvés par n'importe quel mot (factures, contrats, notices)",
        "page": "#/papiers",
        "active": papers.is_enabled,
        "enable": papers.set_enabled,
    },
    "photos": {
        "short": "Photos",
        "group": "media",
        "name": "Photos",
        "role": "Tes photos dans de vrais dossiers : arrivée depuis le téléphone, doublons écartés, copie sur une clé",
        "page": "#/photos",
        "active": photos.is_enabled,
        "enable": photos.set_enabled,
    },
    "veille": {
        "short": "Veille",
        "group": "home",
        "name": "Veille des pages",
        "role": "Prévient quand une page web change (annonce, notice, page d'un site), ou quand un site ne répond plus",
        "page": "#/veille",
        "active": page_watch.is_enabled,
        "enable": page_watch.set_enabled,
    },
    "videotheque": {
        "short": "Vidéothèque",
        "group": "media",
        "name": "Vidéothèque",
        "role": "Ton lecteur de films et séries : tous les formats, sur tous tes écrans",
        "page": "#/videotheque",
        "active": video_library.is_enabled,
        "enable": video_library.set_enabled,
    },
}


def menu_tools(favorites, arranged=()):
    """Les outils de l'appli ajoutés, pour le menu : dans l'ordre rangé (menu ou « Mes outils » de l'Accueil,
    c'est le même), puis les favoris (dans leur ordre), puis les autres."""
    placed = {tool_id: index for index, tool_id in enumerate(arranged)}
    order = {tool_id: index for index, tool_id in enumerate(favorites)}
    active = [tool_id for tool_id, tool in BUILT_IN.items() if tool["active"]()]
    active.sort(
        key=lambda tool_id: (
            placed.get(tool_id, len(placed)),
            order.get(tool_id, len(order)),
            list(BUILT_IN).index(tool_id),
        )
    )
    return [
        {
            "id": tool_id,
            "name": BUILT_IN[tool_id]["short"],
            "page": BUILT_IN[tool_id]["page"],
            "group": BUILT_IN[tool_id]["group"],
        }
        for tool_id in active
    ]


def menu_offers():
    """Les outils de l'appli pas encore ajoutés : leur nom et à quoi ils servent (l'écran d'un outil absent)."""
    return [
        {"id": tool_id, "name": tool["name"], "role": tool["role"]}
        for tool_id, tool in BUILT_IN.items()
        if not tool["active"]()
    ]


def memory_budget(usage):
    memory = measurements.memory()
    used_by_tools = sum(item.get("memory", 0) for item in usage.values())
    return {
        "total": memory["total"],
        "used": memory["used"],
        "tools": used_by_tools,
        "free": max(memory["total"] - memory["used"], 0),
    }


def catalog(installed_ids):
    return [
        {
            "id": tool_id,
            "name": tool["name"],
            "role": tool["role"],
            "memory": int(tool["memory_gb"] * GIGA),
            "installed": tool_id in installed_ids,
            "port_https": tool["port_https"],
        }
        for tool_id, tool in host_catalog.OPTIONAL_TOOLS.items()
    ] + [
        {
            "id": tool_id,
            "name": tool["name"],
            "role": tool["role"],
            "memory": 0,
            "installed": tool["active"](),
            "built_in": True,
            "page": tool["page"],
            # Une appli à part sur l'écran d'accueil (Papiers, Courses… : interface_files.APPS).
            "app": f"/appli/{tool_id}" if tool_id in interface_files.APPS else "",
        }
        for tool_id, tool in BUILT_IN.items()
    ]


def install(name, who=None):
    """Lève ActionError si l'outil est refusé ; sinon, la tâche longue (None pour un outil de l'appli)."""
    if name in BUILT_IN:
        BUILT_IN[name]["enable"](True)
        return None
    if name not in host_catalog.OPTIONAL_TOOLS:
        raise actions.ActionError(f"Outil refusé : {name!r}")
    tool = host_catalog.OPTIONAL_TOOLS[name]
    first_time = tool_credentials.read(name) is None
    password = tool_credentials.password_for(name) if tool["password"] else ""
    actions_tools.optional_password(name, password)

    def then(output):
        # Réinstallation d'un outil installé à la main : ses réglages sont gardés, le mot de passe tiré ne sert pas.
        if "REGLAGES_GARDES" in output and first_time:
            tool_credentials.drop_unused_password(name)
        # Dans la foulée : son réglage (Nextcloud, Jellyfin), puis son adresse à part.
        steps = (tool_setup.after_install(name, who), tool_addresses.after_install(name, who))
        return "\n".join(line for line in steps if line)

    return background_tasks.start_task(
        f"Installation de {tool['name']}",
        "install_optional_tool",
        {"tool": name},
        who,
        name,
        password,
        then=then,
    )


def remove(name, who=None):
    if name in BUILT_IN:
        BUILT_IN[name]["enable"](False)  # les données restent
        return None
    if name not in host_catalog.OPTIONAL_TOOLS:
        raise actions.ActionError(f"Outil refusé : {name!r}")
    tool = host_catalog.OPTIONAL_TOOLS[name]
    return background_tasks.start_task(f"Retrait de {tool['name']}", "remove_optional_tool", {"tool": name}, who, name)


def remove_leftover(name, who=None):
    """Un outil d'une ancienne version (retiré du catalogue) : conteneurs, volumes, dossier, adresse."""
    actions_tools.leftover_tool({"tool": name})

    def then(_output):
        tool_credentials.forget(name)  # ses identifiants partent de « Mes codes » avec lui
        custom_tools.forget(name)
        return ""

    return background_tasks.start_task(
        f"Retrait de {name}", "remove_leftover_tool", {"tool": name}, who, name, then=then
    )
