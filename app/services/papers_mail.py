"""Papiers : relever une boîte mail et faire entrer ses pièces jointes (la « relève des courriels » de
Paperless-ngx). Toutes les 10 minutes, les courriels pas encore lus du dossier choisi — filtrés par
expéditeur et/ou par mots du sujet — donnent leurs PDF et photos à Papiers ; le courriel est ensuite
marqué lu (ou rangé dans un dossier). Le sujet devient le titre ; une étiquette peut être ajoutée.

Connexion chiffrée seulement (IMAP sur TLS, port 993). Le mot de passe (de préférence un « mot de passe
d'application » de la messagerie) est gardé dans un fichier lisible par l'appli seule, jamais renvoyé
à l'écran.

Fichier : papiers-courriels.json → {"accounts": [{id, server, user, password, folder, sender, subject,
after ("read" | "move"), move_to, tag, checked, error, imported}]}

Sommaire :
  accounts()                   : les boîtes, sans mot de passe
  save_account(fields, id)     : ajoute ou modifie une boîte (mot de passe vide : on garde l'ancien)
  delete_account(id)
  check_account(id)            : essaie la connexion tout de suite ; renvoie combien de pièces sont entrées
  watch()                      : la relève (toutes les 10 minutes)
  interne : _read, _write, _fields, _connect, _criteria, _attachments, _fetch, _decode
"""

import email
import email.header
import imaplib
import os
import re
import ssl
import tempfile
import threading
import time

from services import json_files, papers, papers_ocr, workshop

STATE_FILE = os.path.join(papers.DATA_DIR, "papiers-courriels.json")
MAX_MESSAGES = 50  # par relève et par boîte : une première relève d'une grosse boîte se fait en plusieurs fois
SERVER = re.compile(r"[a-z0-9.-]{3,200}")
_lock = threading.Lock()


def _read():
    state = json_files.load(STATE_FILE, {}) or {}
    state.setdefault("accounts", [])
    return state


def _write(state):
    json_files.save(STATE_FILE, state, private=True)


def accounts():
    return [{key: value for key, value in account.items() if key != "password"} for account in _read()["accounts"]]


def _fields(fields, current):
    server = str(fields.get("server", current.get("server", ""))).strip().lower()
    if not SERVER.fullmatch(server) or "." not in server:
        raise ValueError("Serveur de messagerie inconnu (par exemple imap.gmail.com).")
    result = {
        "server": server,
        "user": workshop._text(fields.get("user", current.get("user")), "name", required=True),
        "folder": workshop._text(fields.get("folder") or current.get("folder") or "INBOX", "name"),
        "sender": workshop._text(fields.get("sender", current.get("sender", "")), "name"),
        "subject": workshop._text(fields.get("subject", current.get("subject", "")), "name"),
        "after": fields.get("after", current.get("after", "read")),
        "move_to": workshop._text(fields.get("move_to", current.get("move_to", "")), "name"),
        "tag": fields.get("tag", current.get("tag")) or None,
    }
    if result["tag"] and result["tag"] not in {tag["id"] for tag in papers.overview()["tags"]}:
        raise ValueError("Étiquette inconnue.")
    if result["after"] not in ("read", "move") or (result["after"] == "move" and not result["move_to"]):
        raise ValueError("Après la relève : marquer lu, ou ranger dans un dossier (à nommer).")
    password = fields.get("password") or current.get("password")
    if not isinstance(password, str) or not password or len(password) > 500:
        raise ValueError("Mot de passe manquant.")
    result["password"] = password
    return result


def save_account(fields, account_id=None):
    with _lock:
        state = _read()
        current = workshop._find(state["accounts"], account_id, "boîte") if account_id else {}
        cleaned = _fields(fields, current)
        if account_id:
            current.update(cleaned)
        else:
            current = {"id": workshop._new_id(), **cleaned, "checked": None, "error": "", "imported": 0}
            state["accounts"].append(current)
        _write(state)
    return {key: value for key, value in current.items() if key != "password"}


def delete_account(account_id):
    with _lock:
        state = _read()
        workshop._find(state["accounts"], account_id, "boîte")
        state["accounts"] = [a for a in state["accounts"] if a["id"] != account_id]
        _write(state)


def _connect(account):
    connection = imaplib.IMAP4_SSL(account["server"], 993, ssl_context=ssl.create_default_context(), timeout=30)
    connection.login(account["user"], account["password"])
    return connection


def _criteria(account):
    parts = ["UNSEEN"]
    for key, word in (("sender", "FROM"), ("subject", "SUBJECT")):
        if account.get(key):
            parts += [word, '"' + account[key].replace('"', "") + '"']
    return parts


def _decode(value):
    return str(email.header.make_header(email.header.decode_header(value or ""))).strip()


def _attachments(message):
    """Les PDF et photos d'un courriel : [(nom, octets)]."""
    found = []
    for part in message.walk():
        name = _decode(part.get_filename() or "")
        if name and os.path.splitext(name)[1].lower() in papers_ocr.KINDS:
            data = part.get_payload(decode=True)
            if data:
                found.append((os.path.basename(name.replace("\\", "/")), data))
    return found


def _fetch(account):
    """Une relève : renvoie combien de pièces jointes sont entrées."""
    imported = 0
    connection = _connect(account)
    try:
        connection.select(f'"{account["folder"]}"')
        _, data = connection.search(None, *_criteria(account))
        for number in (data[0] or b"").split()[:MAX_MESSAGES]:
            _, parts = connection.fetch(number, "(RFC822)")
            message = email.message_from_bytes(parts[0][1])
            subject = _decode(message.get("Subject"))[:200]
            files = _attachments(message)
            for index, (name, content) in enumerate(files):
                handle, temporary = tempfile.mkstemp(dir=papers.DATA_DIR, prefix=".courriel-")
                with os.fdopen(handle, "wb") as output:
                    output.write(content)
                try:
                    title = subject if len(files) == 1 and subject else os.path.splitext(name)[0]
                    known = {"title": title, "tags": [account["tag"]] if account.get("tag") else []}
                    papers.add_file(
                        temporary,
                        name,
                        f"Courriel de {_decode(message.get('From'))[:80]}",
                        known,
                        read=True,
                        origin="mail",
                    )
                    imported += 1
                except ValueError:
                    pass  # déjà là
                finally:
                    if os.path.exists(temporary):
                        os.remove(temporary)
            if account["after"] == "move":
                connection.copy(number, f'"{account["move_to"]}"')
                connection.store(number, "+FLAGS", r"\Deleted")
            else:
                connection.store(number, "+FLAGS", r"\Seen")
        if account["after"] == "move":
            connection.expunge()
    finally:
        try:
            connection.logout()
        except (imaplib.IMAP4.error, OSError):
            pass
    return imported


def check_account(account_id):
    account = workshop._find(_read()["accounts"], account_id, "boîte")
    try:
        count, error = _fetch(account), ""
    except (imaplib.IMAP4.error, OSError, ssl.SSLError) as problem:
        count, error = 0, str(problem)[:300] or "Connexion impossible."
    with _lock:
        state = _read()
        current = next((a for a in state["accounts"] if a["id"] == account_id), None)
        if current:
            current.update(checked=time.time(), error=error, imported=current.get("imported", 0) + count)
            _write(state)
    if error:
        raise ValueError(f"Boîte {account['user']} : {error}")
    return count


def watch():
    """Toutes les 10 minutes : chaque boîte."""
    if not papers.is_enabled() or not papers.overview()["ready"]:
        return 0
    total = 0
    for account in _read()["accounts"]:
        try:
            total += check_account(account["id"])
        except ValueError:
            pass  # l'erreur est notée sur la boîte, et montrée à l'écran
    return total
