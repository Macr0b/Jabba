"""Vidéothèque : les films et les séries des dossiers choisis, avec affiches, résumés, réalisation et
acteurs pris sur Wikipédia et Wikidata,
et pour chaque compte, où il en est (reprendre, « continuer à regarder », vu / pas vu).

Outil de l'appli (rien à installer), à activer dans l'Établi. Les vidéos restent où elles sont ; la
lecture passe par le lecteur de Jabba (tous les formats, conversion à la volée).
Fichiers : donnees/videotheque.json (dossiers, vidéos trouvées, fiches), donnees/videotheque-progression.json
(où en est chaque compte), donnees/videotheque-affiches/ (affiches et images tirées des films).

Sommaire :
  is_enabled() / set_enabled(on)        : l'outil est-il activé dans l'Établi
  folders() / set_folders(list)         : dossiers de la vidéothèque (chemins de Fichiers, films ou séries)
  scan()                                : relit les dossiers (nouvelles vidéos, vidéos parties)
  enrich(limit)                         : cherche sur Wikipédia les fiches qui manquent (quelques-unes à la fois)
  overview(user)                        : continuer à regarder, ajoutés récemment, films, séries
  movie(user, id) / show(user, name)    : un film (et ses voisins : saga, réalisateur, genre) ; une série,
                                          saison par saison, et l'épisode suivant
  fill_info(key, item, found, chosen)   : range une fiche trouvée (aussi par « Corriger la fiche » : video_fix.py)
  poster(key)                           : (chemin, type) de l'affiche d'une fiche
  save_progress(user, id, position, duration) / set_watched(user, id, watched)
  set_in_list(user, list, key, on)      : un film (son id) ou une série (« show:Nom ») dans « favorites »
                                          (mes favoris) ou « later » (à regarder plus tard), par compte
  watch()                               : chaque heure, relit les dossiers où quelque chose a pu changer
                                          (disque écrit ou rebranché : disk_activity) et complète les fiches
  interne : _genre_counts, _doubtful, MATCH_VERSION, _moved, _real_or_none, _read, _write, _progress, _lists, _mark, _related, _real_folder, _present, _info_key, _frame, _entry, _with_progress, _done
"""

import hashlib
import os
import subprocess
import threading
import time

from services import (
    disk_activity,
    disk_browser,
    files_source,
    json_files,
    sandbox,
    tool_switch,
    video_names,
    wikipedia_info,
)

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "videotheque.json")
PROGRESS_FILE = os.path.join(DATA_DIR, "videotheque-progression.json")
POSTERS_DIR = os.path.join(DATA_DIR, "videotheque-affiches")
KINDS = ("movies", "shows")
WATCHED_RATIO = 0.92  # au-delà, le film est vu (le générique de fin ne compte pas)
RESCAN_EVERY = 3600
LOOKUP_AGAIN_AFTER = 30 * 86400  # une fiche introuvable est recherchée de nouveau un mois plus tard
MATCH_VERSION = 2  # recherche stricte du titre (fiches d'avant revérifiées une fois)
_lock = threading.RLock()


def _read():
    state = json_files.load(STATE_FILE, {})
    state.setdefault("folders", [])
    state.setdefault("items", {})
    state.setdefault("info", {})
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


def _progress():
    return json_files.load(PROGRESS_FILE, {})


# Activé ou non dans l'Établi (services/tool_switch.py).
is_enabled, set_enabled = tool_switch.switch(lambda: _read(), lambda state: _write(state), _lock)


# ---------------------------------------------------------------- dossiers
def _real_folder(path):
    """Le dossier sur le serveur d'un chemin de Fichiers : un disque branché ou un dossier du serveur."""
    parts = [part for part in str(path or "").split("/") if part]
    if not parts:
        raise ValueError("Choisis un dossier.")
    bases = {**disk_browser.roots(), **files_source.known_disks()}
    if parts[0] not in bases:
        raise ValueError("Choisis un dossier sur un disque, ou dans « Films et séries ».")
    base = os.path.realpath(bases[parts[0]])
    real = os.path.realpath(os.path.join(base, *parts[1:]))
    if real != base and not real.startswith(base + os.sep):
        raise ValueError("Chemin invalide.")
    return real


def folders():
    return _read()["folders"]


def set_folders(entries):
    if not isinstance(entries, list) or len(entries) > 20:
        raise ValueError("20 dossiers au plus.")
    result = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("kind") not in KINDS:
            raise ValueError("Dossier illisible.")
        path = "/" + "/".join(part for part in str(entry.get("path", "")).split("/") if part)
        _real_folder(path)
        result.append({"path": path, "kind": entry["kind"]})
    with _lock:
        state = _read()
        state["folders"] = result
        state["scanned"] = 0
        _write(state)
    return result


# ---------------------------------------------------------------- relire les dossiers
def _info_key(kind, title, year=None):
    return f"{kind}|{title.lower()}|{year or ''}"


def _entry(folder, real_root, directory, name):
    """Une vidéo trouvée : chemin de Fichiers, et ce que son nom dit (film, ou série / saison / épisode)."""
    relative = os.path.relpath(os.path.join(directory, name), real_root)
    path = folder["path"].rstrip("/") + "/" + relative.replace(os.sep, "/")
    item = {"path": path, "kind": folder["kind"], "size": 0}
    if folder["kind"] == "shows":
        found = video_names.episode(name, relative.split(os.sep)[:-1])
        if found and found["show"]:
            item.update(found)
            item["info"] = _info_key("show", found["show"])
            return item
        item["kind"] = "movies"  # dans un dossier de séries, mais sans S01E02 : traité comme un film
    item.update(video_names.movie(name))
    item["info"] = _info_key("movie", item["title"], item["year"])
    return item


def scan():
    with _lock:
        state = _read()
        known = state["items"]
        found = {}
        _moved(state)  # retient l'état des disques : la relecture de l'heure ne refera pas ce travail
        for folder in state["folders"]:
            try:
                real_root = _real_folder(folder["path"])
            except ValueError:
                continue
            if not os.path.isdir(real_root):
                continue
            for directory, subfolders, names in os.walk(real_root):
                subfolders[:] = [d for d in subfolders if not d.startswith((".", "@", "#"))]
                for name in names:
                    if name.startswith(".") or not video_names.is_video(name):
                        continue
                    item = _entry(folder, real_root, directory, name)
                    item_id = hashlib.sha1(item["path"].encode()).hexdigest()[:16]
                    try:
                        item["size"] = os.path.getsize(os.path.join(directory, name))
                    except OSError:
                        pass
                    item["added"] = known.get(item_id, {}).get("added") or time.time()
                    found[item_id] = item
        # Les vidéos d'un dossier absent (disque débranché) restent connues jusqu'à son retour.
        absent = [f["path"].rstrip("/") + "/" for f in state["folders"] if not _present(f)]
        for item_id, item in known.items():
            if item_id not in found and item["path"].startswith(tuple(absent)):
                found[item_id] = item
        state["items"] = found
        state["scanned"] = time.time()
        _write(state)
    return len(found)


def _present(folder):
    try:
        return os.path.isdir(_real_folder(folder["path"]))
    except ValueError:
        return False


# ---------------------------------------------------------------- fiches (Wikipédia)
def _frame(item_path, target):
    """Une image tirée de la vidéo (vers 5 minutes, sinon 30 s), quand Wikipédia n'a pas d'affiche."""
    try:
        source = {"entry": _real_folder(item_path)}  # un fichier sur un disque ou un dossier du serveur
    except ValueError:
        return False
    for moment in ("300", "30"):
        command = ["ffmpeg", "-v", "error", "-ss", moment]
        try:
            with sandbox.open_input(source) as (input_path, descriptors):
                done = sandbox.run(
                    command
                    + input_path
                    + ["-frames:v", "1", "-vf", "scale=480:-2", "-f", "image2", "-c:v", "mjpeg", "pipe:1"],
                    descriptors,
                    capture_output=True,
                    timeout=60,
                )
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return False
        if done.returncode == 0 and done.stdout:
            with open(target + ".tmp", "wb") as file:
                file.write(done.stdout)
            os.replace(target + ".tmp", target)
            return True
    return False


def _doubtful(info, item):
    """Fiche trouvée avant la recherche plus stricte (un film avait pris la page d'une personne du même nom) et dont
    le titre n'est pas celui de la vidéo : à revérifier, une fois. Une fiche choisie à la main ne l'est jamais."""
    if not info.get("found") or info.get("chosen") or info.get("checked") == MATCH_VERSION:
        return False
    title = item.get("show") or item["title"]
    return not wikipedia_info._same_title({"title": info.get("title", "")}, title)


def fill_info(key, item, found, chosen=False):
    """Range une fiche trouvée (ou rien) pour cette clé : textes, Wikidata, affiche ; renvoie la fiche."""
    kind = "show" if key.startswith("show|") else "movie"
    info = {"found": bool(found), "looked": time.time(), "poster": "", "checked": MATCH_VERSION, "chosen": chosen}
    poster_file = os.path.join(POSTERS_DIR, hashlib.sha1(key.encode()).hexdigest()[:16])
    os.makedirs(POSTERS_DIR, exist_ok=True)
    if found:
        info.update({k: found.get(k, "") for k in ("title", "summary", "url", "wikidata")})
        info.update(
            wikipedia_info.details(found.get("wikidata", ""), kind)
            or {"directors": [], "cast": [], "genres": [], "duration": None, "saga": ""}
        )
        info["year"] = (item.get("year") if not chosen else None) or found.get("year") or item.get("year")
        if found["image_url"]:
            info["poster"] = wikipedia_info.download_image(found["image_url"], poster_file) or ""
    if not info["poster"] and _frame(item["path"], poster_file):
        info["poster"] = "image/jpeg"
    with _lock:
        fresh = _read()
        fresh["info"][key] = info
        _write(fresh)
    return info


def enrich(limit=6):
    """Cherche les fiches qui manquent ; renvoie combien ont été cherchées."""
    state = _read()
    wanted = {}
    for item_id, item in state["items"].items():
        key = item["info"]
        info = state["info"].get(key)
        if info and info.get("found") and ("genres" not in info or _doubtful(info, item)):
            pass  # fiche d'avant les genres ou d'avant la recherche stricte : on la refait
        elif info and (info.get("found") or time.time() - info.get("looked", 0) < LOOKUP_AGAIN_AFTER):
            continue
        wanted.setdefault(key, (item_id, item))
    done = 0
    for key, (item_id, item) in list(wanted.items())[:limit]:
        kind = "show" if key.startswith("show|") else "movie"
        title = item.get("show") if kind == "show" else item["title"]
        found = wikipedia_info.find(title, item.get("year"), kind)
        before = state["info"].get(key) or {}
        if not found and before.get("found") and "genres" in before:
            with _lock:  # rien de mieux : on garde l'ancienne fiche, sans la revérifier
                fresh = _read()
                fresh["info"][key] = {**before, "checked": MATCH_VERSION}
                _write(fresh)
        else:
            fill_info(key, item, found)
        done += 1
    return done


def poster(key):
    info = _read()["info"].get(key) or {}
    path = os.path.join(POSTERS_DIR, hashlib.sha1(key.encode()).hexdigest()[:16])
    if not info.get("poster") or not os.path.exists(path):
        raise KeyError("affiche")
    return path, info["poster"]


def _moved(state):
    """Un des dossiers a-t-il pu changer ? Sans toucher aux disques : un disque en lecture seule (disque
    externe) ou que rien n'a écrit n'est pas relu, il peut dormir. « Synchroniser » relit quand même."""
    moved = [disk_activity.changed("videos:" + folder["path"], _real_or_none(folder)) for folder in state["folders"]]
    return any(moved)


def _real_or_none(folder):
    try:
        return _real_folder(folder["path"])
    except ValueError:
        return None  # dossier qui n'existe plus : on relit (la relecture le saute)


def watch():
    if not is_enabled():
        return
    state = _read()
    if time.time() - state.get("scanned", 0) > RESCAN_EVERY and _moved(state):
        scan()
    enrich()


# ---------------------------------------------------------------- où en est chaque compte
def _done(record):
    return bool(record) and (
        record.get("watched") or (record.get("duration") and record["position"] >= WATCHED_RATIO * record["duration"])
    )


def _with_progress(item_id, item, info, record):
    record = record or {}
    return {
        "id": item_id,
        **{k: item.get(k) for k in ("path", "kind", "title", "year", "show", "season", "episode", "added")},
        "episode_title": item.get("title") if item.get("show") else None,
        "name": item.get("show") or (info or {}).get("title") or item.get("title"),
        "summary": (info or {}).get("summary", ""),
        "directors": (info or {}).get("directors", []),
        "cast": (info or {}).get("cast", []),
        "genres": wikipedia_info.clean_genres((info or {}).get("genres", [])),
        "length": (info or {}).get("duration"),
        "saga": (info or {}).get("saga", ""),
        "wiki": (info or {}).get("url", ""),
        "poster": item["info"] if (info or {}).get("poster") else "",
        "poster_v": int((info or {}).get("looked") or 0),  # change avec la fiche : le navigateur reprend l'affiche
        "position": 0 if _done(record) else record.get("position", 0),
        "duration": record.get("duration", 0),
        "watched": _done(record),
        "updated": record.get("updated", 0),
    }


def save_progress(user, item_id, position, duration):
    state = _read()
    if item_id not in state["items"]:
        raise KeyError("vidéo")
    position, duration = max(0.0, float(position)), max(0.0, float(duration or 0))
    with _lock:
        progress = _progress()
        mine = progress.setdefault(user, {})
        mine[item_id] = {"position": position, "duration": duration, "updated": time.time(), "watched": False}
        json_files.save(PROGRESS_FILE, progress)


def set_watched(user, item_id, watched):
    if item_id not in _read()["items"]:
        raise KeyError("vidéo")
    with _lock:
        progress = _progress()
        mine = progress.setdefault(user, {})
        record = mine.get(item_id, {"position": 0, "duration": 0})
        record.update({"watched": bool(watched), "updated": time.time()})
        if not watched:
            record["position"] = 0
        mine[item_id] = record
        json_files.save(PROGRESS_FILE, progress)


LISTS = ("favorites", "later")  # mes favoris ; à regarder plus tard


def _lists(user):
    """Les listes d'un compte : {"favorites": {clés}, "later": {clés}} (gardées dans le fichier de progression)."""
    stored = _progress().get("_lists", {})
    return {name: set(stored.get(name, {}).get(user, [])) for name in LISTS}


def set_in_list(user, list_name, key, on):
    """Un film (son id) ou une série (« show:Nom ») dans une liste du compte, ou retiré."""
    if list_name not in LISTS:
        raise ValueError("Liste inconnue.")
    state = _read()
    if key.startswith("show:"):
        if not any(item.get("show") == key[5:] for item in state["items"].values()):
            raise KeyError("série")
    elif key not in state["items"]:
        raise KeyError("vidéo")
    with _lock:
        progress = _progress()
        users = progress.setdefault("_lists", {}).setdefault(list_name, {})
        mine = set(users.get(user, []))
        if on:
            mine.add(key)
        else:
            mine.discard(key)
        users[user] = sorted(mine)
        json_files.save(PROGRESS_FILE, progress)


def _mark(video, key, lists):
    video["favorite"] = key in lists["favorites"]
    video["later"] = key in lists["later"]
    return video


# ---------------------------------------------------------------- lecture
def _genre_counts(entries):
    """{genre: nombre de films et séries} : pour la feuille « Genres » et les rangées de l'accueil."""
    genres = {}
    for entry in entries:
        for genre in entry["genres"]:
            genres[genre] = genres.get(genre, 0) + 1
    return genres


def overview(user):
    state = _read()
    mine = _progress().get(user, {})
    videos = [
        _with_progress(i, item, state["info"].get(item["info"]), mine.get(i)) for i, item in state["items"].items()
    ]
    movies = sorted((v for v in videos if not v["show"]), key=lambda v: v["name"].lower())
    shows = {}
    for video in (v for v in videos if v["show"]):
        show = shows.setdefault(
            video["show"],
            {
                "name": video["show"],
                "poster": video["poster"],
                "poster_v": video["poster_v"],
                "summary": video["summary"],
                "directors": video["directors"],
                "cast": video["cast"],
                "genres": video["genres"],
                "year": video["year"],
                "episodes": 0,
                "unwatched": 0,
                "added": 0,
            },
        )
        show["episodes"] += 1
        show["unwatched"] += 0 if video["watched"] else 1
        show["added"] = max(show["added"], video["added"] or 0)
    lists = _lists(user)
    for video in movies:
        _mark(video, video["id"], lists)
    for show in shows.values():
        _mark(show, f"show:{show['name']}", lists)
    genres = _genre_counts([*movies, *shows.values()])
    started = [v for v in videos if v["position"] > 30 and not v["watched"]]
    return {
        "folders": state["folders"],
        "scanned": state.get("scanned", 0),
        "continue": sorted(started, key=lambda v: -v["updated"])[:12],
        "favorites": [m for m in movies if m["favorite"]] + [s for s in shows.values() if s["favorite"]],
        "later": [m for m in movies if m["later"]] + [s for s in shows.values() if s["later"]],
        "genres": [name for name, _ in sorted(genres.items(), key=lambda pair: (-pair[1], pair[0]))],
        "genre_counts": genres,
        "recent": sorted(movies, key=lambda v: -(v["added"] or 0))[:12],
        "recent_shows": sorted(shows.values(), key=lambda s: -s["added"])[:12],
        "movies": movies,
        "shows": sorted(shows.values(), key=lambda s: s["name"].lower()),
    }


def movie(user, item_id):
    state = _read()
    if item_id not in state["items"]:
        raise KeyError("vidéo")
    item = state["items"][item_id]
    result = _with_progress(item_id, item, state["info"].get(item["info"]), _progress().get(user, {}).get(item_id))
    _mark(result, item_id, _lists(user))
    result["related"] = _related(user, state, result)
    return result


def _related(user, state, film):
    """Dans la même saga ; du même réalisateur ; dans le même genre (quelques-uns chacun, sans doublon)."""
    mine = _progress().get(user, {})
    others = [
        _with_progress(i, item, state["info"].get(item["info"]), mine.get(i))
        for i, item in state["items"].items()
        if i != film["id"] and not item.get("show")
    ]
    seen = set()

    def pick(test, limit=12):
        found = [o for o in others if o["id"] not in seen and test(o)][:limit]
        seen.update(o["id"] for o in found)
        return sorted(found, key=lambda o: o["year"] or 0)

    return {
        "saga": pick(lambda o: film["saga"] and o["saga"] == film["saga"]),
        "director": pick(lambda o: set(o["directors"]) & set(film["directors"])),
        "genre": pick(lambda o: set(o["genres"]) & set(film["genres"])),
    }


def show(user, name):
    state = _read()
    mine = _progress().get(user, {})
    episodes = [
        _with_progress(i, item, state["info"].get(item["info"]), mine.get(i))
        for i, item in state["items"].items()
        if item.get("show") == name
    ]
    if not episodes:
        raise KeyError("série")
    episodes.sort(key=lambda e: (e["season"], e["episode"]))
    seasons = {}
    for episode in episodes:
        seasons.setdefault(episode["season"], []).append(episode)
    following = next((e for e in episodes if not e["watched"]), None)
    first = episodes[0]
    return {
        "name": name,
        "poster": first["poster"],
        "poster_v": first["poster_v"],
        "summary": first["summary"],
        "directors": first["directors"],
        "cast": first["cast"],
        "wiki": first["wiki"],
        "seasons": [{"number": number, "episodes": items} for number, items in sorted(seasons.items())],
        "next": following,
        **_mark({}, f"show:{name}", _lists(user)),
        "genres": first["genres"],
    }
