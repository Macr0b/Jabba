"""Mise à jour de l'appli depuis son dépôt GitHub public.

Le serveur regarde la dernière version publiée (une « release » vX.Y.Z).
Rien ne s'installe tout seul : l'admin clique, le serveur télécharge le code
de cette version, reconstruit l'appli et la relance. .env et donnees/ ne sont
jamais touchés (ils ne sont pas dans le dépôt).

Signature : chaque version publiée a, sur la branche main du dépôt, un fichier
signatures/<tag>.sig : sa première ligne est le texte signé, « jabba <tag> <commit> »,
suivie de la signature SSH faite avec une clé qui ne quitte pas l'ordinateur du mainteneur. Avant d'installer quoi que ce soit, le
serveur vérifie cette signature avec la clé publique de la version DÉJÀ installée
(cle_publication.pub, figée dans l'appli qui tourne) : un compte GitHub piraté ne
suffit pas à faire installer du code. Sans signature valable, rien ne s'installe.

Sommaire :
  publication_key  : la clé publique qui signe les versions (celle de la version installée), ou None
  signed_text      : le texte signé pour une version (« jabba vX commit »)
  version_tuple    : « 0.16.6 » → (0, 16, 6), ou None si illisible
  latest_release   : {'version': '0.5.1', 'tag': 'v0.5.1', 'notes': '...', 'date': '...'} ou None
  is_newer         : vrai si l'autre version est plus récente que l'actuelle
  install_script   : commande lancée sur le serveur, hors du conteneur (elle survit au redémarrage de l'appli)
  app_folder       : le dossier de l'appli sur le serveur, ou None
  update_state     : où en est la dernière installation lancée : en_cours, echec (avec le détail) ou termine
  update_progress  : étape et pourcentage, lus dans ce que la mise à jour écrit au fur et à mesure
  watch_rollback   : au démarrage d'une version remise après une mise à jour qui ne démarrait pas : l'alerte
  interne : ROLLBACK_MARK, ROLLBACK_FILE, SAVED, _answers, _rollback, _tell_once, _failed

Filet : avant d'installer, les fichiers de réglages de l'appli (donnees/*, sans ses dossiers d'aperçus) sont
copiés à côté. Si la nouvelle version ne répond pas dans les 3 minutes (ou ne se construit pas), le script remet
la version d'avant et ces réglages tels qu'ils étaient (la nouvelle version a pu les transformer au démarrage),
puis laisse une marque (donnees/maj-retour.json) que l'appli, revenue, lit pour prévenir.
"""

import os
import re
import time

import httpx

import config

RE_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
KEY_FILE = os.path.join(config.APP_DIR, "cle_publication.pub")
RE_KEY = re.compile(r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) [A-Za-z0-9+/=]{40,800}( [\w@.+ -]{0,100})?$")
SIGNATURE_NAMESPACE = "jabba"  # « namespace » de ssh-keygen -Y : une signature faite pour autre chose ne vaut rien ici
REFUSAL_MARK = "JABBA-SIGNATURE-REFUSEE"
ROLLBACK_MARK = "JABBA-RETOUR-VERSION"
ROLLBACK_FILE = os.path.join(os.environ.get("JABBA_DATA", "/data"), "maj-retour.json")
SAVED = "donnees-avant-maj"  # à côté de donnees/, dans le dossier de l'appli


def publication_key():
    """La clé publique qui signe les versions (celle de la version installée), ou None."""
    try:
        with open(KEY_FILE) as file:
            lines = [line.strip() for line in file if line.strip() and not line.startswith("#")]
    except OSError:
        return None
    return lines[0] if lines and RE_KEY.match(lines[0]) else None


def signed_text(tag, commit):
    return f"jabba {tag} {commit}"


_CACHE = {"t": 0, "v": None}


def version_tuple(version):
    match = RE_VERSION.match(version or "")
    return tuple(int(done_steps) for done_steps in match.groups()) if match else None


def latest_release(repository, force=False):
    """{'version': '0.5.1', 'tag': 'v0.5.1', 'notes': '...', 'date': '...'} ou None."""
    if not repository or not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        return None
    if not force and time.time() - _CACHE["t"] < 6 * 3600 and _CACHE["v"] is not None:
        return _CACHE["v"]
    try:
        response = httpx.get(
            f"https://api.github.com/repos/{repository}/releases/latest",
            timeout=15,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "jabba-app"},
        )
    except httpx.HTTPError:
        return _CACHE["v"]
    if response.status_code != 200:
        return _CACHE["v"]
    data = response.json()
    tag = data.get("tag_name", "")
    if not version_tuple(tag):
        return None
    version = {
        "version": tag.lstrip("v"),
        "tag": tag,
        "notes": (data.get("body") or "")[:3000],
        "date": data.get("published_at"),
    }
    _CACHE.update(t=time.time(), v=version)
    return version


def is_newer(current, other):
    current_tuple, other_tuple = version_tuple(current), version_tuple(other)
    return bool(current_tuple and other_tuple and other_tuple > current_tuple)


# Depuis la 0.15, l'appli n'a plus accès à tous les appareils : la carte graphique lui est donnée
# par compose.yaml (JABBA_GPU), posée ici pour les installations d'avant (même ligne qu'installer.sh).
GPU_SETTING = (
    "[ -e /dev/dri/renderD128 ] && ! grep -q '^JABBA_GPU=' .env && echo 'JABBA_GPU=/dev/dri/renderD128' >> .env"
)


def install_script(folder, tag, key):
    """Commande lancée sur le serveur, hors du conteneur (elle survit au redémarrage de l'appli).

    Étapes : récupérer le dépôt, vérifier la signature de cette version avec `cle`
    (la clé de la version installée), puis installer exactement le commit signé.
    """
    if not re.fullmatch(r"/[\w./-]+", folder) or not RE_VERSION.match(tag):
        raise ValueError("Paramètres inattendus")
    if not key or not RE_KEY.match(key):
        raise ValueError("Pas de clé de publication : mise à jour impossible")
    # git tourne avec le compte propriétaire du dossier : les fichiers restent à son nom.
    # Avant, on lui rend tout ce qui ne lui appartient plus (traces d'anciennes installations
    # faites en root), sauf donnees/ qui reste à l'appli.
    owner = f"$(stat -c %U:%G '{folder}')"
    restore_owner = (
        f"find '{folder}' -path '{folder}/donnees' -prune -o ! -user \"$(stat -c %U '{folder}')\" "
        f'-exec chown -h "{owner}" {{}} +'
    )
    git_command = f"runuser -u \"$(stat -c %U '{folder}')\" -- git"
    # Le fichier de signature de cette version, sur main : « jabba <tag> <commit> » puis la signature.
    # Toute étape qui échoue (fichier absent, ligne inattendue, signature fausse) = refus.
    verify = (
        "T=$(mktemp -d) && trap 'rm -rf \"$T\"' EXIT && "
        f"printf '%s %s\\n' {SIGNATURE_NAMESPACE} '{key}' > \"$T/cles\" && "
        f"if {git_command} show 'refs/remotes/origin/main:signatures/{tag}.sig' > \"$T/fichier\" 2>/dev/null"
        ' && LIGNE=$(head -n 1 "$T/fichier")'
        f' && [ "${{LIGNE% *}}" = "jabba {tag}" ] && SHA="${{LIGNE##* }}"'
        ' && printf %s "$SHA" | grep -Eqx "[0-9a-f]{40}"'
        ' && sed -n \'/^-----BEGIN SSH SIGNATURE-----$/,/^-----END SSH SIGNATURE-----$/p\' "$T/fichier" > "$T/sig"'
        f' && printf %s "$LIGNE" | ssh-keygen -Y verify -f "$T/cles" -I {SIGNATURE_NAMESPACE} -n {SIGNATURE_NAMESPACE} -s "$T/sig"'
        f' && {git_command} cat-file -e "$SHA^{{commit}}"; then echo "Signature valable : {tag} ($SHA)"; '
        f"else echo '{REFUSAL_MARK} : la version {tag} n est pas signée par la clé attendue, rien n a été installé.'; exit 1; fi"
    )
    keep = f"AVANT=$({git_command} rev-parse HEAD) && rm -rf {SAVED} && mkdir {SAVED} && "
    keep += f"{{ [ ! -d donnees ] || find donnees -maxdepth 1 -type f -exec cp -p {{}} {SAVED}/ \\; ; }} && "
    return (
        f"cd '{folder}' && {restore_owner} && {git_command} fetch --quiet --tags --force origin && {verify} && "
        f'{keep}{git_command} -c advice.detachedHead=false checkout --quiet --force "$SHA" && '
        f"{{ {GPU_SETTING} || true; }} && "
        f"if docker compose up -d --build && {_answers()}; then docker image prune -f; rm -rf {SAVED}; "
        f"else {_rollback(tag, git_command)}; fi"
    )


def _answers():
    """Vrai si l'appli répond (deux fois de suite, à 5 s d'écart) dans les 3 minutes : un refus d'accès compte comme
    une réponse, l'important est qu'elle tourne."""
    ask = (
        "docker exec jabba-app python -c \"import http.client as h; c = h.HTTPConnection('127.0.0.1', 8090, timeout=5);"
        " c.request('GET', '/sw.js'); c.getresponse()\" >/dev/null 2>&1"
    )
    return (
        f'{{ ok=0; for i in $(seq 1 36); do if {ask}; then ok=$((ok + 1)); [ "$ok" -ge 2 ] && break; '
        'else ok=0; fi; sleep 5; done; [ "$ok" -ge 2 ]; }'
    )


def _rollback(tag, git_command):
    """La version d'avant et ses réglages, puis la marque que l'appli revenue lira (watch_rollback)."""
    return (
        f'echo "{ROLLBACK_MARK} : la version {tag} ne démarrait pas, retour à la version d avant"; '
        f'{git_command} -c advice.detachedHead=false checkout --quiet --force "$AVANT"; '
        f"cp -p {SAVED}/* donnees/ 2>/dev/null; "
        f'printf \'{{"version": "{tag}", "at": %s}}\\n\' "$(date +%s)" > donnees/maj-retour.json; '
        "docker compose up -d --build; exit 1"
    )


# ---- ajouté au découpage de main.py
import os
import re

import config
from host import commands
from services import activity_log, json_files, notifications
from version import VERSION


# ---------------------------------------------------------------- mise à jour de l'appli
def app_folder():
    code, output, _ = commands.run_action("app_folder")
    data = output.strip()
    return data if code == 0 and re.fullmatch(r"/[\w./-]+", data) else None


CURRENT_UPDATE = {"unit": None, "version": None, "start": 0, "reported": False}


def _tell_once(kind, title, text):
    if not CURRENT_UPDATE["reported"]:
        CURRENT_UPDATE["reported"] = True
        notifications.send(kind, title, text, "/#/systeme", family="app")


def _failed(detail):
    return {"status": "failed", "version": CURRENT_UPDATE["version"], "detail": detail}


def update_state():
    """Où en est la dernière installation lancée : en_cours, echec (avec le détail) ou termine."""
    if not CURRENT_UPDATE["unit"]:
        return {"status": "none"}
    unit_name = CURRENT_UPDATE["unit"] + ".service"
    _, active, _ = commands.run_action("task_state", unit=unit_name)
    _, log, _ = commands.run_action("task_log", unit=unit_name)
    lines = [line for line in log.splitlines() if line.strip()]
    version = CURRENT_UPDATE["version"]
    if active.strip() in ("active", "activating", "reloading"):
        since = int(time.time() - CURRENT_UPDATE["start"])
        return {"status": "running", "version": version, "since": since, **update_progress(lines)}
    if any(REFUSAL_MARK in line for line in lines):
        _tell_once(
            "security",
            "Mise à jour refusée",
            f"La version {version} publiée sur GitHub n'est pas signée par la clé attendue : rien n'a été installé. "
            "Si tu n'as rien publié toi-même, ton compte GitHub est peut-être piraté.",
        )
        return _failed(
            [
                "Signature refusée : cette version n'est pas signée par la clé attendue. Rien n'a été installé, l'appli actuelle continue."
            ]
        )
    if any(ROLLBACK_MARK in line for line in lines):  # l'alerte part de watch_rollback, au retour de l'appli
        return _failed(["Cette version ne démarrait pas : Jabba est revenu à la version d'avant, avec ses réglages."])
    if any("Failed with result" in line or "status=" in line and "status=0/" not in line for line in lines):
        ignored = ("Started ", "jabba-maj-")
        detail = [line for line in lines if not line.startswith(ignored) and "pam_unix" not in line][-6:]
        _tell_once(
            "updates", "Mise à jour échouée", f"La version {version} ne s'est pas installée. Détails dans Système."
        )
        return _failed(detail)
    return {"status": "done", "version": version}


def update_progress(lines):
    """Étape et pourcentage, lus dans ce que la mise à jour écrit au fur et à mesure."""
    text = "\n".join(lines)
    if re.search(r"Container \S+\s+(Recreate|Starting|Started|Running)", text):
        return {"step": "Redémarrage de l'appli", "percent": 92}
    steps = re.findall(r"\[(?:[\w-]+ )?(\d+)/(\d+)\]", text)
    if steps:
        done_steps, total_steps = (int(version) for version in steps[-1])
        return {
            "step": f"Construction de l'appli (étape {done_steps} sur {total_steps})",
            "percent": 20 + round(65 * done_steps / max(total_steps, 1)),
        }
    if "Signature valable" in text and not re.search(r"Building|building|load build definition", text):
        return {"step": "Signature vérifiée", "percent": 15}
    if re.search(r"Building|building|load build definition|resolve image config", text):
        return {"step": "Construction de l'appli", "percent": 20}
    return {"step": "Téléchargement de la nouvelle version", "percent": 8}


def watch_rollback():
    """Une mise à jour qui ne démarrait pas a été défaite par le script d'installation : prévenir, une fois."""
    data = json_files.load(ROLLBACK_FILE, None)
    if not data:
        return
    try:
        os.remove(ROLLBACK_FILE)
    except OSError:
        return
    version = str(data.get("version", "?"))[:20]
    activity_log.record("app", f"Mise à jour vers {version} défaite : elle ne démarrait pas, retour à {VERSION}")
    notifications.send(
        "updates",
        "Mise à jour annulée",
        f"La version {version} ne démarrait pas : Jabba est revenu tout seul à la version {VERSION}, avec ses réglages "
        "d'avant. Rien n'est perdu.",
        "/#/systeme",
        family="app",
    )
