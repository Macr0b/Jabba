"""Accès invités : ce que voient les personnes connectées au Wi-Fi, sans compte.

Deux portes vers les mêmes pages invités :
- le Wi-Fi : un petit serveur séparé (port 80, http://<serveur>.local), qui
  ne connaît QUE les pages invités. La connexion admin y est impossible. Il tourne
  dans son propre conteneur, sans aucun pouvoir : compte du serveur (pas root),
  aucune capacité Linux, système de fichiers en lecture seule. Il ne voit que
  /srv (les dossiers partagés) et son petit dossier d'état (donnees/porte-wifi/),
  jamais le reste des données de l'appli (comptes, clés, sessions…).
- Tailscale : l'appli, tant qu'on n'est pas connecté en admin.

Sur le Wi-Fi, il faut le code à 4 chiffres (ou le QR code qui le contient).
L'appareil est ensuite reconnu 7 jours, sauf si l'admin change le code.
Les invités ne voient que les dossiers et les outils choisis par l'admin.

Sommaire :
  read                  : l'état de l'accès invités (actif, code, dossiers, outils ouverts au Wi-Fi)
  write                 : enregistre cet état, lisible par le compte des invités
  prepare_state         : au démarrage de l'appli : dossier d'état des invités (et reprise des anciens emplacements)
  update                : change l'état d'un coup, sans qu'un autre geste s'intercale
  new_code              : tire un nouveau code ; les invités déjà entrés doivent le retaper
  prepare_guest_folder  : crée le dossier Invités au compte du serveur
  guest_cookie          : le cookie signé d'un invité qui a donné le bon code
  cookie_is_valid       : vrai si le cookie est signé, à jour (code inchangé) et pas expiré
  record_failure        : un code faux de plus pour cette adresse
  is_blocked            : vrai après 8 mauvais codes en 10 minutes depuis cette adresse ; ou, 30 en tout, la page
                          fermée à tous, de plus en plus longtemps (LOCK_STEPS : 10 min, 1 h, puis 24 h)
  watch_locks           : (appli) une alerte à chaque fermeture de la page (noté par la porte dans LOCKS_FILE)
  GLOBAL_LIMIT, LOCK_STEPS, LOCKS_FILE : le plafond, les durées de fermeture, le fichier des fermetures
  interne : _give_to_guest_account, _sign, _move_guest_folder, _locks, _locked_until

Les pages des invités (routes) sont dans routes/guests.py.
"""

import hashlib
import hmac
import os
import secrets
import threading
import time

import config
from services import json_files

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
# État partagé entre l'appli (qui l'écrit) et la porte du Wi-Fi (qui le lit) : un dossier à part.
STATE_FILE = os.environ.get("JABBA_INVITES_ETAT", os.path.join(DATA_DIR, "porte-wifi", "etat.json"))
OLD_STATE_FILE = os.path.join(DATA_DIR, "invites.json")  # avant la 0.11
# Dans « Mes dossiers » : ce que déposent les invités se retrouve dans Fichiers (avant la 0.20.5 : à part,
# invisible, d'où le déménagement au démarrage, _move_guest_folder). Son nom dit ce qu'il est : les invités
# du Wi-Fi le lisent en entier, rien de privé ne doit y être rangé.
GUEST_FOLDER = os.environ.get("JABBA_DOSSIER_INVITES", "/srv/data/dossiers/Partagé avec les invités")
OLD_GUEST_FOLDER = "/srv/data/invites"
COOKIE = "jabba_invite"
# Dépôts des invités : taille maximale d'un fichier, et place qu'on laisse toujours libre sur le disque.
MAX_FILE_BYTES = int(float(os.environ.get("JABBA_INVITES_MAX_GO", "4")) * 1024**3)
KEEP_FREE_BYTES = int(float(os.environ.get("JABBA_INVITES_LIBRE_GO", "5")) * 1024**3)
COOKIE_LIFETIME = 7 * 86400
STATIC_DIR = config.STATIC_DIR
_lock = threading.RLock()
GLOBAL_LIMIT = 30  # mauvais codes en 10 minutes, toutes adresses confondues
# Fermetures de la page, toutes adresses confondues : 10 minutes, puis 1 heure, puis 24 heures (comptées sur les
# dernières 24 heures). Essayer les 10 000 codes prend alors des mois, au lieu d'un jour ou deux.
LOCK_STEPS = (600, 3600, 86400)
# Écrit par la porte du Wi-Fi (son dossier d'état), lu par l'appli pour prévenir l'admin.
LOCKS_FILE = os.path.join(os.path.dirname(STATE_FILE), "fermetures.json")
SEEN_FILE = os.path.join(DATA_DIR, "invites-fermetures-vues.json")  # appli seulement
_failures = {}  # ip -> [horodatages]


# ---------------------------------------------------------------- réglages
def read():
    state = json_files.load(STATE_FILE)
    state.setdefault("active", False)
    state.setdefault("code", "%04d" % secrets.randbelow(10000))
    state.setdefault("generation", 1)
    state.setdefault("secret", secrets.token_hex(32))
    state.setdefault("folders", [{"id": "invites", "name": "Invités", "path": GUEST_FOLDER, "mode": "drop"}])
    state.setdefault("wifi", {"jellyfin": True})  # outils joignables depuis le Wi-Fi
    state.setdefault("tools", [])  # copie tenue à jour par l'appli : {id, nom, role, port, actif}
    state.setdefault("address", None)  # adresse IP du serveur sur le Wi-Fi
    return state


def write(state):
    with _lock:
        json_files.save(STATE_FILE, state, private=True, before_replace=_give_to_guest_account)


GUEST_UID = int(os.environ.get("JABBA_UID", "1000"))
GUEST_GID = int(os.environ.get("JABBA_GID", "1000"))


def _give_to_guest_account(path):
    """L'appli (root) écrit l'état ; la porte du Wi-Fi le lit avec le compte du serveur."""
    if os.geteuid() == 0:
        try:
            os.chown(path, GUEST_UID, GUEST_GID)
        except OSError:
            pass


def prepare_state():
    """Au démarrage de l'appli : dossier d'état des invités (et reprise de l'ancien emplacement)."""
    folder = os.path.dirname(STATE_FILE)
    os.makedirs(folder, exist_ok=True)
    if os.path.exists(OLD_STATE_FILE) and not os.path.exists(STATE_FILE):
        os.replace(OLD_STATE_FILE, STATE_FILE)
    if not os.path.exists(STATE_FILE):
        write(read())  # code et secret créés une fois pour toutes, ici
    _move_guest_folder()
    if os.geteuid() == 0:
        os.chmod(folder, 0o700)
        _give_to_guest_account(folder)
        _give_to_guest_account(STATE_FILE)


def _move_guest_folder():
    """Le dépôt des invités quitte l'ancien dossier invisible pour « Mes dossiers › Partagé avec les invités » (même disque :
    un simple renommage). Rien ne bouge si le nouveau existe déjà ou si l'ancien n'est plus utilisé."""

    def move(state):
        old = next((f for f in state["folders"] if f.get("path") == OLD_GUEST_FOLDER), None)
        if old is None or GUEST_FOLDER == OLD_GUEST_FOLDER or os.path.exists(GUEST_FOLDER):
            return
        try:
            if os.path.isdir(OLD_GUEST_FOLDER):
                os.makedirs(os.path.dirname(GUEST_FOLDER), exist_ok=True)
                os.rename(OLD_GUEST_FOLDER, GUEST_FOLDER)
        except OSError:
            return  # l'ancien reste utilisé : rien de perdu
        old["path"] = GUEST_FOLDER

    update(move)


def update(function):
    with _lock:
        state = read()
        current_state = function(state)
        write(state)
        return current_state


def new_code():
    def f(state):
        state["code"] = "%04d" % secrets.randbelow(10000)
        state["generation"] += 1  # les invités déjà reconnus doivent ressaisir le code
        return state["code"]

    return update(f)


def prepare_guest_folder():
    try:
        os.makedirs(GUEST_FOLDER, exist_ok=True)
        stat = os.stat(os.path.dirname(GUEST_FOLDER))
        os.chown(GUEST_FOLDER, 1000, stat.st_gid or 1000)
    except OSError:
        pass


# ---------------------------------------------------------------- cookie invité
def _sign(state, content):
    return hmac.new(bytes.fromhex(state["secret"]), content.encode(), hashlib.sha256).hexdigest()[:32]


def guest_cookie(state):
    expiry = int(time.time()) + COOKIE_LIFETIME
    content = f"{state['generation']}.{expiry}"
    return f"{content}.{_sign(state, content)}"


def cookie_is_valid(state, value):
    try:
        generation, expiry, signature = (value or "").split(".")
    except ValueError:
        return False
    return (
        hmac.compare_digest(signature, _sign(state, f"{generation}.{expiry}"))
        and int(generation) == state["generation"]
        and int(expiry) > time.time()
    )


def record_failure(address):
    """Un code faux depuis cette adresse : au bout de 8 en 10 minutes, elle est bloquée (is_blocked)."""
    _failures.setdefault(address, []).append(time.time())


def _locks(now):
    """Les fermetures des deux derniers jours (assez pour savoir combien précèdent la dernière)."""
    return [moment for moment in json_files.load(LOCKS_FILE, {}).get("locks", []) if moment > now - 2 * 86400]


def _locked_until(locks):
    """Fin de la dernière fermeture : la n-ième en 24 heures (comptées avant elle) dure LOCK_STEPS[n-1]."""
    if not locks:
        return 0
    last = max(locks)
    count = len([moment for moment in locks if moment > last - 86400])
    return last + LOCK_STEPS[min(count, len(LOCK_STEPS)) - 1]


def is_blocked(address):
    """8 mauvais codes en 10 minutes depuis cette adresse ; ou 30 depuis toutes les adresses ensemble (quelqu'un
    qui change d'adresse pour essayer les 10 000 codes) : la page se ferme à tous, de plus en plus longtemps."""
    now = time.time()
    locks = _locks(now)
    if _locked_until(locks) > now:
        return True
    for key in list(_failures):
        _failures[key] = [attempts for attempts in _failures[key] if attempts > now - 600]
        if not _failures[key]:
            del _failures[key]
    if sum(len(attempts) for attempts in _failures.values()) >= GLOBAL_LIMIT:
        _failures.clear()  # à la réouverture, on recompte de zéro
        json_files.save(LOCKS_FILE, {"locks": [*locks, int(now)]})
        return True
    return len(_failures.get(address, [])) >= 8


def watch_locks(send):
    """(Appli) Une alerte par nouvelle fermeture de la page des invités. `send` : notifications.send."""
    locks = json_files.load(LOCKS_FILE, {}).get("locks", [])
    seen = json_files.load(SEEN_FILE, {}).get("last", 0)
    fresh = [moment for moment in locks if moment > seen]
    if not fresh:
        return
    json_files.save(SEEN_FILE, {"last": max(fresh)})
    duration = _locked_until(_locks(max(fresh))) - max(fresh)
    how_long = {600: "10 minutes", 3600: "1 heure"}.get(duration, "24 heures")
    send(
        "security",
        "Invités : quelqu'un essaie des codes",
        f"Trop de codes faux sur la page des invités : elle est fermée {how_long}. "
        "Si ce n'est pas un invité maladroit, change le code (Invités › Nouveau code).",
        "/#/invites",
        family="admin",
    )
