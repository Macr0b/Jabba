"""Le vrai garde-fou d'un outil à toi ou d'une configuration modifiée : le fichier compose tel que Docker
le comprendra (« docker compose config --format json » : variables du .env remplacées, chemins relatifs
devenus absolus, écritures longues et courtes ramenées à la même forme), lu service par service.

La vérification sur le texte (host/actions_tools.compose_risks) donne vite une réponse claire ; celle-ci
ne peut pas être contournée par une écriture différente (« "privileged": yes », « ${RACINE}:/x » avec
RACINE=/ dans le .env, « ../../../etc:/x »…). Lancée par le serveur (host/scripts/tool_config_save.sh,
custom_install.sh) : le JSON sur l'entrée standard, les raisons d'un refus sur la sortie, code 2.

Sommaire :
  risks(config, own)   : les raisons de refuser (liste vide : rien de dangereux) ; `own` : le dossier de
                         l'outil (/opt/stacks/<nom>), le seul de /opt qu'il peut monter
  main()               : lit l'entrée standard (et le dossier de l'outil en argument), écrit les raisons,
                         sort avec 0 ou 2
  interne : _service_risks, _rights_risks, _sources_risks, _top_level_risks, _volume_risk, _mount_risk, NETWORK_SHARES, SENSITIVE, ALLOWED_MOUNTS, ALLOWED_DEVICES
"""

import json
import sys

SENSITIVE = ("/", "/etc", "/root", "/home", "/boot", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/proc", "/sys",
             "/run", "/var", "/opt", "/dev")  # fmt: skip
# Ce qu'on peut monter malgré tout : l'heure du serveur, les données, les disques, la puce graphique — et le
# dossier de l'outil lui-même (`own`), jamais celui d'un autre outil ni de Jabba (ses secrets).
ALLOWED_MOUNTS = ("/etc/localtime", "/etc/timezone", "/srv/", "/mnt/", "/media/", "/dev/dri")
ALLOWED_DEVICES = ("/dev/dri",)
HOST_MODES = ("pid", "ipc", "userns_mode", "cgroup", "uts")


def _mount_risk(source, own=None):
    path = "/" + str(source).strip("/")
    if own and (path == own or path.startswith(own + "/")):
        return None
    if ".." in path.split("/"):
        return f"le dossier {path} du serveur"
    if path.startswith(ALLOWED_MOUNTS) or (path + "/").startswith(ALLOWED_MOUNTS):
        return None
    if "docker.sock" in path:
        return "la prise de Docker (la main sur tous les outils et le serveur)"
    if path in SENSITIVE or any(path.startswith(root + "/") for root in SENSITIVE if root != "/"):
        return f"le dossier {path} du serveur"
    return None


def _rights_risks(name, service):
    """Des droits sur le serveur lui-même : privilèges, capacités, processus, réseau, noyau."""
    found = []
    if service.get("privileged"):
        found.append(f"{name} : « privileged » (tous les droits sur le serveur)")
    if service.get("cap_add") or service.get("security_opt"):
        found.append(f"{name} : des droits supplémentaires (cap_add, security_opt)")
    for key in HOST_MODES:
        if str(service.get(key) or "").startswith("host"):
            found.append(f"{name} : partager les processus ou l'identité du serveur ({key})")
    if str(service.get("network_mode") or "") == "host":
        found.append(f"{name} : le réseau du serveur lui-même (network_mode: host), qui voit les services de Jabba")
    if service.get("device_cgroup_rules") or service.get("sysctls"):
        found.append(f"{name} : des réglages du noyau ou des appareils (device_cgroup_rules, sysctls)")
    for device in service.get("devices") or []:
        source = device.get("source", "") if isinstance(device, dict) else str(device).split(":", 1)[0]
        if not str(source).startswith(ALLOWED_DEVICES):
            found.append(f"{name} : l'appareil {source} du serveur")
    return found


def _sources_risks(name, service, own):
    """Des fichiers du serveur qui entrent dans le conteneur : dossiers montés, dossiers d'un autre
    conteneur, fichiers de variables, dossier de construction de l'image."""
    found = []
    for volume in service.get("volumes") or []:
        if isinstance(volume, dict) and volume.get("type") == "bind":
            risk = _mount_risk(volume.get("source", ""), own)
            if risk:
                found.append(f"{name} : {risk}")
    if service.get("volumes_from"):
        found.append(f"{name} : les dossiers d'un autre conteneur (volumes_from), peut-être ceux de Jabba")
    for entry in service.get("env_file") or []:
        path = entry.get("path") if isinstance(entry, dict) else entry
        if _mount_risk(path or "", own):
            found.append(f"{name} : lire un fichier du serveur ({path}) en variables")
    build = service.get("build")
    contexts = [build] if isinstance(build, str) else []
    if isinstance(build, dict):
        contexts = [build.get("context"), *(build.get("additional_contexts") or {}).values()]
    for context in filter(None, contexts):
        risk = None if "://" in str(context) else _mount_risk(context, own)
        if risk:
            found.append(f"{name} : construire l'image à partir de {risk}")
    return found


def _service_risks(name, service, own):
    return _rights_risks(name, service) + _sources_risks(name, service, own)


NETWORK_SHARES = ("nfs", "nfs4", "cifs")  # un partage d'un autre appareil du réseau (NAS) : permis


def _volume_risk(options, own):
    """Un volume nommé « local » avec driver_opts : un dossier du serveur (bind), un partage réseau, ou
    un disque monté directement (refusé)."""
    kind, device = options.get("type"), str(options.get("device") or "")
    if kind in (None, "none") or "bind" in str(options.get("o", "")):
        return _mount_risk(device, own)
    if kind in NETWORK_SHARES and not device.startswith("/"):
        return None
    return f"un disque monté directement ({kind} {device})"


def _top_level_risks(config, own):
    """Ce qui se déclare hors des services mais touche le serveur : un volume nommé qui est en fait un
    dossier ou un disque du serveur (driver_opts), un secret ou une config lus dans un fichier du serveur."""
    found = []
    for name, volume in (config.get("volumes") or {}).items():
        options = (volume or {}).get("driver_opts") or {}
        risk = _volume_risk(options, own) if options.get("device") else None
        if risk:
            found.append(f"volume {name} : {risk}")
    for kind in ("secrets", "configs"):
        for name, entry in (config.get(kind) or {}).items():
            path = (entry or {}).get("file")
            risk = _mount_risk(path, own) if path else None
            if risk:
                found.append(f"{kind} {name} : {risk}")
    return found


def risks(config, own=None):
    services = config.get("services") if isinstance(config, dict) else None
    if not isinstance(services, dict):
        return ["fichier compose illisible"]
    found = []
    for name, service in services.items():
        found += _service_risks(name, service if isinstance(service, dict) else {}, own)
    try:
        found += _top_level_risks(config, own)
    except AttributeError:
        found.append("fichier compose illisible")
    return list(dict.fromkeys(found))


def main():
    own = sys.argv[1].rstrip("/") if len(sys.argv) > 1 and sys.argv[1].startswith("/opt/stacks/") else None
    try:
        found = risks(json.load(sys.stdin), own)
    except ValueError:
        found = ["fichier compose illisible"]
    if found:
        print("Refusé, pour la sécurité du serveur : " + " ; ".join(found) + ".")
        sys.exit(2)


if __name__ == "__main__":
    main()
