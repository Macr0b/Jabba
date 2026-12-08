"""Papiers (outil de l'appli, à activer dans l'Établi) : tes documents rangés et retrouvés (à la Paperless-ngx).

Tu déposes un PDF ou une photo (ou le scanner l'enregistre dans « À classer ») : Jabba lit son texte
(services/papers_ocr.py, reconnaissance de caractères si c'est un scan), devine sa date, son expéditeur,
son type et ses étiquettes (services/papers_match.py), lui donne un numéro d'archive, et le range dans
le dossier des papiers selon un modèle (services/papers_paths.py ; par défaut <année>/<nom>). Il arrive marqué « À vérifier » jusqu'à ce que tu le relises.
On le retrouve par n'importe quel mot de son texte. Les fichiers restent des fichiers ordinaires,
visibles dans l'écran Fichiers ; supprimé, un document part dans la corbeille (30 jours).

Fichiers : papiers.json (réglages, documents, expéditeurs, types, étiquettes) ; papiers-textes/<id>.txt ;
papiers-apercus/<id>.jpg ; papiers-cherchables/<id>.pdf (la version cherchable d'un scan).

Sommaire :
  INBOX, ENTITY_KINDS, LIST_KINDS (+ champs à toi, règles, vues : services/papers_rules.py)
  is_enabled() / set_enabled(on) / set_root(path) / rebase_root(new) (le dossier a déménagé : tool_folders)
  overview(query, filters, viewer)           : documents (filtrés, du plus récent), expéditeurs, types, étiquettes
  document(id)                       : un document, avec son texte
  add_file(real_path, name, who, known) : range un fichier et le met dans la file de lecture (ValueError si déjà là)
  update(id, fields) / delete(id)    : modifier (le marque vérifié) / mettre à la corbeille
  set_visible(id, value, login)      : qui voit ce document (papers_access)
  check_visible(ids, login)          : KeyError si l'un est réservé à d'autres
  purge_private_trash()              : vide la corbeille des papiers réservés (30 jours)
  reprocess(id)                      : relire son texte
  replace_file(id, path)             : son fichier remplacé (tourné), puis relu
  real_path(id) / thumbnail_path(id) / archive_path(id) (un papier déplacé depuis Fichiers est retrouvé)
  add_entity / update_entity / delete_entity(kind, …) : expéditeurs, types, étiquettes
  watch()                            : relève le dossier « À classer » (si le disque a été écrit), relance ce qui attend
  interne : _read, _write, _disks, _root_real, _virtual, _store, _relocate, _store_private, _to_private, _to_shared, _queue, _work, _set_status, _process, _text,
            _learning, _guess, _clean, _remind, _file_away,
            _search_text, _entity_fields
"""

import datetime
import hashlib
import os
import queue
import shutil
import threading
import time

from services import (
    disk_activity,
    disk_browser,
    files_source,
    json_files,
    notifications,
    papers_access,
    papers_learn,
    papers_match,
    papers_ocr,
    papers_paths,
    papers_relocate,
    papers_rules,
    papers_snippet,
    tool_folders,
    tool_switch,
    workshop,
)

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "papiers.json")
TEXT_DIR = os.path.join(DATA_DIR, "papiers-textes")
THUMB_DIR = os.path.join(DATA_DIR, "papiers-apercus")
ARCHIVE_DIR = os.path.join(DATA_DIR, "papiers-cherchables")
INBOX = papers_paths.INBOX  # « À classer »
ENTITY_KINDS = ("correspondents", "types", "tags")
# Les autres listes des réglages (services/papers_rules.py) : champs à toi, règles, vues enregistrées.
LIST_KINDS = (*ENTITY_KINDS, "fields", "rules", "views")
CLEANERS = {"fields": papers_rules.clean_field, "rules": papers_rules.clean_rule, "views": papers_rules.clean_view}
MODES = ("auto", "any", "all", "exact", "none")
MAX_SIZE = 200 * 1024**2
_lock = threading.RLock()
_jobs = queue.Queue()
_worker = None


def _read():
    state = json_files.load(STATE_FILE, {}) or {}
    for key in ("documents", *LIST_KINDS):
        state.setdefault(key, [])
    state.setdefault("next_asn", 1)
    return state


def _write(state):
    json_files.save(STATE_FILE, state)


# Activé ou non dans l'Établi (services/tool_switch.py).
_is_switched_on, set_enabled = tool_switch.switch(lambda: _read(), lambda state: _write(state), _lock)


def is_enabled():
    """Activé dans l'Établi, et ses données lisibles : disque de données chiffré mais fermé = en pause
    (rien ne doit s'écrire à côté, sur le disque du système)."""
    from services import data_lock  # data_lock déplace les fichiers de papiers : import à la demande

    return not data_lock.locked() and _is_switched_on()


def _disks():
    return {**disk_browser.roots(), **files_source.known_disks()}, set()


def _root_real(state):
    """Le dossier des papiers sur le serveur (None s'il n'est pas choisi ou plus branché)."""
    if not state.get("root"):
        return None
    try:
        real, _ = disk_browser.resolve(state["root"], *_disks())
    except disk_browser.Refusal:
        return None
    return real if real and os.path.isdir(real) else None


def set_root(path):
    path = "/".join(part for part in str(path or "").split("/") if part)
    try:
        real, _ = disk_browser.resolve(path, *_disks())
    except disk_browser.Refusal:
        real = None
    if real is not None and "/" not in path:
        raise ValueError("Choisis un dossier à l'intérieur (par exemple « Mes dossiers › Papiers »).")
    if real is None:
        raise ValueError(
            "Ce dossier est rangé à l'intérieur de Nextcloud, où Papiers ne peut pas lire ses fichiers : "
            "choisis-en un dans « Mes dossiers » ou sur un disque."
        )
    if papers_access.in_guest_folder(real):
        raise ValueError("Ce dossier est lu par les invités du Wi-Fi : choisis-en un autre pour tes papiers.")
    os.makedirs(os.path.join(real, INBOX), exist_ok=True)
    disk_browser.finish_upload(os.path.join(real, INBOX))
    with _lock:
        state = _read()
        state["root"] = path
        _write(state)
    return path


def rebase_root(new):
    """Après un déménagement du dossier (tool_folders) : le dossier et le chemin noté de chaque papier suivent."""
    new = "/".join(part for part in str(new).split("/") if part)
    with _lock:
        state = _read()
        old = state.get("root", "")
        for document in state["documents"]:
            if old and str(document.get("path", "")).startswith(old + "/"):
                document["path"] = new + document["path"][len(old) :]
        state["root"] = new
        _write(state)


def _virtual(state, real):
    return state["root"] + "/" + os.path.relpath(real, _root_real(state)).replace(os.sep, "/")


def _store(state, source, name):
    """Range le fichier dans <dossier>/<année>/ sous un nom libre ; renvoie son chemin réel."""
    folder = os.path.join(_root_real(state), str(datetime.date.today().year))
    if not os.path.isdir(folder):
        os.makedirs(folder)
        disk_browser.finish_upload(folder)  # au compte du serveur, comme ce qu'on crée dans Fichiers
    base, extension = os.path.splitext(os.path.basename(name))
    target, number = os.path.join(folder, base + extension.lower()), 2
    while os.path.exists(target):
        target, number = os.path.join(folder, f"{base} ({number}){extension.lower()}"), number + 1
    shutil.move(source, target)
    disk_browser.finish_upload(target)
    return target


def add_file(source, name, who=None, preset=None, origin="upload"):
    """`preset` : un titre, des étiquettes (courriel) ou un dossier (« Ranger dans… » au scan) déjà connus ;
    le document est lu comme les autres.
    `origin` : upload, folder (À classer), mail ou scan — pour les règles."""
    if tool_folders.busy("papiers"):
        raise ValueError("Le dossier des papiers déménage : réessaie dans quelques minutes.")
    extension = os.path.splitext(name)[1].lower()
    if extension not in papers_ocr.KINDS:
        raise ValueError(f"« {name} » : PDF, JPEG, PNG ou TIFF seulement.")
    if os.path.getsize(source) > MAX_SIZE:
        raise ValueError(f"« {name} » : 200 Mo au plus.")
    with open(source, "rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    with _lock:
        state = _read()
        if not _root_real(state):
            raise ValueError("Choisis d'abord le dossier des papiers.")
        twin = next((doc for doc in state["documents"] if doc["sha256"] == digest), None)
        if twin and twin.get("visible_to"):
            raise ValueError(f"« {name} » est déjà dans Papiers.")  # réservé : rien sur lui
        if twin:
            raise ValueError(f"« {name} » est déjà là : {twin['title']} (n° {twin['asn']}).")
        new_id, private = workshop._new_id(), (preset or {}).get("visible_to")
        # Réservé (copie d'un papier réservé) : droit dans les données privées, sans passer par « Mes dossiers ».
        target = _store_private(new_id, source, name) if private else _store(state, source, name)
        document = {
            "id": new_id, "asn": state["next_asn"], "title": os.path.splitext(name)[0][:200],
            "date": "", "correspondent": None, "type": None, "tags": [], "note": "", "inbox": True,
            "path": _virtual(state, target), "name": os.path.basename(target), "size": os.path.getsize(target),
            "sha256": digest, "pages": 0, "ocr": False, "status": "pending", "error": "", "added": time.time(),
            "by": who, "source": origin, "fields": {},
        }  # fmt: skip
        if preset:
            document.update({key: preset[key] for key in ("title", "tags") if preset.get(key)})
            document["folder"] = papers_paths.clean_folder(preset.get("folder"))
            if private:  # fait d'un document réservé : réservé aux mêmes (papers_access)
                owner = preset.get("owner") if preset.get("owner") in private else private[0]
                document.update(visible_to=private, owner=owner)
                document["path"] = papers_access.PRIVATE_PREFIX + new_id + "/" + os.path.basename(target)
        state["next_asn"] += 1
        state["documents"].append(document)
        _write(state)
    _queue(document["id"])
    return document


def _queue(document_id):
    global _worker
    _jobs.put(document_id)
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_work, daemon=True, name="papiers")
        _worker.start()


def _work():
    """Une lecture à la fois : la reconnaissance de caractères est gourmande."""
    while True:
        try:
            document_id = _jobs.get(timeout=60)
        except queue.Empty:
            return
        try:
            _process(document_id)
        except Exception as error:  # noqa: BLE001 — un document illisible ne bloque pas la file
            _set_status(document_id, "error", str(error)[:300] or "lecture impossible")


def _set_status(document_id, status, error=""):
    with _lock:
        state = _read()
        document = next((d for d in state["documents"] if d["id"] == document_id), None)
        if document:
            document.update(status=status, error=error)
            _write(state)


def _process(document_id):
    from services import papers_separator  # il découpe avec papers_pdf, qui utilise ce module : import ici

    path = real_path(document_id)
    found = papers_ocr.read(path)
    if papers_separator.split_at_separators(document_id, found["text"], found["pages"]):
        return  # une pile scannée avec des pages intercalaires : ses morceaux sont devenus des documents
    os.makedirs(TEXT_DIR, exist_ok=True)
    with open(os.path.join(TEXT_DIR, f"{document_id}.txt"), "w", encoding="utf-8") as file:
        file.write(found["text"])
    if found.get("archive"):  # un scan : sa version PDF cherchable
        os.makedirs(ARCHIVE_DIR, exist_ok=True)
        with open(os.path.join(ARCHIVE_DIR, f"{document_id}.pdf"), "wb") as file:
            file.write(found["archive"])
    try:
        os.makedirs(THUMB_DIR, exist_ok=True)
        with open(os.path.join(THUMB_DIR, f"{document_id}.jpg"), "wb") as file:
            file.write(papers_ocr.thumbnail(path))
    except (RuntimeError, OSError):
        pass  # pas d'aperçu : la carte montre une icône
    with _lock:
        state = _read()
        document = workshop._find(state["documents"], document_id, "document")
        guess = _guess(state, document_id, found["text"])
        document.update(pages=found["pages"] or document["pages"], ocr=found["ocr"], status="ready", error="")
        document["archive"] = os.path.isfile(os.path.join(ARCHIVE_DIR, f"{document_id}.pdf"))
        document["date"] = document["date"] or guess["date"]
        document["correspondent"] = document["correspondent"] or guess["correspondent"]
        document["type"] = document["type"] or guess["type"]
        document["tags"] = list(dict.fromkeys(document["tags"] + guess["tags"]))
        if not document.get("ruled"):  # les règles : à l'arrivée seulement (relire ne défait pas tes corrections)
            document.update(papers_rules.apply(state["rules"], document, found["text"], state), ruled=True)
        _write(state)
    _file_away(document_id)  # rangé selon le modèle (année, expéditeur…), maintenant qu'on sait


_learned = {"key": None, "model": None}


def _learning(state, document_id):
    """Le modèle appris des documents vérifiés (refait seulement quand ils changent)."""
    examples = [d for d in state["documents"] if not d["inbox"] and d["status"] == "ready" and d["id"] != document_id]
    key = hash(tuple((d["id"], d["correspondent"], d["type"], tuple(d["tags"])) for d in examples))
    if _learned["key"] != key:
        labels = [(papers_learn.words(_text(d["id"])), d) for d in examples]
        _learned.update(key=key, model=papers_learn.model(labels))
    return _learned["model"]


def _guess(state, document_id, text):
    """Les règles d'abord (mots à reconnaître) ; puis, pour ce qui reste et ce qui est en mode « auto »,
    ce que Jabba a appris des documents vérifiés."""
    guess = papers_match.guess(text, state)
    auto = {kind: {e["id"] for e in state[kind] if e.get("mode", "auto") == "auto"} for kind in ENTITY_KINDS}
    learned = papers_learn.predict(_learning(state, document_id), text, auto)
    guess["correspondent"] = guess["correspondent"] or learned["correspondent"]
    guess["type"] = guess["type"] or learned["type"]
    guess["tags"] = list(dict.fromkeys(guess["tags"] + learned["tags"]))
    return guess


def real_path(document_id):
    state = _read()
    document = workshop._find(state["documents"], document_id, "document")
    if papers_access.is_private(document):  # réservé : dans les données privées de Jabba
        real = papers_access.private_path(document)
        if not os.path.isfile(real):
            raise KeyError("fichier du document")
        return real
    try:
        real, _ = disk_browser.resolve(document["path"], *_disks())
    except disk_browser.Refusal:
        real = None
    if real is None or not os.path.isfile(real):
        real = _relocate(document_id)
    return real


_missing = {}  # id -> moment du dernier essai raté : on ne refouille pas le dossier à chaque demande


def _relocate(document_id):
    """Déplacé ou renommé depuis Fichiers : retrouvé par son empreinte, et son chemin noté à jour.
    La recherche se fait hors du verrou (elle peut lire tout le dossier) ; une par 5 minutes au plus."""
    if time.time() - _missing.get(document_id, 0) < 300:
        raise KeyError("fichier du document")
    state = _read()
    document = workshop._find(state["documents"], document_id, "document")
    found = papers_relocate.find(_root_real(state), document)
    if found is None:
        _missing[document_id] = time.time()
        raise KeyError("fichier du document")
    with _lock:
        state = _read()
        current = workshop._find(state["documents"], document_id, "document")
        current["path"], current["name"] = _virtual(state, found), os.path.basename(found)
        _write(state)
    return found


def _store_private(document_id, source, name):
    folder = os.path.join(papers_access.PRIVATE_DIR, document_id)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    base, extension = os.path.splitext(os.path.basename(name))
    target = os.path.join(folder, (base or "document") + extension.lower())
    shutil.move(source, target)
    return target


def purge_private_trash(days=30):
    """La corbeille des papiers réservés se vide après 30 jours, comme l'autre."""
    trash = os.path.join(papers_access.PRIVATE_DIR, ".corbeille")
    for name in os.listdir(trash) if os.path.isdir(trash) else []:
        path = os.path.join(trash, name)
        if time.time() - os.lstat(path).st_mtime > days * 86400:
            shutil.rmtree(path, ignore_errors=True)


def _to_private(state, document, real):
    """Le fichier quitte « Mes dossiers » pour les données privées de Jabba (hors Fichiers et Nextcloud)."""
    folder = os.path.join(papers_access.PRIVATE_DIR, document["id"])
    os.makedirs(folder, mode=0o700, exist_ok=True)
    target = os.path.join(folder, os.path.basename(real))
    shutil.move(real, target)
    document["path"] = papers_access.PRIVATE_PREFIX + document["id"] + "/" + os.path.basename(real)


def _to_shared(state, document):
    """De retour pour tous : le fichier revient dans le dossier des papiers (puis se range selon le modèle)."""
    private = papers_access.private_path(document)
    target = _store(state, private, os.path.basename(private))
    shutil.rmtree(os.path.dirname(private), ignore_errors=True)
    document["path"], document["name"] = _virtual(state, target), os.path.basename(target)


def archive_path(document_id):
    """Le PDF cherchable d'un scan (KeyError s'il n'y en a pas)."""
    path = os.path.join(ARCHIVE_DIR, f"{workshop._find(_read()['documents'], document_id, 'document')['id']}.pdf")
    if not os.path.isfile(path):
        raise KeyError("PDF cherchable")
    return path


def thumbnail_path(document_id):
    path = os.path.join(THUMB_DIR, f"{workshop._find(_read()['documents'], document_id, 'document')['id']}.jpg")
    if not os.path.isfile(path):
        raise KeyError("aperçu")
    return path


def _text(document_id):
    try:
        with open(os.path.join(TEXT_DIR, f"{document_id}.txt"), encoding="utf-8") as file:
            return file.read()
    except OSError:
        return ""


def _search_text(document, names, text=None):
    text = _text(document["id"]) if text is None else text
    parts = [document["title"], document["note"], str(document["asn"]), document["name"], text]
    parts += [names.get(document["correspondent"], ""), names.get(document["type"], "")]
    parts += [names.get(tag, "") for tag in document["tags"]]
    return papers_match.plain(" ".join(parts))


def overview(query="", filters=None, viewer=None):
    """Les documents qui contiennent tous les mots cherchés (titre, texte, expéditeur…), du plus récent.
    `viewer` : seulement ceux que ce compte voit (papers_access)."""
    filters = filters or {}
    state = _read()
    if viewer is not None:
        state["documents"] = [d for d in state["documents"] if papers_access.can_see(d, viewer)]
    names = {entry["id"]: entry["name"] for kind in ENTITY_KINDS for entry in state[kind]}
    words = papers_match.plain(query).split()
    documents = []
    for document in state["documents"]:
        if any(document.get(key) != value for key, value in filters.items() if key in ("correspondent", "type")):
            continue
        if filters.get("tag") and filters["tag"] not in document["tags"]:
            continue
        if filters.get("inbox") and not document["inbox"]:
            continue
        text = _text(document["id"]) if words else ""
        if words and not all(word in _search_text(document, names, text) for word in words):
            continue
        # Le passage où sont les mots, surlignés (papers_snippet), pour voir d'un coup d'œil pourquoi.
        documents.append({**document, "snippet": papers_snippet.snippet(text, words)} if words else document)
    documents.sort(key=lambda d: (d["date"] or "", d["added"]), reverse=True)
    counts = {"all": len(state["documents"]), "inbox": sum(1 for d in state["documents"] if d["inbox"])}
    entities = {kind: state[kind] for kind in LIST_KINDS}
    return {
        "root": state.get("root", ""),
        "ready": bool(_root_real(state)),
        "documents": documents,
        "counts": counts,
        "path_template": state.get("path_template") or papers_paths.DEFAULT,
        **entities,
    }


def _file_away(document_id):
    """Range le fichier selon le modèle ; s'il ne peut pas bouger (disque en lecture seule…), il reste où il est."""
    try:
        papers_paths.file_away(document_id)
    except (KeyError, OSError):
        pass


def document(document_id):
    found = workshop._find(_read()["documents"], document_id, "document")
    return {**found, "text": _text(document_id)}


def update(document_id, fields):
    with _lock:
        state = _read()
        found = workshop._find(state["documents"], document_id, "document")
        known = {kind: {entry["id"] for entry in state[kind]} for kind in ENTITY_KINDS}
        if "title" in fields:
            found["title"] = workshop._text(fields["title"], "title", required=True)
        if "date" in fields:
            found["date"] = workshop._date(fields["date"]) if fields["date"] else ""
        for key, kind in (("correspondent", "correspondents"), ("type", "types")):
            if key in fields:
                if fields[key] and fields[key] not in known[kind]:
                    raise ValueError("Choix inconnu.")
                found[key] = fields[key] or None
        if "tags" in fields:
            if not isinstance(fields["tags"], list) or not set(fields["tags"]) <= known["tags"]:
                raise ValueError("Étiquette inconnue.")
            found["tags"] = list(dict.fromkeys(fields["tags"]))
        if "note" in fields:
            found["note"] = workshop._text(fields["note"], "parts")
        if "fields" in fields:
            found["fields"] = papers_rules.field_values(state["fields"], fields["fields"])
        if "folder" in fields:  # « Ranger dans… » (services/papers_folders.py)
            found["folder"] = papers_paths.clean_folder(fields["folder"])
        found["inbox"] = fields.get("inbox") is True  # enregistrer = vérifié, sauf demande contraire
        _write(state)
    _file_away(document_id)  # le fichier suit (titre, date, expéditeur changés)
    return document(document_id)


def check_visible(ids, login):
    """KeyError si l'un de ces documents est réservé à d'autres (on fait comme s'il n'existait pas)."""
    documents = {document["id"]: document for document in _read()["documents"]}
    for document_id in ids if isinstance(ids, list) else []:
        found = documents.get(document_id)
        if found is not None and not papers_access.can_see(found, login):
            raise KeyError("document")


def set_visible(document_id, value, login):
    """Qui voit ce document (papers_access) : None pour tous ceux qui ont Papiers, sinon une liste de comptes.
    Réservé, son fichier passe dans les données privées ; rouvert à tous, il revient dans le dossier des papiers."""
    visible = papers_access.clean_visible(value, login)
    with _lock:
        state = _read()
        found = workshop._find(state["documents"], document_id, "document")
        if not papers_access.can_see(found, login):
            raise KeyError("document")
        if not papers_access.can_change(found, login):
            raise ValueError("Seul celui qui l'a réservé peut changer qui le voit.")
        owner = (found.get("owner") if found.get("visible_to") else None) or login
        if visible is None:
            found.pop("visible_to", None)
            found.pop("owner", None)
            if papers_access.is_private(found):
                _to_shared(state, found)
        else:
            found["visible_to"], found["owner"] = sorted({owner, *visible}), owner
            if not papers_access.is_private(found):
                _to_private(state, found, real_path(document_id))
        _write(state)
    if visible is None:
        _file_away(document_id)
    return document(document_id)


def delete(document_id):
    with _lock:
        state = _read()
        found = workshop._find(state["documents"], document_id, "document")
        if papers_access.is_private(found):  # réservé : sa corbeille à part, dans les données privées
            trash = os.path.join(papers_access.PRIVATE_DIR, ".corbeille")
            os.makedirs(trash, mode=0o700, exist_ok=True)
            try:
                kept = os.path.join(trash, found["id"])
                shutil.move(os.path.dirname(papers_access.private_path(found)), kept)
                os.utime(kept)  # les 30 jours partent d'aujourd'hui
            except (OSError, KeyError):
                pass
        else:
            try:
                disk_browser.delete(found["path"], *_disks())  # à la corbeille, 30 jours
            except disk_browser.Refusal:
                pass  # le fichier n'est plus là : on retire quand même la fiche
        state["documents"] = [d for d in state["documents"] if d["id"] != document_id]
        _write(state)
    for folder, extension in ((TEXT_DIR, "txt"), (THUMB_DIR, "jpg"), (ARCHIVE_DIR, "pdf")):
        try:
            os.remove(os.path.join(folder, f"{document_id}.{extension}"))
        except OSError:
            pass


def replace_file(document_id, path):
    """Le fichier d'un document remplacé (tourné) par `path` : son empreinte suit, puis il est relu."""
    with open(path, "rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    shutil.move(path, real_path(document_id))
    with _lock:
        state = _read()
        workshop._find(state["documents"], document_id, "document")["sha256"] = digest
        _write(state)
    reprocess(document_id)


def reprocess(document_id):
    _set_status(document_id, "pending")
    _queue(document_id)


def _entity_fields(kind, fields, current=None):
    result = {}
    if current is None or "name" in fields:
        result["name"] = workshop._text(fields.get("name"), "name", required=True)
    if current is None or "match" in fields:
        result["match"] = workshop._text(fields.get("match"), "title")
    if current is None or "mode" in fields:
        mode = fields.get("mode") or "auto"
        if mode not in MODES:
            raise ValueError("Mode inconnu.")
        result["mode"] = mode
    if kind == "tags" and (current is None or "color" in fields):
        color = fields.get("color") or "grey"
        if color not in ("green", "blue", "orange", "purple", "red", "yellow", "grey"):
            raise ValueError("Couleur inconnue.")
        result["color"] = color
    return result


def _clean(kind, fields, current=None):
    if kind not in LIST_KINDS:
        raise ValueError("Liste inconnue.")
    if kind in CLEANERS:  # champ, règle, vue : remplacés en entier
        return CLEANERS[kind]({**(current or {}), **fields})
    return _entity_fields(kind, fields, current)


def add_entity(kind, fields):
    with _lock:
        state = _read()
        entry = {"id": workshop._new_id(), **_clean(kind, fields)}
        if any(e["name"].lower() == entry["name"].lower() for e in state[kind]):
            raise ValueError(f"« {entry['name']} » existe déjà.")
        state[kind].append(entry)
        if kind in ENTITY_KINDS or kind == "fields":  # les règles et les vues gardent leur ordre
            state[kind].sort(key=lambda e: papers_match.plain(e["name"]))
        _write(state)
    return entry


def update_entity(kind, entry_id, fields):
    with _lock:
        state = _read()
        entry = workshop._find(state.get(kind, []), entry_id, "élément")
        entry.update(_clean(kind, fields, entry))
        _write(state)
    return entry


def delete_entity(kind, entry_id):
    if kind not in LIST_KINDS:
        raise ValueError("Liste inconnue.")
    with _lock:
        state = _read()
        workshop._find(state[kind], entry_id, "élément")
        state[kind] = [e for e in state[kind] if e["id"] != entry_id]
        key = {"correspondents": "correspondent", "types": "type"}.get(kind)
        for document in state["documents"]:
            if key and document[key] == entry_id:
                document[key] = None
            if kind == "tags" and entry_id in document["tags"]:
                document["tags"].remove(entry_id)
            if kind == "fields":
                document.get("fields", {}).pop(entry_id, None)
        _write(state)


def watch():
    """Chaque minute : les fichiers posés dans « À classer » (scanner, Nextcloud, Fichiers) entrent ; ce qui
    attend encore d'être lu (après un redémarrage) repart dans la file."""
    if not is_enabled() or tool_folders.busy("papiers"):
        return []  # en plein déménagement : on n'y touche pas
    state = _read()
    root = _root_real(state)
    if not root:
        return []
    added = []
    inbox = os.path.join(root, INBOX)
    # Rien écrit sur le disque depuis la dernière minute : rien n'a pu arriver, le disque peut dormir.
    names = os.listdir(inbox) if disk_activity.changed("papers:inbox", inbox) and os.path.isdir(inbox) else []
    for name in sorted(names):
        path = os.path.join(inbox, name)
        if name.startswith(".") or not os.path.isfile(path):
            continue
        if time.time() - os.path.getmtime(path) < 30:
            disk_activity.forget("papers:inbox")  # encore en train d'arriver : revu la minute suivante
            continue
        try:
            added.append(add_file(path, name, "À classer", origin="folder")["title"])
        except ValueError:
            refused = os.path.join(inbox, "Refusés")  # déjà là, ou format inconnu : mis de côté, pas perdu
            os.makedirs(refused, exist_ok=True)
            shutil.move(path, os.path.join(refused, f"{int(time.time())}-{name}"))
    if _worker is None or not _worker.is_alive():
        for document in state["documents"]:
            if document["status"] == "pending":
                _queue(document["id"])
    _remind()
    return added


def _remind():
    """Les échéances des champs date (« prévenir N jours avant ») : une alerte chacune, une seule fois."""
    with _lock:
        state = _read()
        due = papers_rules.due_soon(state)
        for document, field, value in due:
            document.setdefault("announced", []).append(f"{field['id']}:{value}")
        if due:
            _write(state)
    for document, field, value in due:
        day = f"{value[8:10]}/{value[5:7]}/{value[:4]}"
        private = document.get("visible_to")  # réservé : l'alerte ne va qu'à leurs appareils, hors du journal
        notifications.send(
            "papers",
            f"{field['name']} le {day}",
            document["title"],
            f"/#/papiers?doc={document['id']}",
            family="file",
            recipients=papers_access.devices(private) if private else None,
            log=not private,
        )
