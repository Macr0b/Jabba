"""Photos, étape 4 : Immich en vitrine. Immich montre le dossier Photos (bibliothèque externe, en lecture seule :
il ne peut rien y effacer ni changer) ; ce que tu fais dans Immich, c'est Jabba qui le fait sur les fichiers.

- Chaque dossier devient un album « 2024 › Vacances », tenu à jour ; un dossier renommé garde son album
  (reconnu à ses photos), un dossier disparu perd le sien (les photos ne bougent pas).
- Une photo mise à la corbeille dans Immich part dans la corbeille de Jabba (30 jours, déclic entier) ;
  restaurée dans Immich (pendant ces 30 jours), elle revient à sa place.
- Une photo de « À ranger » ajoutée à un album d'un dossier est rangée dans ce dossier (comme Trier, et
  « Annuler » de Trier marche aussi) ; un nouvel album fait seulement de photos de « À ranger » devient un
  dossier du même nom. Un album qui mêle des photos déjà rangées reste un simple album d'Immich.
- Une photo déplacée par Jabba réapparaît dans Immich à sa nouvelle place (nouvelle fiche) ; l'ancienne fiche,
  « hors ligne », est effacée d'Immich, jamais un fichier. Si le disque des photos est débranché (plus de la
  moitié hors ligne), on ne touche à rien.
- Changer une photo d'album, renommer l'album d'un dossier, un album « À imprimer · … » : voir
  services/photos_showcase_actions.py.
Toutes les 2 minutes, et seulement s'il y a du nouveau (l'index de Jabba ou les albums d'Immich ont changé).

Sommaire :
  DATA_ROOT, PHOTOS_INSIDE, DISKS, SCAN_GRACE, KEEP_TRASH, EXCLUDE
  container_path(real)  : le chemin d'un dossier du serveur vu par Immich (/srv/data -> /jabba/data)
  status()              : pour l'écran Photos : relié ?, à reconnecter ?, dernier passage, albums, erreur
  after_install(who)    : Immich (ré)installé : on le relie et on branche le dossier Photos (sans rien taper)
  connect(email, password, who) : relie avec ton compte Immich (noté dans Identifiants), puis branche
  disconnect(who)       : débranche : la bibliothèque et les albums de Jabba quittent Immich (pas les fichiers)
  watch()               : le passage régulier (watchers.py)
  sync_now(who)         : un passage tout de suite
  interne : _lock, _load, _save, _relative, _assets, _link_folder, _library, _plug, _tick, _index_stamp, _trash_declic,
            _follow_trash, _follow_restores, _restore, _file_from_albums, _album_folder, _albums_from_folders, _fill_album,
            _renamed, _clean_ghosts, _label, _now
"""

import collections
import datetime
import os
import threading
import time

from host import commands
from services import (
    activity_log,
    disk_browser,
    immich_api,
    json_files,
    photos,
    photos_media,
    photos_showcase_actions,
    photos_sort,
)
from services.immich_api import ImmichError, NeedLogin

# Ce qu'Immich voit (host/catalog.py) : le dossier Photos seul, par un lien, s'il est sur le disque de données ;
# les disques branchés s'il est sur l'un d'eux.
DATA_ROOT, PHOTOS_INSIDE = "/srv/data", "/jabba/photos"
DISKS = ("/srv/disques", "/jabba/disques")
SCAN_GRACE = 90  # secondes laissées à Immich pour relire le dossier après un changement
KEEP_TRASH = 30 * 86400
EXCLUDE = ["**/.*/**", "**/@eaDir/**", "**/#recycle/**"]
STATE_FILE = os.path.join(photos.DATA_DIR, "photos-vitrine.json")
_lock = threading.Lock()


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def _load():
    state = json_files.load(STATE_FILE, {})
    for name in ("albums", "seen", "samples", "trashed"):
        state.setdefault(name, {})
    return state


def _save(state):
    json_files.save(STATE_FILE, state)


def container_path(real):
    """Le dossier Photos vu par Immich ; None s'il n'est ni sur le disque de données ni sur un disque branché."""
    if real and real.startswith(DATA_ROOT + "/"):
        return PHOTOS_INSIDE
    if real and real.startswith(DISKS[0] + "/"):
        return DISKS[1] + real[len(DISKS[0]) :]
    return None


def _link_folder(real):
    """Le lien d'Immich vers le dossier Photos (sur le disque de données) ; Immich redémarre s'il change."""
    if not real.startswith(DATA_ROOT + "/"):
        return
    code, _, error_output = commands.run_action("immich_photos", path=real)
    if code != 0:
        raise ImmichError("Immich n'a pas pu recevoir le dossier Photos : " + error_output[-200:])
    deadline = time.time() + 300
    while not immich_api.ping() and time.time() < deadline:  # le temps qu'Immich redémarre
        time.sleep(3)


def _label(folder):
    return folder.replace("/", " › ")


def _relative(asset, base):
    path = asset.get("originalPath") or ""
    return path[len(base) + 1 :] if path.startswith(base + "/") else None


def _assets(filters):
    """Toutes les fiches qui répondent aux filtres (par pages de 1000)."""
    found, page = [], 1
    while page and page < 500:
        answer = immich_api.call("POST", "/search/metadata", json={**filters, "page": page, "size": 1000})
        block = (answer or {}).get("assets") or {}
        found += block.get("items") or []
        page = int(block["nextPage"]) if block.get("nextPage") else None
    return found


# ---------------------------------------------------------------- relier, débrancher, état
def _library(link, base):
    """La bibliothèque externe du dossier Photos : créée, ou remise sur le bon dossier ; puis relue."""
    known = {library["id"]: library for library in immich_api.call("GET", "/libraries") or []}
    library = known.get(link.get("library_id"))
    if library is None:
        library = immich_api.call(
            "POST",
            "/libraries",
            json={
                "ownerId": link["user_id"],
                "name": "Photos (Jabba)",
                "importPaths": [base],
                "exclusionPatterns": EXCLUDE,
            },
        )
        immich_api.set_link(library_id=library["id"])
    elif library.get("importPaths") != [base]:
        immich_api.call(
            "PUT", f"/libraries/{library['id']}", json={"importPaths": [base], "exclusionPatterns": EXCLUDE}
        )
    immich_api.call("POST", f"/libraries/{library['id']}/scan")
    return library["id"]


def _plug(who):
    real = photos.root_real()
    base = container_path(real) if real else None
    if base is None:
        raise ImmichError("Le dossier Photos doit être sur le disque de données ou sur un disque branché.")
    _link_folder(real)
    link = immich_api.link()
    _library(link, base)
    with _lock:
        state = _load()
        state.update(enabled=True, need_login=False, error=None, root=real, scan_at=time.time(), scanned=_index_stamp())
        _save(state)
    activity_log.record("tool", "Photos : Immich montre le dossier Photos (vitrine)", who)


def after_install(who=None):
    """Appelé après l'installation d'Immich (tool_setup) : une ligne de compte rendu."""
    if not photos.is_enabled():
        return ""
    try:
        _plug(who)
        return "Immich montre ton dossier Photos ; ses albums suivent tes dossiers."
    except NeedLogin:
        with _lock:
            state = _load()
            state["need_login"] = True
            _save(state)
        return "Pour brancher Immich sur ton dossier Photos : Photos › Immich, ton e-mail et ton mot de passe Immich."
    except ImmichError as error:
        return f"Immich n'a pas pu être branché sur ton dossier Photos : {error}"


def connect(email, password, who=None):
    try:
        immich_api.save_login(email, password)
    except NeedLogin as error:
        raise ValueError("Immich refuse cet e-mail ou ce mot de passe.") from error
    _plug(who)


def disconnect(who=None):
    link = immich_api.linked()
    with _lock:
        state = _load()
        try:
            for album_id in state["albums"]:
                immich_api.call("DELETE", f"/albums/{album_id}")
            if link and link.get("library_id"):
                immich_api.call("DELETE", f"/libraries/{link['library_id']}")
        except ImmichError:
            pass  # Immich arrêté : on oublie quand même de notre côté
        _save({})
    immich_api.unlink()
    activity_log.record("tool", "Photos : Immich débranché du dossier Photos (les fichiers ne bougent pas)", who)


def status():
    state = _load()
    link = immich_api.linked()
    return {
        "linked": bool(link and state.get("enabled")),
        "need_login": bool(state.get("need_login")),
        "email": (link or {}).get("email"),
        "albums": len(state["albums"]),
        "last_run": state.get("last_run"),
        "error": state.get("error"),
        "trashed": len(state["trashed"]),
    }


# ---------------------------------------------------------------- le passage régulier
def _index_stamp():
    try:
        return os.stat(photos.INDEX_FILE).st_mtime_ns
    except OSError:
        return 0


def watch():
    state = _load()
    real = photos.root_real()
    if not state.get("enabled") or not immich_api.linked() or not real:
        return
    if state.get("root") and state["root"] != real:
        try:
            _plug("Jabba")  # le dossier Photos a déménagé : Immich le suit
        except ImmichError as error:
            with _lock:
                state = _load()
                state["error"] = str(error)
                _save(state)
            return
    sync_now()


def sync_now(who=None):
    with _lock:
        state = _load()
        try:
            _tick(state, immich_api.linked())
            state["error"] = None
        except ImmichError as error:
            state["error"] = str(error)
        state["last_run"] = int(time.time())
        _save(state)
    return status()


def _tick(state, link):
    base = container_path(photos.root_real() or "")
    if not link or not base or not link.get("library_id"):
        raise ImmichError("Immich n'est pas branché sur le dossier Photos.")
    _follow_restores(state, link)
    _follow_trash(state, link, base)
    stamp = _index_stamp()
    if stamp != state.get("scanned"):
        immich_api.call("POST", f"/libraries/{link['library_id']}/scan")
        state.update(scanned=stamp, scan_at=time.time())
        return
    if time.time() - state.get("scan_at", 0) < SCAN_GRACE:
        return  # Immich relit le dossier : on attend le prochain passage
    albums = {album["id"]: album for album in immich_api.call("GET", "/albums") or []}
    changed = [album_id for album_id, album in albums.items() if state["seen"].get(album_id) != album.get("updatedAt")]
    photos_showcase_actions.sync_prints(state, albums, base)
    if photos_showcase_actions.renames(state, albums, base):
        return  # un dossier renommé : Immich le relira au prochain passage
    if _file_from_albums(state, albums, changed, base):
        return  # des photos rangées : Immich les relira au prochain passage
    if changed or state.get("synced") != stamp:
        assets = _assets({"libraryId": link["library_id"], "withDeleted": True})
        if photos_showcase_actions.refile(state, changed, base, assets):
            return  # des photos changées d'album
        _albums_from_folders(state, albums, assets, base)
        _clean_ghosts(state, assets, base)
        state["synced"] = stamp
        albums = immich_api.call("GET", "/albums") or []
        state["seen"] = {album["id"]: album.get("updatedAt") for album in albums}


# ---------------------------------------------------------------- la corbeille d'Immich -> celle de Jabba
def _trash_declic(relative):
    """Le déclic entier (Live Photo, RAW + JPEG) à la corbeille de Jabba ; ce qu'il faut pour le restaurer."""
    base = photos.root_path()
    with photos_sort._lock:
        index = photos._index()
        key = photos_media.group_key(relative.replace("/", os.sep))
        members = [path for path in index if photos_media.group_key(path) == key] or [relative.replace("/", os.sep)]
        gone = []
        for path in sorted(members):
            if not os.path.exists(os.path.join(photos.root_real(), path)):
                continue
            identifier = disk_browser.delete(base + "/" + path.replace(os.sep, "/"), *photos._disks())
            gone.append({"path": path.replace(os.sep, "/"), "trash": identifier, "entry": index.pop(path, None)})
        photos._save_index(index)
    return gone


def _follow_trash(state, link, base):
    since = state.get("trash_since") or _now()
    state["trash_since"] = _now()
    trashed = _assets({"libraryId": link["library_id"], "withDeleted": True, "trashedAfter": since})
    count = 0
    for asset in trashed:
        relative = _relative(asset, base)
        if not asset.get("isTrashed") or asset.get("isOffline") or not relative or asset["id"] in state["trashed"]:
            continue
        gone = _trash_declic(relative)
        if gone:
            state["trashed"][asset["id"]] = {"t": int(time.time()), "files": gone}
            count += len(gone)
    if count:
        activity_log.record(
            "file", f"Photos : {count} fichier(s) mis à la corbeille depuis Immich (30 jours)", "Immich"
        )


def _follow_restores(state, link):
    """Une photo restaurée dans Immich (ou partie de sa corbeille) : la corbeille de Jabba la rend."""
    if not state["trashed"]:
        return
    month = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=31)
    since = month.isoformat().replace("+00:00", "Z")
    trashed = _assets({"libraryId": link["library_id"], "withDeleted": True, "trashedAfter": since})
    still = {asset["id"] for asset in trashed if asset.get("isTrashed")}
    for asset_id, item in list(state["trashed"].items()):
        if asset_id in still and time.time() - item["t"] < KEEP_TRASH:
            continue
        state["trashed"].pop(asset_id)
        if asset_id in still:
            continue  # 30 jours passés : la corbeille de Jabba s'en occupe
        try:
            back = immich_api.call("GET", f"/assets/{asset_id}")
        except ImmichError:
            continue  # effacée d'Immich pour de bon : rien à rendre
        if back and not back.get("isTrashed"):
            _restore(item["files"])


def _restore(files):
    with photos_sort._lock:
        index = photos._index()
        for item in files:
            try:
                disk_browser.restore(item["trash"], *photos._disks())
            except disk_browser.Refusal:
                continue  # déjà restauré, ou corbeille vidée
            if item.get("entry"):
                index[item["path"].replace("/", os.sep)] = item["entry"]
        photos._save_index(index)
    activity_log.record("file", f"Photos : {len(files)} fichier(s) restauré(s) depuis Immich", "Immich")


# ---------------------------------------------------------------- ranger depuis un album d'Immich
def _album_folder(state, album, inside):
    """Le dossier d'un album : le sien s'il est tenu par Jabba ; un nouveau si l'album n'a que des photos de
    « À ranger » ; sinon None (un album d'Immich à part, qu'on ne touche pas)."""
    if album["id"] in state["albums"]:
        return state["albums"][album["id"]]
    if photos_showcase_actions.print_name(album):
        return None  # un album « À imprimer » tient une sélection, pas un dossier
    if not inside or any(relative is None or not relative.startswith(photos.INBOX + "/") for relative in inside):
        return None
    try:
        folder = photos_sort.clean_folder(album.get("albumName"))
    except ValueError:
        return None
    state["albums"][album["id"]] = folder
    return folder


def _file_from_albums(state, albums, changed, base):
    moved = 0
    for album_id in changed:
        inside = [_relative(asset, base) for asset in _assets({"albumIds": [album_id]})]
        waiting = [relative for relative in inside if relative and relative.startswith(photos.INBOX + "/")]
        if not waiting:
            continue
        folder = _album_folder(state, albums[album_id], inside)
        if folder:
            moved += photos_sort.act(waiting, folder, [], "Immich")["moved"]
    return moved


# ---------------------------------------------------------------- les dossiers -> les albums
def _renamed(state, album_id, by_folder, taken):
    """Le nouveau nom d'un dossier disparu : celui qui a au moins la moitié de ses photos (empreintes)."""
    sample = set(state["samples"].get(album_id) or [])
    for folder, items in by_folder.items():
        if folder in taken or not sample:
            continue
        if len(sample & {asset.get("checksum") for asset in items}) * 2 >= len(sample):
            return folder
    return None


def _fill_album(album_id, wanted):
    inside = _assets({"albumIds": [album_id], "withDeleted": True})
    present = {asset["id"] for asset in inside}
    add = [asset_id for asset_id in wanted if asset_id not in present]
    gone = [asset["id"] for asset in inside if asset.get("isOffline") or asset.get("isTrashed")]
    if add:
        immich_api.call("PUT", f"/albums/{album_id}/assets", json={"ids": add})
    if gone:
        immich_api.call("DELETE", f"/albums/{album_id}/assets", json={"ids": gone})
    return sorted((present | set(add)) - set(gone))


def _albums_from_folders(state, albums, assets, base):
    by_folder = collections.defaultdict(list)
    for asset in assets:
        relative = _relative(asset, base)
        hidden = asset.get("visibility") == "hidden" or asset.get("isOffline") or asset.get("isTrashed")
        folder = os.path.dirname(relative or "")
        if not hidden and folder and folder != photos.INBOX and not folder.startswith(photos.INBOX + "/"):
            by_folder[folder].append(asset)
    managed = state["albums"]
    for album_id in [album_id for album_id in managed if album_id not in albums]:
        managed.pop(album_id)  # supprimé dans Immich : le dossier en aura un nouveau
    taken = {folder: album_id for album_id, folder in managed.items()}
    for album_id, folder in list(managed.items()):
        if folder in by_folder:
            continue
        new = _renamed(state, album_id, by_folder, taken)
        if new:
            immich_api.call("PATCH", f"/albums/{album_id}", json={"albumName": _label(new)})
            managed[album_id], taken[new] = new, album_id
        else:
            immich_api.call("DELETE", f"/albums/{album_id}")  # les photos restent
            managed.pop(album_id)
            state["samples"].pop(album_id, None)
            state.get("members", {}).pop(album_id, None)
    waiting = photos_showcase_actions.pulled(state)  # retirées de leur album : on attend de voir où elles vont
    for folder, items in by_folder.items():
        wanted = [asset["id"] for asset in items if asset["id"] not in waiting]
        album_id = taken.get(folder)
        if album_id is None:
            description = f"Le dossier « {folder} », tenu à jour par Jabba."
            body = {"albumName": _label(folder), "description": description, "assetIds": wanted}
            album_id = immich_api.call("POST", "/albums", json=body)["id"]
            managed[album_id] = folder
            state.setdefault("members", {})[album_id] = sorted(wanted)
        else:
            state.setdefault("members", {})[album_id] = _fill_album(album_id, wanted)  # pour voir ce qu'on en retire
        state["samples"][album_id] = sorted(asset.get("checksum") or "" for asset in items)[:50]


def _clean_ghosts(state, assets, base):
    """Les fiches « hors ligne » de photos déplacées ou jetées par Jabba : effacées d'Immich (fiches seulement,
    et seulement si le fichier n'est vraiment plus là)."""
    real = photos.root_real()
    offline = [asset for asset in assets if asset.get("isOffline")]
    if not real or not offline or (len(offline) * 2 > len(assets) and len(offline) > 20):
        return  # disque débranché ? on ne touche à rien
    kept = set(state["trashed"])
    ghosts = []
    for asset in offline:
        relative = _relative(asset, base)
        if asset["id"] not in kept and relative and not os.path.lexists(os.path.join(real, relative)):
            ghosts.append(asset["id"])
    for start in range(0, len(ghosts), 500):
        immich_api.call("DELETE", "/assets", json={"ids": ghosts[start : start + 500], "force": True})
