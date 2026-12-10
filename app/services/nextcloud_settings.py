"""Les listes de réglages système de Nextcloud (adresses acceptées, relais de confiance), par occ.

Et le filet de sécurité des ordinateurs synchronisés : une suppression faite sur un ordinateur se
répercute partout, mais le fichier reste dans la corbeille de Nextcloud au moins 30 jours (60 au plus).
Un réglage choisi à la main dans Nextcloud (autre que celui d'origine, « auto ») est laissé tel quel.

Sommaire :
  system_list(key)          : les valeurs d'une liste (une par ligne), vide si absente
  add_to_system_list(key, value) : ajoute la valeur si elle n'y est pas déjà
  TRASH_RETENTION           : la durée de la corbeille (au moins 30 jours, au plus 60)
  keep_deleted_files()      : règle la corbeille si elle est encore au réglage d'origine ; vrai si changé
  TEMPLATE                  : le modèle des nouveaux comptes, vu par Nextcloud
  start_empty()             : un nouveau compte démarre avec le seul « Lis-moi » de Jabba ; vrai si changé

Les nouveaux comptes : Nextcloud y dépose d'origine ses fichiers d'exemple (vidéo, manuel, modèles…). Jabba
les remplace par un seul « Lis-moi » qui explique le principe. Un modèle choisi à la main est laissé tel quel.
"""

from host import commands

TRASH_RETENTION = "30, 60"


def system_list(key):
    code, output, _ = commands.occ(["config:system:get", key])
    return [line.strip() for line in output.splitlines() if line.strip()] if code == 0 else []


def add_to_system_list(key, value):
    values = system_list(key)
    if value not in values:
        commands.occ(["config:system:set", key, str(len(values)), "--value=" + value])


def keep_deleted_files():
    """Corbeille : au moins 30 jours, quoi qu'il arrive (le réglage d'origine peut la vider plus tôt)."""
    code, output, _ = commands.occ(["config:system:get", "trashbin_retention_obligation"])
    current = output.strip() if code == 0 else ""
    if current not in ("", "auto"):  # absent = réglage d'origine ; une autre valeur = choix de l'admin
        return False
    if code != 0 and output.strip():
        return False
    result, _, _ = commands.occ(["config:system:set", "trashbin_retention_obligation", "--value=" + TRASH_RETENTION])
    return result == 0


TEMPLATE = "/var/www/html/data/.jabba-modele"  # host/actions_tools.py : TEMPLATE_FOLDER, vu depuis Nextcloud


def start_empty():
    code, output, error = commands.occ(["config:system:get", "skeletondirectory"])
    if code != 0 and (output.strip() or error.strip()):  # Nextcloud absent ou muet : on repassera
        return False
    if (output.strip() if code == 0 else "") != "":  # déjà le nôtre, ou un modèle choisi à la main
        return False
    written, _, _ = commands.run_action("nextcloud_template")
    if written != 0:
        return False
    commands.occ(["config:system:set", "skeletondirectory", "--value=" + TEMPLATE])
    result, _, _ = commands.occ(["config:system:set", "templatedirectory", "--value="])  # pas de « Templates »
    return result == 0
