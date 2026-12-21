"""Veille des pages (outil de l'appli, à activer dans l'Établi) : être prévenu quand une page web change,
ou quand un site ne répond plus. Remplace changedetection.io, sans conteneur.

Inspirée des outils de veille web, dont changedetection.io (une adresse, un morceau de la page si on veut, ce qui a été
ajouté en vert et retiré en rouge, des mots qui déclenchent l'alerte, des lignes à ignorer : date du jour,
compteur de visites) et d'Uptime Kuma (le site répond-il, en combien de temps, sa disponibilité sur
24 heures, une alerte quand il tombe et quand il revient).

Une page : nom, adresse, mode (changes : ce qui change ; online : en ligne ou pas), morceau (sélecteur
CSS simple, services/page_text.py), lignes à ignorer, mots qui déclenchent l'alerte, tous les combien
(minutes), en pause ou non. Sécurité : services/web_fetch.py (pages publiques seulement).

Fichiers : veille-pages.json → active, pages ; veille-pages-textes/<id>.txt → le dernier texte lu.

Sommaire :
  EVERY, MAX_PAGES, MAX_CHANGES, MAX_POINTS, DOWN_AFTER
  is_enabled() / set_enabled(on)
  overview()                           : les pages, avec leur état et leurs derniers changements
  add(fields, who) / update(id, fields) / delete(id)
  check(id)                            : « Vérifier maintenant » (renvoie la page à jour)
  watch(now)                           : les pages dont c'est l'heure (quelques-unes à la fois)
  diff(before, after)                  : (ajoutées, retirées), dans l'ordre de la page
  version(id, at)                      : la page telle qu'elle était à un changement (ses lignes)
  export() / import_pages(data, who)   : la liste des pages, en JSON (ou une adresse par ligne, depuis
                                         changedetection ou ailleurs)
  interne : _read, _write, _words, _fields, _filtered, _save_text, _forget_texts, _check_changes,
            _check_online, _alerts, _run_check, _view, _text_path
"""

import difflib
import os
import threading
import time

import config
from services import json_files, notifications, page_text, tool_switch, web_fetch, workshop

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "veille-pages.json")
TEXT_DIR = os.path.join(DATA_DIR, "veille-pages-textes")
MODES = ("changes", "online")
EVERY = (5, 15, 60, 360, 1440)  # minutes : 5 min, 15 min, 1 h, 6 h, 1 jour
MAX_PAGES = 100
MAX_CHANGES = 30
MAX_LINES_SHOWN = 40
MAX_POINTS = 300  # « en ligne » : les dernières mesures (un peu plus de 24 h toutes les 5 minutes)
DOWN_AFTER = 2  # deux échecs de suite avant de dire « ne répond plus » (pas d'alerte pour un hoquet)
PER_ROUND = 5
_lock = threading.Lock()


def _read():
    state = json_files.load(STATE_FILE, {}) or {}
    state.setdefault("pages", [])
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


# Activé ou non dans l'Établi (services/tool_switch.py).
is_enabled, set_enabled = tool_switch.switch(lambda: _read(), lambda state: _write(state), _lock)


def _text_path(page_id, at=None):
    """Le dernier texte lu (`at` vide) ou la page telle qu'elle était à un changement (`at` : son heure)."""
    return os.path.join(TEXT_DIR, f"{page_id}.txt" if at is None else f"{page_id}.{round(at * 1000)}.txt")


def _forget_texts(page_id, keep=()):
    """Retire les textes gardés d'une page, sauf ceux des heures de `keep`."""
    if not os.path.isdir(TEXT_DIR):
        return
    kept = {os.path.basename(_text_path(page_id, at)) for at in keep}
    for name in os.listdir(TEXT_DIR):
        if name.startswith(page_id + ".") and name not in kept and name != f"{page_id}.txt":
            os.remove(os.path.join(TEXT_DIR, name))
    if not keep and os.path.exists(_text_path(page_id)):
        os.remove(_text_path(page_id))


def version(page_id, at):
    """La page telle qu'elle était juste après un changement (ou à la première lecture) : ses lignes."""
    page = workshop._find(_read()["pages"], page_id, "page")
    known = [change["at"] for change in page["changes"]] + ([page["first_at"]] if page.get("first_at") else [])
    if not any(round(at * 1000) == round(moment * 1000) for moment in known):
        raise KeyError("version")
    try:
        with open(_text_path(page_id, at), encoding="utf-8") as file:
            return file.read().splitlines()
    except OSError:
        raise KeyError("version") from None


def _words(text):
    """« promo, soldes » ou une par ligne → ["promo", "soldes"]."""
    return [word.strip() for word in str(text or "").replace("\n", ",").split(",") if word.strip()][:30]


def _fields(fields, current=None):
    merged = {**(current or {}), **fields}
    url = str(merged.get("url") or "").strip()
    if not url.startswith(("http://", "https://")) or len(url) > 2000:
        raise ValueError("Une adresse qui commence par https:// (ou http://).")
    mode = merged.get("mode") or "changes"
    if mode not in MODES:
        raise ValueError("Mode inconnu.")
    every = int(merged.get("every") or (5 if mode == "online" else 60))
    if every not in EVERY:
        raise ValueError("Tous les combien : 5 min, 15 min, 1 h, 6 h ou 1 jour.")
    name = workshop._text(merged.get("name"), "name") or url.split("//", 1)[1].split("/", 1)[0]
    return {
        "name": name,
        "url": url,
        "mode": mode,
        "every": every,
        "selector": page_text.check_selector(merged.get("selector")),
        "ignore": ", ".join(_words(merged.get("ignore"))),
        "keywords": ", ".join(_words(merged.get("keywords"))),
        "paused": bool(merged.get("paused")),
    }


def add(fields, who=None):
    with _lock:
        state = _read()
        if len(state["pages"]) >= MAX_PAGES:
            raise ValueError(f"{MAX_PAGES} pages au plus.")
        page = {"id": workshop._new_id(), **_fields(fields), "created": time.time(), "by": who}
        page.update(checked=0, error="", changes=[], history=[], up=None, since=None, fails=0)
        state["pages"].append(page)
        _write(state)
    return page


def update(page_id, fields):
    with _lock:
        state = _read()
        page = workshop._find(state["pages"], page_id, "page")
        before = (page["url"], page["selector"], page["mode"])
        page.update(_fields(fields, page))
        if (page["url"], page["selector"], page["mode"]) != before:  # autre page ou autre morceau : on repart
            page.update(checked=0, error="", changes=[], history=[], up=None, since=None, fails=0, first_at=None)
            _forget_texts(page_id)
        _write(state)
    return page


def delete(page_id):
    with _lock:
        state = _read()
        page = workshop._find(state["pages"], page_id, "page")
        state["pages"].remove(page)
        _write(state)
    _forget_texts(page_id)


def diff(before, after):
    """Les lignes ajoutées et retirées, dans l'ordre de la page (comme le « diff » de changedetection)."""
    added, removed = [], []
    for operation, a1, a2, b1, b2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if operation in ("replace", "delete"):
            removed += before[a1:a2]
        if operation in ("replace", "insert"):
            added += after[b1:b2]
    return added, removed


def _filtered(page, lines):
    """Sans les lignes à ignorer (date du jour, compteur, publicité…)."""
    ignore = [word.lower() for word in _words(page["ignore"])]
    return [line for line in lines if not any(word in line.lower() for word in ignore)]


def _save_text(path, lines):
    os.makedirs(TEXT_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(lines))


def _check_changes(page):
    """Relit la page : (événement ou None, nouvelles valeurs de la page). Chaque version qui compte (la
    première lecture, puis chaque changement) est gardée, pour la revoir telle qu'elle était."""
    lines = _filtered(page, page_text.lines(web_fetch.fetch(page["url"]), page["selector"]))
    path = _text_path(page["id"])
    first = not os.path.exists(path)
    before = []
    if not first:
        with open(path, encoding="utf-8") as file:
            before = file.read().splitlines()
    _save_text(path, lines)
    moments = [page.get("first_at") or 0] + [change["at"] for change in page["changes"][:1]]
    now = max(time.time(), max(moments) + 0.001)  # deux versions n'ont jamais la même heure
    if first:
        _save_text(_text_path(page["id"], now), lines)
        return None, {"first_at": now}
    added, removed = diff(before, lines)
    if not (added or removed):
        return None, {}
    _save_text(_text_path(page["id"], now), lines)
    change = {"at": now, "added": added[:MAX_LINES_SHOWN], "removed": removed[:MAX_LINES_SHOWN]}
    keywords = [word.lower() for word in _words(page["keywords"])]
    change["alert"] = not keywords or any(word in line.lower() for line in added for word in keywords)
    changes = ([change] + page["changes"])[:MAX_CHANGES]
    _forget_texts(page["id"], [c["at"] for c in changes] + ([page["first_at"]] if page.get("first_at") else []))
    return change, {"changes": changes}


def _check_online(page, now):
    """Mesure : (événement « down » / « up » ou None, nouvelles valeurs de la page)."""
    probe = web_fetch.probe(page["url"])
    history = (page["history"] + [[now, probe["ms"] if probe["ok"] else None]])[-MAX_POINTS:]
    values = {"history": history, "status": probe["status"], "ms": probe["ms"]}
    if probe["ok"]:
        values["fails"] = 0
        if page["up"] is not True:
            values.update(up=True, since=now)
            return ({"kind": "up", "down_since": page["since"]} if page["up"] is False else None), values
        return None, values
    values["fails"] = page["fails"] + 1
    values["error"] = probe["error"]
    if values["fails"] >= DOWN_AFTER and page["up"] is not False:
        values.update(up=False, since=now)
        return {"kind": "down", "error": probe["error"]}, values
    return None, values


def _alerts(page, event, now):
    link = f"/#/veille?page={page['id']}"
    if page["mode"] == "changes":
        if not event.get("alert"):
            return
        first = (event["added"] or ["(des lignes retirées)"])[0]
        notifications.send("pages", f"{page['name']} a changé", first[:160], link, family="tool")
    elif event["kind"] == "down":
        notifications.send("pages", f"{page['name']} ne répond plus", event["error"], link, family="tool")
    elif event.get("down_since"):
        minutes = max(1, round((now - event["down_since"]) / 60))
        notifications.send(
            "pages", f"{page['name']} répond de nouveau", f"Coupure d'environ {minutes} min.", link, family="tool"
        )


def _run_check(page_id, now=None):
    """Une vérification, réseau hors du verrou ; l'alerte part si besoin. Renvoie la page à jour."""
    now = now or time.time()
    page = workshop._find(_read()["pages"], page_id, "page")
    try:
        if page["mode"] == "changes":
            event, values = _check_changes(page)
        else:
            event, values = _check_online(page, now)
        values.setdefault("error", "")
    except (ValueError, OSError) as error:
        event, values = None, {"error": str(error)[:200]}
    with _lock:
        state = _read()
        page = next((p for p in state["pages"] if p["id"] == page_id), None)
        if page is None:  # supprimée entre-temps
            raise KeyError("page")
        page.update(values, checked=now)
        _write(state)
    if event:
        _alerts(page, event, now)
    return page


def check(page_id):
    return _view(_run_check(page_id))


def _view(page):
    history = [point for point in page.get("history", []) if point[0] >= time.time() - 86400]
    answered = [point[1] for point in history if point[1] is not None]
    uptime = round(100 * len(answered) / len(history), 1) if history else None
    return {
        **page,
        "uptime": uptime,
        "average_ms": round(sum(answered) / len(answered)) if answered else None,
        "last_change": page["changes"][0]["at"] if page.get("changes") else None,
    }


EXPORTED = ("name", "url", "mode", "every", "selector", "ignore", "keywords", "paused")


def export():
    return {"format": 1, "pages": [{key: page[key] for key in EXPORTED} for page in _read()["pages"]]}


def import_pages(data, who=None):
    """Un export de Jabba ({"pages": […]}) ou du texte : une adresse par ligne (la liste de changedetection.io,
    un fichier de favoris recopié…). Une page déjà surveillée de la même façon est passée."""
    if isinstance(data, str):
        entries = [
            {"url": line.strip()} for line in data.splitlines() if line.strip().startswith(("http://", "https://"))
        ]
    elif isinstance(data, dict) and isinstance(data.get("pages"), list):
        entries = [entry for entry in data["pages"] if isinstance(entry, dict)]
    else:
        raise ValueError("Un export de la Veille (.json) ou une adresse par ligne (.txt).")
    existing = {(p["url"], p["mode"], p["selector"]) for p in _read()["pages"]}
    added, skipped, refused = 0, 0, []
    for entry in entries[:MAX_PAGES]:
        try:
            fields = _fields(entry)
            key = (fields["url"], fields["mode"], fields["selector"])
            if key in existing:
                skipped += 1
                continue
            add(entry, who)
            existing.add(key)
            added += 1
        except ValueError as error:
            refused.append(f"{str(entry.get('url'))[:80]} : {error}")
    return {"added": added, "skipped": skipped, "refused": refused[:20]}


def overview():
    return {"pages": [_view(page) for page in _read()["pages"]], "every": list(EVERY)}


def watch(now=None):
    """Les pages dont c'est l'heure, les plus en retard d'abord ; quelques-unes par tour."""
    if config.DEMO or not is_enabled():
        return []
    now = now or time.time()
    due = [p for p in _read()["pages"] if not p["paused"] and now - p["checked"] >= p["every"] * 60]
    due.sort(key=lambda p: p["checked"])
    done = []
    for page in due[:PER_ROUND]:
        try:
            done.append(_run_check(page["id"], now)["id"])
        except KeyError:
            continue
    return done
