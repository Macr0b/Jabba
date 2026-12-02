"""Le vrai garde-fou d'un outil à toi ou d'une configuration modifiée : le fichier compose tel que Docker
le comprendra (« docker compose config --format json » : variables du .env remplacées, chemins relatifs
devenus absolus, écritures longues et courtes ramenées à la même forme), lu service par service.

La vérification sur le texte (host/actions_tools.compose_risks) donne vite une réponse claire ; celle-ci
ne peut pas être contournée par une écriture différente (« "privileged": yes », « ${RACINE}:/x » avec
RACINE=/ dans le .env, « ../../../etc:/x »…). Lancée par le serveur (host/scripts/tool_config_save.sh,
custom_install.sh) : le JSON sur l'entrée standard, les raisons d'un refus sur la sortie, code 2.

Sommaire :
  risks(config)        : les raisons de refuser (liste vide : rien de dangereux)
  main()               : lit l'entrée standard, écrit les raisons, sort avec 0 ou 2
  interne : _service_risks, _mount_risk, SENSITIVE, ALLOWED_MOUNTS, ALLOWED_DEVICES
"""

import json
import sys

SENSITIVE = ("/", "/etc", "/root", "/home", "/boot", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/proc", "/sys",
             "/run", "/var", "/opt", "/dev")  # fmt: skip
# Ce qu'on peut monter malgré tout : l'heure du serveur, les données, les outils eux-mêmes, la puce graphique.
ALLOWED_MOUNTS = ("/etc/localtime", "/etc/timezone", "/srv/", "/opt/stacks/", "/mnt/", "/media/", "/dev/dri")
ALLOWED_DEVICES = ("/dev/dri",)
HOST_MODES = ("pid", "ipc", "userns_mode", "cgroup", "uts")


def _mount_risk(source):
    path = "/" + str(source).strip("/")
    if path.startswith(ALLOWED_MOUNTS) or (path + "/").startswith(ALLOWED_MOUNTS):
        return None
    if "docker.sock" in path:
        return "la prise de Docker (la main sur tous les outils et le serveur)"
    if path in SENSITIVE or any(path.startswith(root + "/") for root in SENSITIVE if root != "/"):
        return f"le dossier {path} du serveur"
    return None


def _service_risks(name, service):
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
    for volume in service.get("volumes") or []:
        if volume.get("type") == "bind":
            risk = _mount_risk(volume.get("source", ""))
            if risk:
                found.append(f"{name} : {risk}")
    for device in service.get("devices") or []:
        source = device.get("source", "") if isinstance(device, dict) else str(device).split(":", 1)[0]
        if not str(source).startswith(ALLOWED_DEVICES):
            found.append(f"{name} : l'appareil {source} du serveur")
    return found


def risks(config):
    services = config.get("services") if isinstance(config, dict) else None
    if not isinstance(services, dict):
        return ["fichier compose illisible"]
    found = []
    for name, service in services.items():
        found += _service_risks(name, service if isinstance(service, dict) else {})
    return list(dict.fromkeys(found))


def main():
    try:
        found = risks(json.load(sys.stdin))
    except ValueError:
        found = ["fichier compose illisible"]
    if found:
        print("Refusé, pour la sécurité du serveur : " + " ; ".join(found) + ".")
        sys.exit(2)


if __name__ == "__main__":
    main()
