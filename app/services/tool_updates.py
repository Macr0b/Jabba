"""Mises à jour des outils (Nextcloud, Jellyfin…) : y a-t-il une version plus récente de leur image ?

Sommaire
- parse_reference(image)                 : (registre, dépôt, étiquette) d'une image Docker.
- remote_digest(registry, repo, tag, get): l'empreinte publiée aujourd'hui pour cette étiquette.
- check_all()                            : compare chaque outil, garde le résultat, alerte une fois.
- summary()                              : le dernier résultat, outil par outil.
- watch_tool_updates()                   : appelé par la surveillance ; une fois par jour.

Principe : une image téléchargée garde l'empreinte (sha256) de ce que le registre
publiait ce jour-là. Si le registre publie aujourd'hui une autre empreinte pour la
même étiquette (« latest », « 32 »…), une version plus récente existe. On ne télécharge
rien ici : les outils qui se mettent à jour tout seuls (réglage d'office, services/tool_auto_update.py) le font
aux heures de travail, sans alerte ; pour les autres, une alerte, et le bouton « Mettre à jour » de l'Établi.
Délai de prudence (WAIT_SECONDS, 3 jours) : une version ne s'installe toute seule, et l'alerte n'arrive, qu'une
fois publiée depuis 3 jours (« ready »). Une image piégée ou ratée est en général repérée et retirée avant ; une
nouvelle publication dans l'intervalle relance le délai. Le bouton de l'Établi reste immédiat.
Les rouages cachés de l'Établi (tools.BEHIND_THE_SCENES : Caddy, ouvert sur Internet) se mettent à jour tout de
suite : leurs correctifs de sécurité n'attendent pas.
  forget  : après « Mettre à jour » : l'outil est à jour (on revérifiera au prochain passage)
  interne : WAIT_SECONDS, _read_state, _write_state, _anonymous_token, _http_get, _local_images, _entry, _tell
"""

import json
import os
import re
import time

import httpx

import config
from host import actions, commands
from services import background_tasks, json_files, notifications, tool_auto_settings, tools

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "mises-a-jour-outils.json")
CHECK_EVERY_SECONDS = 24 * 3600
WAIT_SECONDS = 3 * 24 * 3600
MANIFEST_TYPES = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
    ]
)


def _read_state():
    return json_files.load(STATE_FILE, {"tools": {}, "read": 0})


def _write_state(state):
    json_files.save(STATE_FILE, state)


# ---------------------------------------------------------------- registre
def parse_reference(image):
    """« nextcloud:32 » → (registry-1.docker.io, library/nextcloud, 32) ; « ghcr.io/a/b » → (ghcr.io, a/b, latest)."""
    image = image.split("@", 1)[0]
    name, tag = image, "latest"
    if ":" in image.rsplit("/", 1)[-1]:
        name, tag = image.rsplit(":", 1)
    first = name.split("/", 1)[0]
    if "/" in name and ("." in first or ":" in first or first == "localhost"):
        registry, repository = name.split("/", 1)
    else:
        registry, repository = "registry-1.docker.io", name
        if "/" not in repository:
            repository = "library/" + repository
    if registry == "docker.io":
        registry = "registry-1.docker.io"
    return registry, repository, tag


def _anonymous_token(challenge, get):
    """Jeton anonyme demandé au service indiqué par la réponse 401 (Docker Hub, ghcr.io, lscr.io…)."""
    fields = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    realm = fields.pop("realm", "")
    if not realm.startswith("https://"):
        return None
    response = get(realm, params=fields, headers={})
    if response.status_code != 200:
        return None
    body = response.json()
    return body.get("token") or body.get("access_token")


def remote_digest(registry, repository, tag, get):
    url = f"https://{registry}/v2/{repository}/manifests/{tag}"
    headers = {"Accept": MANIFEST_TYPES}
    response = get(url, headers=headers, method="HEAD")
    if response.status_code == 401:
        token = _anonymous_token(response.headers.get("www-authenticate", ""), get)
        if not token:
            return None
        headers["Authorization"] = "Bearer " + token
        response = get(url, headers=headers, method="HEAD")
    if response.status_code != 200:
        return None
    return response.headers.get("docker-content-digest")


def _http_get(url, params=None, headers=None, method="GET"):
    return httpx.request(method, url, params=params, headers=headers, timeout=20, follow_redirects=True)


# ---------------------------------------------------------------- ce qui tourne
def _local_images(container_names):
    """Pour chaque conteneur : son image, ses empreintes connues et sa version (étiquette OCI)."""
    found = {}
    for name in container_names:
        code, output, _ = commands.run_action("container_image", name=name)
        if code != 0 or "|" not in output:
            continue
        image, image_id = output.strip().split("|", 1)
        try:
            code, output, _ = commands.run_action("image_details", image=image_id)
        except actions.ActionError:
            continue
        if code != 0 or "|" not in output:
            continue
        digests_json, version = output.strip().split("|", 1)
        try:
            digests = [entry.split("@", 1)[1] for entry in json.loads(digests_json) if "@" in entry]
        except ValueError:
            digests = []
        found[name] = {"image": image, "fingerprints": digests, "version": version if version != "<no value>" else ""}
    return found


def _entry(tool, before, now, get):
    """Le résultat d'un outil : ses images plus récentes, depuis quand elles sont publiées, et si le délai est passé."""
    images = _local_images([container["name"] for container in tool["containers"]])
    newer, versions, published = [], [], []
    for image in images.values():
        registry, repository, tag = parse_reference(image["image"])
        try:
            digest = remote_digest(registry, repository, tag, get)
        except httpx.HTTPError:
            if before:
                return {**before, "read": int(now)}  # registre injoignable : ce qu'on savait reste (le délai aussi)
            digest = None
        if digest and image["fingerprints"] and digest not in image["fingerprints"]:
            newer.append(image["image"])
            published.append(digest)
        if image["version"]:
            versions.append(image["version"])
    same = bool(published) and before.get("published") == sorted(published)
    since = before.get("since", now) if same else now
    return {
        "name": tool["name"],
        "version": versions[0] if versions else "",
        "up_to_date": not newer,
        "images": newer,
        "published": sorted(published),
        "since": int(since),
        "ready": bool(newer) and now - since >= WAIT_SECONDS,
        "told": same and before.get("told", False),
        "read": int(now),
    }


def check_all(now=None, get=_http_get):
    now = time.time() if now is None else now
    previous = _read_state().get("tools", {})
    current = {}
    for tool in tools.list_tools():
        if tool["id"] in tools.SYSTEM_TOOLS or not tool.get("editable"):
            continue
        before = previous.get(tool["id"], {})
        entry = _entry(tool, before, now, get)
        current[tool["id"]] = entry
        if tool["id"] in tools.BEHIND_THE_SCENES:
            if entry["images"] and before.get("images") != entry["images"]:
                _tell(tool)
        elif entry["ready"] and not entry["told"]:
            _tell(tool)
            entry["told"] = True
    state = {"tools": current, "read": int(now)}
    _write_state(state)
    return state


def _tell(tool):
    """Nouvelle version : une alerte, ou la mise à jour tout de suite pour un rouage caché de l'Établi."""
    if tool["id"] in tools.BEHIND_THE_SCENES:
        args = {"folder": tool["folder"], "gesture": "update", "address": ""}
        background_tasks.start_task(f"Mise à jour de {tool['name']}", "tool", args, None, tool["id"])
        return
    if tool_auto_settings.applies(tool["id"]):
        return  # elle se fera toute seule aux heures de travail
    notifications.send(
        "updates",
        f"Mise à jour disponible : {tool['name']}",
        "Installe-la depuis l'Établi (bouton « Mettre à jour »). Tes réglages et tes fichiers sont conservés.",
        "/#/outils",
        family="tool",
    )


def summary():
    return _read_state()


def watch_tool_updates():
    if config.DEMO or time.time() - (_read_state().get("read") or 0) < CHECK_EVERY_SECONDS:
        return
    check_all()


def forget(pid):
    """Après « Mettre à jour » : l'outil est à jour (on revérifiera au prochain passage)."""
    state = _read_state()
    if pid in state.get("tools", {}):
        state["tools"][pid].update(up_to_date=True, images=[], published=[], ready=False, told=False)
        _write_state(state)
