"""Photos, étape 3 : Trier. Vider « À ranger » photo par photo, comme les applis de tri par glissement et les
outils de tri des photographes : un geste = un classement, la photo suivante arrive aussitôt.

- La file : les déclics de « À ranger » (une Live Photo ou un RAW + JPEG comptent pour un, et partent
  toujours entiers), dans l'ordre où ils ont été pris ; les photos sans date viennent à la fin.
- Le dossier proposé : celui où sont déjà rangées les photos du même jour (le plus fréquent).
- Les rafales : des photos prises à 2 secondes d'écart au plus et qui se ressemblent (empreinte d'image du
  Ménage) sont montrées ensemble ; on garde la ou les meilleures, les autres vont à la corbeille.
- Un geste (`act`) range des déclics dans un dossier (créé au besoin) et/ou en met à la corbeille (30 jours,
  jamais effacé). Chaque geste est retenu : « Annuler » remet tout comme avant, dans l'ordre inverse.
- Les dossiers récents passent devant dans la rangée de boutons.
- Les photos proposées par des proches (dossiers de dépôt, services/photos_deposits.py) : la file peut ne
  montrer qu'un dépôt ; une photo non retenue leur revient (« Non retenues ») au lieu d'aller à la corbeille.

Sommaire :
  BURST_SECONDS, BURST_NEAR, KEEP_UNDO, KEEP_RECENT, MAX_QUEUE
  queue(origin)                     : la file, les dossiers (récents d'abord) et ce qu'il reste
  act(keep, folder, trash, who) : un geste : ranger `keep` dans `folder`, mettre `trash` à la corbeille
  refile(paths, folder, who)    : change de dossier des déclics déjà rangés (depuis Immich)
  undo(who)                     : annule le dernier geste
  clean_folder(name)            : le nom de dossier vérifié (« 2024/Vacances »), ou ValueError
  interne : _lock, _declics, _main, _day_folders, _bursts, _close, _item, _folders, _create, _free_names,
            _move_declic, _trash_declic, _remember, _run_step, _undo_moves, _undo_trash
"""

import collections
import os
import threading
import time

from services import activity_log, disk_browser, photos, photos_deposits, photos_media

BURST_SECONDS = 2
BURST_NEAR = 14  # bits d'écart d'empreinte d'image (sur 64) : même scène, cadrage qui bouge un peu
KEEP_UNDO = 30
KEEP_RECENT = 9
MAX_QUEUE = 5000
FORBIDDEN = set('\\:*?"<>|')
_lock = threading.Lock()


# ---------------------------------------------------------------- la file
def _declics(index):
    found = collections.defaultdict(dict)
    for relative, entry in index.items():
        found[photos_media.group_key(relative)][relative] = entry
    return found


def _main(members):
    """La photo qui représente le déclic : le JPEG/HEIC plutôt que le RAW, jamais la petite vidéo."""
    order = {"photo": 0, "raw": 1, "video": 2}
    return min(members, key=lambda path: (order.get(photos_media.kind(path), 3), path))


def _day_folders(index):
    """Jour de prise de vue -> le dossier où sont rangées le plus de photos de ce jour."""
    counts = collections.defaultdict(collections.Counter)
    for relative, entry in index.items():
        folder = os.path.dirname(relative)
        if entry.get("taken") and folder and not relative.startswith(photos.INBOX + os.sep):
            counts[entry["taken"][:10]][folder.replace(os.sep, "/")] += 1
    return {day: counter.most_common(1)[0][0] for day, counter in counts.items()}


def _close(first, second):
    if not first.get("taken") or not second.get("taken"):
        return False
    gap = abs(
        time.mktime(time.strptime(first["taken"], "%Y-%m-%dT%H:%M:%S"))
        - time.mktime(time.strptime(second["taken"], "%Y-%m-%dT%H:%M:%S"))
    )
    if gap > BURST_SECONDS:
        return False
    if first.get("dhash") and second.get("dhash"):
        return bin(int(first["dhash"], 16) ^ int(second["dhash"], 16)).count("1") <= BURST_NEAR
    return True


def _bursts(items):
    """Pose `burst` (l'identifiant de la première photo de la série) sur les photos qui se suivent de près."""
    for previous, current in zip(items, items[1:]):
        if previous["kind"] != "video" and current["kind"] != "video" and _close(previous["_entry"], current["_entry"]):
            previous["burst"] = previous["burst"] or previous["id"]
            current["burst"] = previous["burst"]


def _item(members, day_folders):
    main = _main(members)
    entry = members[main]
    kinds = {photos_media.kind(path) for path in members}
    inside = os.path.dirname(os.path.relpath(main, photos.INBOX))
    return {
        "id": main.replace(os.sep, "/"),
        "name": os.path.basename(main),
        "where": inside.replace(os.sep, "/"),
        "deposit": photos_deposits.deposit_of(main),
        "taken": entry.get("taken"),
        "kind": photos_media.kind(main),
        "live": "video" in kinds and len(kinds) > 1,
        "files": len(members),
        "size": sum(item["size"] for item in members.values()),
        "width": entry.get("w") or None,
        "height": entry.get("h") or None,
        "suggest": day_folders.get((entry.get("taken") or "")[:10]),
        "burst": None,
        "_entry": entry,
    }


def _folders(real, recent):
    """Les dossiers du dossier Photos (sans « À ranger » ni les cachés) : les récents d'abord."""
    found = []
    for folder, children, _ in os.walk(real):
        children[:] = sorted(name for name in children if not name.startswith(".") and name != photos.INBOX)
        if folder != real:
            found.append(os.path.relpath(folder, real).replace(os.sep, "/"))
        if len(found) > 500:
            break
    known = set(found)
    first = [name for name in recent if name in known]
    return first + [name for name in found if name not in first]


def queue(origin=None):
    """`origin` : ne montrer qu'un dossier de dépôt (« Famille - ajouter des photos »)."""
    index = photos._index()
    real = photos.root_real()
    day_folders = _day_folders(index)
    waiting = {
        key: members
        for key, members in _declics(index).items()
        if key.startswith(photos.INBOX + os.sep) and photos_deposits.is_waiting(key)
    }
    deposits = sorted({name for name in map(photos_deposits.deposit_of, waiting) if name})
    inbox = {
        key: members for key, members in waiting.items() if not origin or photos_deposits.deposit_of(key) == origin
    }
    items = [_item(members, day_folders) for members in inbox.values()]
    items.sort(key=lambda item: (item["taken"] is None, item["taken"] or "", item["id"]))
    items = items[:MAX_QUEUE]
    _bursts(items)
    for item in items:
        item.pop("_entry")
    state = photos._read()
    return {
        "items": items,
        "total": len(inbox),
        "deposits": deposits,
        "origin": origin if origin in deposits else None,
        "folders": _folders(real, state.get("sort_recent", [])) if real else [],
        "recent": state.get("sort_recent", []),
        "can_undo": bool(state.get("sort_undo")),
        "running": photos.preparing(),
    }


# ---------------------------------------------------------------- un geste
def clean_folder(name):
    parts = [part.strip() for part in str(name or "").replace("\\", "/").split("/") if part.strip()]
    if not parts or len(parts) > 6:
        raise ValueError("Donne un nom de dossier.")
    for part in parts:
        if part in (".", "..") or part.startswith(".") or len(part) > 100 or FORBIDDEN & set(part):
            raise ValueError(f"Nom de dossier refusé : « {part} ».")
        if any(ord(character) < 32 for character in part):
            raise ValueError("Nom de dossier refusé.")
    if parts[0] == photos.INBOX:
        raise ValueError("Choisis un dossier hors de « À ranger ».")
    return "/".join(parts)


def _create(base, folder):
    """Crée le dossier (et ses parents) s'il n'existe pas encore."""
    real = photos.root_real()
    path = ""
    for part in folder.split("/"):
        path = path + "/" + part if path else part
        if not os.path.isdir(os.path.join(real, path)):
            disk_browser.create_folder(base + "/" + path, *photos._disks())


def _free_names(real, folder, members):
    """Les noms d'arrivée du déclic, tous libres, en gardant le même nom de base (« IMG_1 (2).HEIC/.MOV »)."""
    names = [os.path.basename(path) for path in members]
    attempt = 1
    while True:
        chosen = []
        for name in names:
            stem, extension = os.path.splitext(name)
            chosen.append(name if attempt == 1 else f"{stem} ({attempt}){extension}")
        if not any(os.path.exists(os.path.join(real, folder, name)) for name in chosen):
            return dict(zip(members, (folder + "/" + name for name in chosen)))
        attempt += 1


def _move_declic(base, real, index, members, folder):
    moves = []
    for source, target in _free_names(real, folder, sorted(members)).items():
        disk_browser.move(base + "/" + source.replace(os.sep, "/"), base + "/" + target, *photos._disks())
        index[target.replace("/", os.sep)] = index.pop(source)
        moves.append([source.replace(os.sep, "/"), target])
    return moves


def _trash_declic(base, index, members):
    gone = []
    for relative in sorted(members):
        identifier = disk_browser.delete(base + "/" + relative.replace(os.sep, "/"), *photos._disks())
        gone.append({"path": relative.replace(os.sep, "/"), "trash": identifier, "entry": index.pop(relative)})
    return gone


def _remember(step, folder):
    with photos._lock:
        state = photos._read()
        state["sort_undo"] = ([step] + state.get("sort_undo", []))[:KEEP_UNDO]
        if folder:
            recent = [name for name in state.get("sort_recent", []) if name != folder]
            state["sort_recent"] = [folder] + recent[: KEEP_RECENT - 1]
        photos._write(state)


def _run_step(keep, folder, trash, inbox):
    """Range `keep` dans `folder`, met `trash` à la corbeille ; seuls les déclics de « À ranger » (inbox) ou, sinon,
    ceux déjà rangés sont touchés. Renvoie l'étape (pour « Annuler »)."""
    base, real = photos.root_path(), photos.root_real()
    if real is None:
        raise ValueError("Le dossier Photos n'est pas joignable.")
    with _lock:
        index = photos._index()
        declics = {
            key: members for key, members in _declics(index).items() if key.startswith(photos.INBOX + os.sep) == inbox
        }
        step = {"t": int(time.time()), "moves": [], "trash": []}
        try:
            if keep:
                _create(base, folder)
            for identifier in keep:
                members = declics.pop(photos_media.group_key(identifier.replace("/", os.sep)), None)
                if members and os.path.dirname(min(members)) != folder.replace("/", os.sep):
                    step["moves"] += _move_declic(base, real, index, members, folder)
            for identifier in trash:
                members = declics.pop(photos_media.group_key(identifier.replace("/", os.sep)), None)
                deposit = photos_deposits.deposit_of(identifier)
                if members and deposit:  # proposée par un proche : elle lui revient, rien n'est jeté
                    back = photos_deposits.rejected_folder(deposit)
                    _create(base, back)
                    step["returned"] = step.get("returned", 0) + len(members)
                    step["moves"] += _move_declic(base, real, index, members, back)
                elif members:
                    step["trash"] += _trash_declic(base, index, members)
        finally:
            photos._save_index(index)
            if step["moves"] or step["trash"]:
                _remember(step, folder)
    return step


def act(keep, folder, trash, who=None):
    """`keep` : déclics (leur identifiant de la file) à ranger dans `folder` ; `trash` : à la corbeille.
    Seuls les déclics encore dans « À ranger » sont touchés ; un identifiant inconnu est ignoré."""
    keep, trash = [str(item) for item in keep or []], [str(item) for item in trash or []]
    folder = clean_folder(folder) if keep else None
    step = _run_step(keep, folder, trash, True)
    if step["trash"]:
        activity_log.record("file", f"Photos, Trier : {len(step['trash'])} fichier(s) à la corbeille (30 jours)", who)
    returned = step.get("returned", 0)
    return {"moved": len(step["moves"]) - returned, "trashed": len(step["trash"]), "returned": returned}


def refile(paths, folder, who=None):
    """Déplace des déclics déjà rangés vers un autre dossier (depuis Immich : retirée d'un album, ajoutée à un
    autre). « Annuler » de Trier marche aussi. Renvoie le nombre de fichiers déplacés."""
    step = _run_step([str(path) for path in paths], clean_folder(folder), [], False)
    if step["moves"]:
        activity_log.record("file", f"Photos : {len(step['moves'])} fichier(s) changé(s) d'album dans Immich", who)
    return len(step["moves"])


# ---------------------------------------------------------------- annuler
def _undo_moves(base, index, moves):
    for source, target in reversed(moves):
        try:
            disk_browser.move(base + "/" + target, base + "/" + source, *photos._disks())
        except disk_browser.Refusal:
            continue  # déplacé ou supprimé à la main depuis : on n'y touche pas
        entry = index.pop(target.replace("/", os.sep), None)
        if entry:
            index[source.replace("/", os.sep)] = entry


def _undo_trash(index, gone):
    for item in gone:
        try:
            back = disk_browser.restore(item["trash"], *photos._disks())
        except disk_browser.Refusal:
            continue  # déjà restauré ou vidé de la corbeille
        index[os.path.relpath(back.strip("/"), photos.root_path()).replace("/", os.sep)] = item["entry"]


def undo(who=None):
    with photos._lock:
        state = photos._read()
        steps = state.get("sort_undo", [])
        if not steps:
            return {"undone": False}
        step = steps[0]
        state["sort_undo"] = steps[1:]
        photos._write(state)
    with _lock:
        index = photos._index()
        try:
            _undo_moves(photos.root_path(), index, step["moves"])
            _undo_trash(index, step["trash"])
        finally:
            photos._save_index(index)
    first = (step["moves"] or step["trash"] or [None])[0]
    back = first[0] if isinstance(first, list) else (first or {}).get("path")
    members = [path for path in index if back and photos_media.group_key(path) == photos_media.group_key(back)]
    return {"undone": True, "first": _main(members).replace(os.sep, "/") if members else None}
