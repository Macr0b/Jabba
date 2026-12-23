"""Les actions sur les outils : antivirus, accès par le domaine (Caddy), outils en option et leur
adresse à part, conteneurs Docker, et l'administration de Nextcloud (occ).

Chaque action : un nom, des paramètres vérifiés, une commande construite ici (host/actions.py
les rassemble). Sommaire : ACTIONS, le nom de chaque action et sa fonction.
  caddyfile : la configuration de Caddy pour publier un outil à une adresse
  optional_tool : le nom et l'entrée du catalogue d'un outil en option, ou un refus
  optional_password  : le mot de passe demandé par un outil (Time Machine, AdGuard Home) : 15 à 128 caractères, sans apostrophe
  leftover_tool : le nom d'un outil retiré du catalogue (ntfy…), ou un refus
  compose_risks : ce qui, dans un fichier compose, donnerait la main sur tout le serveur
  interne : _install_antivirus, _remove_antivirus, _limit_antivirus, _scan_files, _scan_disk, _domain_access, _remove_domain_access, _install_optional, _remove_optional, _remove_leftover, _address_target, _tool_address, _container, _list_containers, _containers_usage, _container_image, _container_gateway, _image_details, _container_running, _jellyfin_gpu, _tool, _tool_folder, _tool_logs, _tool_config, _tool_config_save, _custom_tool_install, _tool_config_restore, _nextcloud, _nextcloud_template, _immich_photos
"""

import os
import re
import shlex

from host.action_common import ActionError, background, compose_checker, folder_path, host_name, script, task_unit

# ---------------------------------------------------------------- antivirus (ClamAV), un outil de l'Établi
ANTIVIRUS_FOLDER = "/opt/stacks/antivirus"
# L'image officielle, telle quelle : freshclam tient les signatures à jour et clamd les garde en
# mémoire (environ 1 Go). Jabba lui fait analyser les nouveaux dépôts avec clamdscan.
# /srv est vu en lecture seule ; aucun port ouvert.
ANTIVIRUS_COMPOSE = """services:
  antivirus:
    image: clamav/clamav:stable
    container_name: antivirus
    # Priorité basse et un demi-cœur au plus : une longue analyse de disque ne ralentit pas le reste
    # du serveur et ne le fait pas chauffer (8 h à 100 % d'un cœur montaient un portable à 90 °C).
    cpu_shares: 256
    cpus: "0.5"
    volumes:
      - signatures:/var/lib/clamav
      - /srv:/srv:ro
    restart: unless-stopped
volumes:
  signatures:
"""
MAX_SCAN_FILES = 200
ANTIVIRUS_CPUS = "0.5"


def _install_antivirus(args):
    return ["sh", "-c", script("stack_install"), ANTIVIRUS_FOLDER, ANTIVIRUS_COMPOSE], 1800


def _remove_antivirus(args):
    return ["sh", "-c", script("stack_remove"), ANTIVIRUS_FOLDER], 300


def _limit_antivirus(args):
    """Le demi-cœur, appliqué à un antivirus installé avant la limite (sans le réinstaller)."""
    return ["docker", "update", "--cpus", ANTIVIRUS_CPUS, "antivirus"], 30


def _scan_files(args):
    paths = args.get("paths") or []
    if not isinstance(paths, list) or not 0 < len(paths) <= MAX_SCAN_FILES:
        raise ActionError("Liste de fichiers refusée")
    checked = [folder_path(path) for path in paths]
    if any(not path.startswith("/srv/") for path in checked):
        raise ActionError("L'antivirus ne voit que /srv")
    # --fdpass : le fichier est ouvert ici et transmis à clamd, qui n'a pas besoin d'avoir le droit de le lire.
    command = ["docker", "exec", "antivirus", "clamdscan", "--no-summary", "--infected", "--fdpass", "--"]
    return command + checked, 1800


def _scan_disk(args):
    """Analyse complète d'un disque, en tâche de fond (des heures pour un gros disque), en priorité basse.
    Le résultat (lignes « chemin: menace FOUND ») se lit ensuite dans le journal de la tâche."""
    path = folder_path(args.get("path"))
    if not path.startswith("/srv/"):
        raise ActionError("L'antivirus ne voit que /srv")
    text = "exec docker exec antivirus clamdscan --no-summary --infected --fdpass -- " + shlex.quote(path) + "\n"
    return background(task_unit(args.get("unit")), text, "sh", ("Nice=19", "IOSchedulingClass=idle"))


# ---------------------------------------------------------------- accès par le domaine (Caddy)
# Caddy reçoit Internet (box : port 443 -> serveur : DOMAIN_PORT) et ne sert QUE l'adresse de
# Nextcloud. Jabba n'a pas d'adresse publique. Le certificat HTTPS (Let's Encrypt) est obtenu et
# renouvelé par Caddy, par le port 443 seul (épreuve « TLS-ALPN », sans port 80).
DOMAIN_FOLDER = "/opt/stacks/acces-domaine"
DOMAIN_PORT = 8443
DOMAIN_COMPOSE = """services:
  acces-domaine:
    image: caddy:2
    container_name: acces-domaine
    restart: unless-stopped
    network_mode: host
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - ./certificats:/data
      - ./config:/config
"""
# « admin off » : pas d'interface d'administration (127.0.0.1:2019, sur le réseau du serveur) par laquelle un
# programme du serveur pourrait faire servir autre chose sur Internet ; un changement redémarre Caddy.
CADDYFILE = """{
\tadmin off
\thttps_port %(port)d
\thttp_port %(http_port)d
\tauto_https disable_redirects
}

%(address)s {
\ttls {
\t\tissuer acme {
\t\t\tdisable_http_challenge
\t\t}
\t}
\theader Strict-Transport-Security "max-age=31536000"
\tredir /.well-known/carddav /remote.php/dav 301
\tredir /.well-known/caldav /remote.php/dav 301
\treverse_proxy 127.0.0.1:%(target)d
}
"""


# Script : host/scripts/domain_install.sh (le dossier, puis le contenu des deux fichiers en arguments).
def caddyfile(address, target_port):
    return CADDYFILE % {"port": DOMAIN_PORT, "http_port": DOMAIN_PORT - 1, "address": address, "target": target_port}


def _domain_access(args):
    target = args.get("port")
    if not isinstance(target, int) or isinstance(target, bool) or not 1024 <= target <= 65535 or target == DOMAIN_PORT:
        raise ActionError(f"Port refusé : {target!r}")
    content = caddyfile(host_name(args.get("address")), target)
    return ["sh", "-c", script("domain_install"), DOMAIN_FOLDER, DOMAIN_COMPOSE, content], 600


def _remove_domain_access(args):
    return ["sh", "-c", script("stack_remove"), DOMAIN_FOLDER], 120


# ---------------------------------------------------------------- outils en option (host/catalog.py)
# Scripts : host/scripts/optional_install.sh (un .env déjà là est gardé, et le script le dit :
# « REGLAGES_GARDES ») et host/scripts/optional_remove.sh (les données restent).
# Écrit entre apostrophes dans le .env : tout caractère visible ou espace, sauf l'apostrophe elle-même.
ADMIN_PASSWORD = re.compile(r"[^\x00-\x1f\x7f']{15,128}")


def optional_tool(args):
    from host import catalog

    name = args.get("tool")
    if name not in catalog.OPTIONAL_TOOLS:
        raise ActionError(f"Outil refusé : {name!r}")
    return name, catalog.OPTIONAL_TOOLS[name]


def _install_optional(args):
    name, tool = optional_tool(args)
    files = tool["files"]
    https = str(tool["port_https"] or "")
    local = str(tool["port_local"] or "")
    command = [
        "sh",
        "-c",
        script("optional_install"),
        f"/opt/stacks/{name}",
        files["compose.yaml"],
        files.get(".env", ""),
    ]
    return [*command, tool["prepare"], https, local], 1800


def _remove_optional(args):
    name, tool = optional_tool(args)
    cleanup = tool.get("nettoyer", "")
    return ["sh", "-c", script("optional_remove"), f"/opt/stacks/{name}", str(tool["port_https"] or ""), cleanup], 300


# ---------------------------------------------------------------- outil retiré du catalogue (ntfy…)
# Resté sur le serveur d'une ancienne version : Jabba ne le connaît plus, on le retire en entier
# (conteneurs, volumes, dossier, adresse à part). Jamais un outil que Jabba connaît encore.
LEFTOVER_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
KNOWN_STACKS = {"nextcloud", "jellyfin", "jabba-app", "adresses", "antivirus", DOMAIN_FOLDER.rsplit("/", 1)[1]}


def leftover_tool(args):
    """Le nom d'un outil retiré du catalogue, ou un refus."""
    from host import catalog

    name = str(args.get("tool") or "")
    known = name in KNOWN_STACKS or name in catalog.OPTIONAL_TOOLS or name.startswith("adresse-")
    if known or not LEFTOVER_NAME.fullmatch(name):
        raise ActionError(f"Outil refusé : {name!r}")
    return name


# Outils retirés du catalogue parce que Jabba les fait lui-même : le port https que Tailscale leur
# servait (sur le réseau de l'hôte, changedetection n'en déclarait aucun que le script puisse retrouver).
RETIRED_PORTS = {"homebox": 7745, "dockge": 5001, "paperless": 8000, "changedetection": 5005}
# Ses dossiers à lui, retirés seulement s'ils sont vides (jamais un fichier de quelqu'un).
RETIRED_EMPTY_FOLDERS = {
    "paperless": ("/srv/data/downloads/Paperless-a-classer", "/srv/data/Paperless/Documents", "/srv/data/Paperless"),
}


def _remove_leftover(args):
    name = leftover_tool(args)
    folder = "/opt/dockge" if name == "dockge" else f"/opt/stacks/{name}"  # Dockge : installé à part (socle)
    empty = " ".join(RETIRED_EMPTY_FOLDERS.get(name, ()))
    return ["sh", "-c", script("leftover_remove"), folder, str(RETIRED_PORTS.get(name, "")), empty], 300


# ---------------------------------------------------------------- adresse à part d'un outil (services/tool_addresses.py)
# Un conteneur Tailscale par outil, sur le réseau du serveur (les outils n'écoutent que 127.0.0.1) :
# https://<outil>.tailxxxx.ts.net renvoie vers 127.0.0.1:<port>. Mode « userspace », sans toucher au
# Tailscale du serveur ; inscription une seule fois (TS_AUTH_ONCE), l'état est gardé dans ./etat.
# Script : host/scripts/tool_address.sh.
AUTH_KEY = re.compile(r"tskey-auth-[A-Za-z0-9-]{10,200}")


def _address_target(args):
    from services.tool_addresses import TARGETS

    name = args.get("tool")
    if name not in TARGETS:
        raise ActionError(f"Outil refusé : {name!r}")
    return name, TARGETS[name]


def _tool_address(args):
    name, port = _address_target(args)
    return ["sh", "-c", script("tool_address"), name, str(port)], 300


def optional_password(name, text):
    """Le mot de passe demandé par un outil (Time Machine, AdGuard Home) : 15 à 128 caractères, sans apostrophe."""
    from host import catalog

    if not catalog.OPTIONAL_TOOLS[name]["password"]:
        return ""
    if not ADMIN_PASSWORD.fullmatch(text or ""):
        raise ActionError("Mot de passe refusé : 15 à 128 caractères, sans apostrophe (').")
    return text


# ---------------------------------------------------------------- outils (conteneurs Docker)
CONTAINER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
STACK_FOLDER = re.compile(r"/opt/(stacks/)?[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
# Chaque geste sur un outil : un script fixe ; le dossier ($1) et le conteneur d'adresse ($2) sont
# passés comme arguments du shell, jamais collés dans le texte.
TOOL_GESTURES = {
    "restart": 'cd "$1" && docker compose restart',
    "start": 'cd "$1" && docker compose up -d && { [ -z "$2" ] || docker start "$2" || true; }',
    "stop": 'cd "$1" && docker compose stop && { [ -z "$2" ] || docker stop "$2" || true; }',
    # mettre à jour avec retour en arrière si la nouvelle version ne repart pas (host/scripts/tool_update.sh)
    "update": script("tool_update"),
}


def _container(value):
    name = str(value or "")
    if not CONTAINER.fullmatch(name):
        raise ActionError(f"Conteneur refusé : {name!r}")
    return name


def _list_containers(args):
    return ["docker", "ps", "-a", "--format", "{{json .}}"], 30


def _containers_usage(args):
    return ["docker", "stats", "--no-stream", "--format", "{{json .}}"], 30


def _container_image(args):
    return ["docker", "inspect", "--format", "{{.Config.Image}}|{{.Image}}", _container(args.get("name"))], 10


def _container_gateway(args):
    """Les passerelles des réseaux Docker du conteneur : l'adresse sous laquelle Caddy et Tailscale lui parlent."""
    template = "{{range .NetworkSettings.Networks}}{{.Gateway}} {{end}}"
    return ["docker", "inspect", "--format", template, _container(args.get("name"))], 10


def _image_details(args):
    image = str(args.get("image") or "")
    if not IMAGE_ID.fullmatch(image):
        raise ActionError(f"Image refusée : {image!r}")
    template = '{{json .RepoDigests}}|{{index .Config.Labels "org.opencontainers.image.version"}}'
    return ["docker", "image", "inspect", "--format", template, image], 10


def _jellyfin_gpu(args):
    """Jellyfin voit-il la puce graphique (services/tool_energy.py) ? Code 0 si oui."""
    return ["docker", "exec", "jellyfin", "test", "-r", "/dev/dri/renderD128"], 15


def _container_running(args):
    return ["docker", "inspect", "-f", "{{.State.Running}}", _container(args.get("name"))], 10


def _tool(args):
    gesture = args.get("gesture")
    if gesture not in TOOL_GESTURES:
        raise ActionError(f"Geste refusé : {gesture!r}")
    folder = str(args.get("folder") or "")
    if not STACK_FOLDER.fullmatch(folder) or ".." in folder:
        raise ActionError(f"Dossier d'outil refusé : {folder!r}")
    address = _container(args["address"]) if args.get("address") else ""
    return ["sh", "-c", TOOL_GESTURES[gesture], "tool", folder, address], 1800


# Journaux et configuration d'un outil, à lire depuis sa carte de l'Établi (ce que Dockge montrait).
# Scripts : host/scripts/tool_logs.sh, host/scripts/tool_config.sh (secrets du .env cachés).
def _tool_folder(args):
    folder = str(args.get("folder") or "")
    if not STACK_FOLDER.fullmatch(folder) or ".." in folder:
        raise ActionError(f"Dossier d'outil refusé : {folder!r}")
    return folder


def _tool_logs(args):
    lines = args.get("lines")
    if not isinstance(lines, int) or isinstance(lines, bool) or not 10 <= lines <= 2000:
        raise ActionError(f"Nombre de lignes refusé : {lines!r}")
    return ["sh", "-c", script("tool_logs"), _tool_folder(args), str(lines)], 30


def _tool_config(args):
    return ["sh", "-c", script("tool_config"), _tool_folder(args)], 15


# Modifier la configuration d'un outil (ce que Dockge permettait), avec garde-fous : jamais Jabba
# lui-même ni ses rouages ; rien qui donne la main sur tout le serveur ; copie, vérification par
# « docker compose config », retour automatique si l'outil ne repart pas (host/scripts/tool_config_save.sh).
EDITABLE_FOLDER = re.compile(r"/opt/stacks/(?!jabba-app$|adresses$|adresse-|acces-domaine$)[a-z0-9][a-z0-9_.-]{0,63}")
MAX_COMPOSE = 100_000
MAX_ENV = 20_000
RISKY = (
    (re.compile(r"privileged\s*:\s*['\"]?true", re.I), "« privileged: true » (tous les droits sur le serveur)"),
    (re.compile(r"docker\.sock"), "la prise de Docker (la main sur tous les outils et le serveur)"),
    (
        re.compile(r"^\s*(pid|ipc|userns_mode|cgroup)\s*:\s*['\"]?host", re.I | re.M),
        "partager les processus du serveur",
    ),
    (re.compile(r"^\s*(cap_add|security_opt)\s*:", re.I | re.M), "des droits supplémentaires (cap_add, security_opt)"),
)
MOUNT = re.compile(r"""^\s*(?:-\s*|source\s*:\s*)["']?(/[^:"'\s]*)""", re.M)


def compose_risks(text, folder=None):
    """Ce qui, dans un fichier compose, donnerait la main sur tout le serveur : la liste des raisons. Une
    première réponse rapide, sur le texte ; la vraie vérification se fait sur le fichier résolu
    (host/compose_check.py, lancé par les scripts), avec les mêmes dossiers permis."""
    from host import compose_check

    risks = [reason for pattern, reason in RISKY if pattern.search(text)]
    for source in MOUNT.findall(text):
        risk = compose_check._mount_risk(source, folder)
        if risk:
            risks.append(risk)
    return risks


def _tool_config_save(args):
    folder = str(args.get("folder") or "")
    if not EDITABLE_FOLDER.fullmatch(folder):
        raise ActionError("Cet outil ne se modifie pas d'ici (Jabba et ses rouages se règlent tout seuls).")
    compose, env = args.get("compose"), args.get("env")
    if not isinstance(compose, str) or not compose.strip() or len(compose) > MAX_COMPOSE or "\0" in compose:
        raise ActionError("Fichier compose refusé (vide ou trop long).")
    if env is not None and (not isinstance(env, str) or len(env) > MAX_ENV or "\0" in env):
        raise ActionError(".env refusé (trop long).")
    risks = compose_risks(compose, folder)
    if risks:
        raise ActionError("Refusé, pour la sécurité du serveur : " + " ; ".join(dict.fromkeys(risks)) + ".")
    flag = "1" if env is not None else "0"
    command = ["sh", "-c", script("tool_config_save"), folder, compose, env or "", flag, compose_checker()]
    return command, 300


def _custom_tool_install(args):
    """Un outil à toi : un nom libre (pas celui d'un outil de Jabba), et les mêmes garde-fous qu'à la modification."""
    from host import catalog

    name = str(args.get("name") or "")
    taken = name in KNOWN_STACKS or name in catalog.OPTIONAL_TOOLS or name in RETIRED_PORTS or name == "ntfy"
    if taken or name.startswith("adresse") or not LEFTOVER_NAME.fullmatch(name):
        raise ActionError(
            f"Nom refusé : {name!r} (lettres minuscules, chiffres et tirets ; pas celui d'un outil de Jabba)."
        )
    folder = f"/opt/stacks/{name}"
    args = {**args, "folder": folder, "env": args.get("env") or ""}
    command, timeout = _tool_config_save(args)  # mêmes vérifications du compose et du .env
    return ["sh", "-c", script("custom_install"), folder, command[4], command[5], compose_checker()], 1800


def _tool_config_restore(args):
    folder = str(args.get("folder") or "")
    if not EDITABLE_FOLDER.fullmatch(folder):
        raise ActionError("Cet outil ne se modifie pas d'ici.")
    return ["sh", "-c", script("tool_config_restore"), folder], 300


# ---------------------------------------------------------------- Nextcloud (occ)
# Les sous-commandes d'administration dont l'appli se sert, et aucune autre.
OCC_COMMANDS = frozenset(
    {
        "status",
        "background:cron",
        "app:list",
        "app:install",
        "app:enable",
        "config:app:get",
        "config:app:set",
        "config:app:delete",
        "files:scan",
        "files_external:list",
        "files_external:create",
        "files_external:applicable",
        "files_external:option",
        "files_external:delete",
        "user:list",
        "user:info",
        "notification:generate",
        "user:add",
        "user:delete",
        "user:enable",
        "user:disable",
        "user:resetpassword",
        "user:setting",
        "group:list",
        "group:info",
        "group:add",
        "group:delete",
        "group:adduser",
        "group:removeuser",
        "groupfolders:list",
        "groupfolders:create",
        "groupfolders:delete",
        "groupfolders:rename",
        "groupfolders:group",
        "groupfolders:quota",
        "config:system:get",
        "config:system:set",
        "config:system:delete",
    }
)
# Réglages système de Nextcloud que l'appli peut lire ou changer (accès par le domaine), et aucun autre.
# Plus la corbeille (gardée 30 jours au moins) et le modèle des nouveaux comptes (nextcloud_settings.py).
OCC_SYSTEM_KEYS = frozenset(
    {
        "trusted_domains",
        "trusted_proxies",
        "overwrite.cli.url",
        "trashbin_retention_obligation",
        "skeletondirectory",
        "templatedirectory",
    }
)
OCC_BASE = ["-u", "www-data", "nextcloud", "php", "occ", "--no-warnings"]
# Le mot de passe arrive sur l'entrée standard et devient la variable OC_PASS lue par occ :
# il n'apparaît jamais dans la liste des processus du serveur.
WITH_PASSWORD = 'export OC_PASS="$(cat)"; exec "$@"'


# Le modèle des nouveaux comptes : un dossier caché dans les données de Nextcloud, vu par lui sous /var/www/html/data.
TEMPLATE_FOLDER = "/srv/data/nextcloud/.jabba-modele"
TEMPLATE_TEXT = os.path.join(os.path.dirname(__file__), "nextcloud_modele", "Lis-moi.md")


# Immich en vitrine : son lien vers le dossier Photos, sous /srv/data (ni « .. », ni caractère de contrôle).
PHOTOS_FOLDER = re.compile(r"/srv/data(/[^/\x00-\x1f]+)+")


def _immich_photos(args):
    path = args.get("path")
    if not isinstance(path, str) or not PHOTOS_FOLDER.fullmatch(path) or {".", ".."} & set(path.split("/")):
        raise ActionError(f"Dossier Photos refusé : {path!r}")
    return ["sh", "-c", script("immich_photos"), "/opt/stacks/immich", path], 300


def _nextcloud_template(args):
    """Le « Lis-moi » de Jabba, seul fichier d'un nouveau compte Nextcloud (texte fixe, livré avec l'appli)."""
    with open(TEMPLATE_TEXT) as file:
        text = file.read()
    return ["sh", "-c", script("nextcloud_template"), "sh", TEMPLATE_FOLDER, text], 30


def _nextcloud(args):
    command = args.get("command")
    if command not in OCC_COMMANDS:
        raise ActionError(f"Commande Nextcloud refusée : {command!r}")
    arguments = args.get("arguments") or []
    if not isinstance(arguments, list) or len(arguments) > 40:
        raise ActionError("Arguments Nextcloud refusés")
    for argument in arguments:
        if not isinstance(argument, str) or len(argument) > 8192 or "\x00" in argument:
            raise ActionError(f"Argument Nextcloud refusé : {argument!r}"[:200])
    if command.startswith("config:system:") and (not arguments or arguments[0] not in OCC_SYSTEM_KEYS):
        raise ActionError(f"Réglage Nextcloud refusé : {arguments[:1]!r}")
    timeout = args.get("delay", 60)
    if not isinstance(timeout, int) or not 5 <= timeout <= 3600:
        raise ActionError(f"Délai refusé : {timeout!r}")
    if args.get("password"):
        return [
            "sh",
            "-c",
            WITH_PASSWORD,
            "sh",
            "docker",
            "exec",
            "-e",
            "OC_PASS",
            *OCC_BASE,
            command,
            *arguments,
        ], timeout
    return ["docker", "exec", *OCC_BASE, command, *arguments], timeout


ACTIONS = {
    "install_antivirus": _install_antivirus,
    "remove_antivirus": _remove_antivirus,
    "limit_antivirus": _limit_antivirus,
    "scan_files": _scan_files,
    "scan_disk": _scan_disk,
    "list_containers": _list_containers,
    "container_usage": _containers_usage,
    "container_image": _container_image,
    "container_gateway": _container_gateway,
    "image_details": _image_details,
    "container_running": _container_running,
    "jellyfin_gpu": _jellyfin_gpu,
    "tool": _tool,
    "tool_logs": _tool_logs,
    "tool_config": _tool_config,
    "tool_config_save": _tool_config_save,
    "custom_tool_install": _custom_tool_install,
    "tool_config_restore": _tool_config_restore,
    "domain_access": _domain_access,
    "install_optional_tool": _install_optional,
    "remove_optional_tool": _remove_optional,
    "remove_leftover_tool": _remove_leftover,
    "tool_address": _tool_address,
    "remove_domain_access": _remove_domain_access,
    "nextcloud": _nextcloud,
    "nextcloud_template": _nextcloud_template,
    "immich_photos": _immich_photos,
}
