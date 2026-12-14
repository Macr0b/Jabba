"""Jabba ↔ Immich : la clé d'accès de Jabba et quelques appels à l'API d'Immich (sur le serveur lui-même).

Relier Jabba à Immich, sans rien taper quand c'est possible :
  - Immich tout neuf (aucun compte) : Jabba crée le compte admin (adresse « admin@jabba.local », mot de passe
    tiré au sort) et le range dans Identifiants, comme pour Jellyfin.
  - Immich déjà en service : il faut une fois l'e-mail et le mot de passe de ton compte Immich ; ils sont
    rangés dans Identifiants (lisibles par l'appli seule) et ne servent qu'à fabriquer la clé de Jabba.
Jabba se connecte, crée sa clé « Jabba (Photos) » et la garde dans un fichier lisible par l'appli seule.
La clé est celle de ton compte : la bibliothèque du dossier Photos lui appartient.

Sommaire :
  URL, LINK_FILE, ADMIN_EMAIL, KEY_NAME
  ImmichError                : Immich injoignable, ou réponse refusée (message en français)
  NeedLogin                  : Immich a déjà un compte, et Jabba n'a pas encore son e-mail et son mot de passe
  call(method, path, ...)    : un appel à l'API avec la clé de Jabba (ou un jeton de connexion) ; la réponse JSON
  link()                     : la clé de Jabba (créée au besoin) : {key, user_id, ...} ; NeedLogin, ImmichError
  linked()                   : le lien gardé, ou None
  ping()                     : Immich répond-il ?
  save_login(email, password): note le compte Immich (Identifiants) puis relie
  unlink()                   : retire la clé de Jabba d'Immich et oublie le lien
  set_link(**values)         : retient des choses sur le lien (bibliothèque…)
  interne : _client, _first_admin, _login, _create_key
"""

import os
import secrets

import httpx

from services import json_files, tool_credentials

URL = os.environ.get("JABBA_IMMICH_URL", "http://127.0.0.1:2283/api")
LINK_FILE = os.path.join(os.environ.get("JABBA_DATA", "/data"), "immich-jabba.json")
ADMIN_EMAIL = "admin@jabba.local"
KEY_NAME = "Jabba (Photos)"
TIMEOUT = 30
_transport = None  # les tests branchent ici un faux Immich (httpx.MockTransport)


class ImmichError(Exception):
    pass


class NeedLogin(Exception):
    pass


def _client():
    return httpx.Client(base_url=URL, timeout=TIMEOUT, transport=_transport)


def call(method, path, json=None, params=None, key=None, token=None):
    """`key` : la clé de Jabba (par défaut celle du lien) ; `token` : un jeton de connexion à la place."""
    if token:
        headers = {"Authorization": f"Bearer {token}"}
    else:
        key = key or (linked() or {}).get("key")
        if not key:
            raise ImmichError("Jabba n'est pas relié à Immich.")
        headers = {"x-api-key": key}
    try:
        with _client() as client:
            response = client.request(method, path, json=json, params=params, headers=headers)
    except httpx.HTTPError as error:
        raise ImmichError("Immich ne répond pas (est-il démarré ?).") from error
    if response.status_code == 401:
        raise ImmichError("Immich refuse la clé de Jabba : relie-le de nouveau (Photos › Immich).")
    if response.status_code >= 400:
        raise ImmichError(f"Immich a refusé ({response.status_code}) : {response.text[:200]}")
    return response.json() if response.content else None


def ping():
    """Immich répond-il ? (sans clé)"""
    try:
        with _client() as client:
            return client.get("/server/ping").status_code == 200
    except httpx.HTTPError:
        return False


def linked():
    link = json_files.load(LINK_FILE, {})
    return link if isinstance(link, dict) and link.get("key") else None


def set_link(**values):
    link = json_files.load(LINK_FILE, {})
    link.update(values)
    json_files.save(LINK_FILE, link, private=True)


def _first_admin():
    """Immich tout neuf : Jabba crée le compte admin (mot de passe tiré au sort, rangé dans Identifiants)."""
    password = secrets.token_urlsafe(18)
    try:
        with _client() as client:
            response = client.post(
                "/auth/admin-sign-up", json={"email": ADMIN_EMAIL, "password": password, "name": "Admin"}
            )
    except httpx.HTTPError as error:
        raise ImmichError("Immich ne répond pas (est-il démarré ?).") from error
    if response.status_code >= 400:
        raise ImmichError("Immich n'a pas accepté la création du compte admin.")
    tool_credentials.save("immich", ADMIN_EMAIL, password)


def _login():
    noted = tool_credentials.read("immich")
    if not noted:
        try:
            with _client() as client:
                config = client.get("/server/config").json()
        except (httpx.HTTPError, ValueError) as error:
            raise ImmichError("Immich ne répond pas (est-il démarré ?).") from error
        if config.get("isInitialized"):
            raise NeedLogin()
        _first_admin()
        noted = tool_credentials.read("immich")
    try:
        with _client() as client:
            response = client.post("/auth/login", json={"email": noted["username"], "password": noted["password"]})
    except httpx.HTTPError as error:
        raise ImmichError("Immich ne répond pas (est-il démarré ?).") from error
    if response.status_code >= 400:
        raise NeedLogin()  # le mot de passe noté ne marche plus : on le redemande
    return response.json()["accessToken"]


def _create_key(token):
    created = call("POST", "/api-keys", json={"name": KEY_NAME, "permissions": ["all"]}, token=token)
    me = call("GET", "/users/me", token=token)
    return {"key": created["secret"], "key_id": created["apiKey"]["id"], "user_id": me["id"], "email": me.get("email")}


def link():
    current = linked()
    if current:
        try:
            call("GET", "/users/me", key=current["key"])
            return current
        except ImmichError:
            pass  # clé retirée dans Immich : on en refait une
    values = _create_key(_login())
    keep = {name: value for name, value in (current or {}).items() if name in ("library_id",)}
    json_files.save(LINK_FILE, {**keep, **values}, private=True)
    return linked()


def save_login(email, password):
    tool_credentials.save("immich", email, password)
    return link()


def unlink():
    current = linked()
    if current:
        try:
            call("DELETE", f"/api-keys/{current['key_id']}")
        except ImmichError:
            pass  # Immich arrêté ou clé déjà retirée : on oublie quand même
    json_files.save(LINK_FILE, {}, private=True)
