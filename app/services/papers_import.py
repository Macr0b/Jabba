"""Papiers : reprendre tout Paperless-ngx sans rien retaper, par son API (sur le serveur, 127.0.0.1:8000).

Avec le compte que Jabba lui a créé (ou celui que tu as noté) : ses expéditeurs, types et étiquettes
(avec leurs mots à reconnaître), puis chaque document — l'original, son titre, sa date, son texte déjà
lu, ses étiquettes. Rien n'est relu : c'est rapide. Un document déjà là (même fichier) est passé.
Paperless n'est pas touché : tu le désinstalles quand tu veux, après avoir vérifié.

Sommaire :
  start(who)           : lance l'import en arrière-plan (ValueError si Paperless ou ses identifiants manquent)
  progress()           : {"running", "done", "total", "skipped", "error"}
  interne : BASE, MODES, _client, _pages, _entities, _document, _run
"""

import os
import tempfile
import threading

import httpx

from services import activity_log, notifications, papers, tool_credentials

BASE = "http://127.0.0.1:8000"
# matching_algorithm de Paperless : 0 aucun, 1 un des mots, 2 tous, 3 phrase exacte, 4 regex, 5 approché, 6 auto
MODES = {0: "none", 1: "any", 2: "all", 3: "exact", 6: "auto"}
_state = {"running": False, "done": 0, "total": 0, "skipped": 0, "error": ""}
_lock = threading.Lock()


def progress():
    return dict(_state)


def _client():
    login = tool_credentials.read("paperless")
    if not login:
        raise ValueError("Jabba n'a pas les identifiants de Paperless : note-les dans son menu ••• › Identifiants.")
    return httpx.Client(base_url=BASE, auth=(login["username"], login["password"]), timeout=60)


def _pages(client, path):
    url = f"{path}?page_size=100"
    while url:
        response = client.get(url)
        response.raise_for_status()
        body = response.json()
        yield from body["results"]
        url = body.get("next")


def _entities(client):
    """Expéditeurs, types, étiquettes de Paperless → les nôtres (créés s'ils manquent) : {kind: {id Paperless: notre id}}."""
    mapping = {}
    current = papers.overview()
    for kind, path in (
        ("correspondents", "/api/correspondents/"),
        ("types", "/api/document_types/"),
        ("tags", "/api/tags/"),
    ):
        ours = {entry["name"].lower(): entry["id"] for entry in current[kind]}
        mapping[kind] = {}
        for entry in _pages(client, path):
            if entry["name"].lower() not in ours:
                fields = {"name": entry["name"][:80], "match": (entry.get("match") or "")[:200]}
                fields["mode"] = MODES.get(entry.get("matching_algorithm"), "any")
                if kind == "tags":
                    fields["color"] = "grey"
                ours[entry["name"].lower()] = papers.add_entity(kind, fields)["id"]
            mapping[kind][entry["id"]] = ours[entry["name"].lower()]
    return mapping


def _document(client, entry, mapping, who):
    known = {
        "title": (entry.get("title") or "")[:200],
        "date": (entry.get("created_date") or entry.get("created") or "")[:10],
        "correspondent": mapping["correspondents"].get(entry.get("correspondent")),
        "type": mapping["types"].get(entry.get("document_type")),
        "tags": [mapping["tags"][tag] for tag in entry.get("tags", []) if tag in mapping["tags"]],
        "note": "",
        "text": entry.get("content") or "",
        "pages": entry.get("page_count") or 0,
    }
    name = entry.get("original_file_name") or f"paperless-{entry['id']}.pdf"
    handle, temporary = tempfile.mkstemp(dir=papers.DATA_DIR, prefix=".paperless-")
    try:
        with (
            os.fdopen(handle, "wb") as output,
            client.stream("GET", f"/api/documents/{entry['id']}/download/?original=true") as response,
        ):
            response.raise_for_status()
            for chunk in response.iter_bytes():
                output.write(chunk)
        papers.add_file(temporary, name, who, known)
        return True
    except ValueError:
        return False  # déjà là, ou format que Papiers ne lit pas
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def _run(client, who):
    try:
        with client:
            mapping = _entities(client)
            documents = list(_pages(client, "/api/documents/"))
            _state["total"] = len(documents)
            for entry in documents:
                if not _document(client, entry, mapping, who):
                    _state["skipped"] += 1
                _state["done"] += 1
        activity_log.record(
            "file", f"Papiers : {_state['done'] - _state['skipped']} documents repris de Paperless", who
        )
        notifications.send(
            "updates",
            "Import de Paperless terminé",
            f"{_state['done'] - _state['skipped']} documents repris.",
            "/#/papiers",
        )
    except (httpx.HTTPError, KeyError, ValueError) as error:
        _state["error"] = str(error)[:300] or "Paperless ne répond pas."
    finally:
        _state["running"] = False


def start(who=None):
    with _lock:
        if _state["running"]:
            raise ValueError("L'import est déjà en cours.")
        if not papers.overview()["ready"]:
            raise ValueError("Choisis d'abord le dossier des papiers.")
        client = _client()
        _state.update(running=True, done=0, total=0, skipped=0, error="")
    threading.Thread(target=_run, args=(client, who), daemon=True, name="import-paperless").start()
    return progress()
