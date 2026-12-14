"""Un faux Immich pour les tests de la vitrine (services/photos_showcase.py) : juste ce que Jabba appelle,
avec le comportement d'Immich pour une bibliothèque externe en lecture seule (un fichier qui disparaît du
disque : sa fiche passe « hors ligne » et à la corbeille au scan suivant ; un fichier déplacé : nouvelle fiche).

Sommaire :
  FakeImmich(folders)     : folders = {chemin vu par Immich : vrai dossier}
  .transport              : à brancher sur immich_api._transport
  .scan()                 : relit les bibliothèques (comme le scan d'Immich)
  .trash(id) / .untrash(id) / .album_named(nom) / .asset_at(chemin) / .add_album(nom, ids)
  interne : _route, _search, _now, _album_json, handlers
"""

import base64
import datetime
import hashlib
import itertools
import json
import os

import httpx


class FakeImmich:
    def __init__(self, folders, initialized=False):
        self.folders = folders
        self.initialized = initialized
        self.users = {}
        self.keys = {}
        self.libraries = {}
        self.assets = {}
        self.albums = {}
        self.ids = itertools.count(1)
        self.transport = httpx.MockTransport(self._route)

    # ---------------------------------------------------------------- outils des tests
    def _now(self):
        return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")

    def _real(self, path):
        for inside, real in self.folders.items():
            if path.startswith(inside + "/"):
                return real + path[len(inside) :]
        return None

    def scan(self):
        for library in self.libraries.values():
            seen = set()
            for base in library["importPaths"]:
                real_base = self._real(base + "/x")[:-2]
                for folder, children, files in os.walk(real_base):
                    children[:] = [name for name in children if not name.startswith(".")]
                    for name in files:
                        path = base + os.path.join(folder, name)[len(real_base) :]
                        seen.add(path)
                        self._import(library, path, os.path.join(folder, name))
            for asset in self.assets.values():
                if asset["libraryId"] == library["id"] and asset["originalPath"] not in seen and not asset["isOffline"]:
                    asset.update(isOffline=True, isTrashed=True, trashedAt=self._now())

    def _import(self, library, path, real):
        if any(asset["originalPath"] == path and not asset["isOffline"] for asset in self.assets.values()):
            return
        with open(real, "rb") as file:
            checksum = base64.b64encode(hashlib.sha1(file.read()).digest()).decode()
        asset_id = f"asset-{next(self.ids)}"
        self.assets[asset_id] = {
            "id": asset_id,
            "originalPath": path,
            "checksum": checksum,
            "libraryId": library["id"],
            "isOffline": False,
            "isTrashed": False,
            "trashedAt": None,
            "visibility": "timeline",
        }

    def trash(self, asset_id):
        self.assets[asset_id].update(isTrashed=True, trashedAt=self._now())

    def untrash(self, asset_id):
        self.assets[asset_id].update(isTrashed=False, trashedAt=None)

    def asset_at(self, ending):
        found = [a for a in self.assets.values() if a["originalPath"].endswith(ending) and not a["isOffline"]]
        return found[0] if found else None

    def album_named(self, name):
        return next((album for album in self.albums.values() if album["albumName"] == name), None)

    def add_album(self, name, ids):
        album_id = f"album-{next(self.ids)}"
        self.albums[album_id] = {"id": album_id, "albumName": name, "assets": list(ids), "updatedAt": self._now()}
        return album_id

    # ---------------------------------------------------------------- l'API
    def _route(self, request):
        body = json.loads(request.content) if request.content else {}
        path = request.url.path.removeprefix("/api")
        if path not in ("/server/config", "/server/ping", "/auth/admin-sign-up", "/auth/login"):
            key = request.headers.get("x-api-key")
            token = request.headers.get("authorization")
            if key not in self.keys and token != "Bearer jeton":
                return httpx.Response(401, json={"message": "Invalid API key"})
        for (method, pattern), handler in HANDLERS.items():
            if method == request.method and _match(pattern, path):
                answer = handler(self, body, path.split("/"))
                if isinstance(answer, httpx.Response):
                    return answer
                return httpx.Response(200, json=answer)
        return httpx.Response(404, json={"message": f"{request.method} {path}"})

    def _search(self, body):
        items = []
        for asset in self.assets.values():
            if body.get("libraryId") and asset["libraryId"] != body["libraryId"]:
                continue
            if body.get("albumIds") and not any(asset["id"] in self.albums[a]["assets"] for a in body["albumIds"]):
                continue
            if asset["isTrashed"] and not body.get("withDeleted"):
                continue
            if body.get("trashedAfter") and not (asset["trashedAt"] and asset["trashedAt"] >= body["trashedAfter"]):
                continue
            items.append(dict(asset))
        page, size = body.get("page", 1), body.get("size", 1000)
        chunk = items[(page - 1) * size : page * size]
        return {"assets": {"items": chunk, "nextPage": str(page + 1) if len(items) > page * size else None}}

    def _album_json(self, album):
        return {key: album[key] for key in ("id", "albumName", "updatedAt")} | {"assetCount": len(album["assets"])}


def _match(pattern, path):
    left, right = pattern.split("/"), path.split("/")
    return len(left) == len(right) and all(a == "*" or a == b for a, b in zip(left, right))


def _sign_up(fake, body, _):
    if fake.initialized:
        return httpx.Response(400, json={"message": "already"})
    fake.initialized = True
    fake.users[body["email"]] = {"password": body["password"], "id": "user-1"}
    return {"id": "user-1"}


def _login(fake, body, _):
    user = fake.users.get(body.get("email"))
    if not user or user["password"] != body.get("password"):
        return httpx.Response(401, json={"message": "Incorrect email or password"})
    fake.me = body["email"]
    return {"accessToken": "jeton", "userId": user["id"]}


def _create_key(fake, body, _):
    secret = f"cle-{next(fake.ids)}"
    fake.keys[secret] = {"id": f"key-{len(fake.keys) + 1}", "name": body["name"]}
    return {"secret": secret, "apiKey": fake.keys[secret]}


def _delete_key(fake, _, parts):
    for secret, key in list(fake.keys.items()):
        if key["id"] == parts[2]:
            fake.keys.pop(secret)
    return None


def _create_library(fake, body, _):
    library_id = f"library-{next(fake.ids)}"
    fake.libraries[library_id] = {"id": library_id, **body}
    return fake.libraries[library_id]


def _update_library(fake, body, parts):
    fake.libraries[parts[2]].update(body)
    return fake.libraries[parts[2]]


def _delete_library(fake, _, parts):
    fake.libraries.pop(parts[2])
    for asset_id in [a for a, asset in fake.assets.items() if asset["libraryId"] == parts[2]]:
        fake.assets.pop(asset_id)
    return None


def _create_album(fake, body, _):
    album_id = fake.add_album(body["albumName"], body.get("assetIds", []))
    fake.albums[album_id]["description"] = body.get("description")
    return fake._album_json(fake.albums[album_id])


def _patch_album(fake, body, parts):
    fake.albums[parts[2]].update(body, updatedAt=fake._now())
    return fake._album_json(fake.albums[parts[2]])


def _album_assets(fake, body, parts, add):
    album = fake.albums[parts[2]]
    if add:
        album["assets"] += [asset_id for asset_id in body["ids"] if asset_id not in album["assets"]]
    else:
        album["assets"] = [asset_id for asset_id in album["assets"] if asset_id not in body["ids"]]
    album["updatedAt"] = fake._now()
    return [{"id": asset_id, "success": True} for asset_id in body["ids"]]


def _delete_assets(fake, body, _):
    for asset_id in body["ids"]:
        fake.assets.pop(asset_id, None)
        for album in fake.albums.values():
            album["assets"] = [a for a in album["assets"] if a != asset_id]
    return None


def _asset(fake, _, parts):
    asset = fake.assets.get(parts[2])
    return dict(asset) if asset else httpx.Response(404, json={"message": "Not found"})


HANDLERS = {
    ("GET", "/server/config"): lambda fake, *_: {"isInitialized": fake.initialized},
    ("GET", "/server/ping"): lambda fake, *_: {"res": "pong"},
    ("POST", "/auth/admin-sign-up"): _sign_up,
    ("POST", "/auth/login"): _login,
    ("POST", "/api-keys"): _create_key,
    ("DELETE", "/api-keys/*"): _delete_key,
    ("GET", "/users/me"): lambda fake, *_: {"id": "user-1", "email": getattr(fake, "me", None)},
    ("GET", "/libraries"): lambda fake, *_: list(fake.libraries.values()),
    ("POST", "/libraries"): _create_library,
    ("PUT", "/libraries/*"): _update_library,
    ("DELETE", "/libraries/*"): _delete_library,
    ("POST", "/libraries/*/scan"): lambda fake, *_: fake.scan(),
    ("POST", "/search/metadata"): lambda fake, body, _: fake._search(body),
    ("GET", "/albums"): lambda fake, *_: [fake._album_json(album) for album in fake.albums.values()],
    ("POST", "/albums"): _create_album,
    ("PATCH", "/albums/*"): _patch_album,
    ("DELETE", "/albums/*"): lambda fake, _, parts: fake.albums.pop(parts[2]) and None,
    ("PUT", "/albums/*/assets"): lambda fake, body, parts: _album_assets(fake, body, parts, True),
    ("DELETE", "/albums/*/assets"): lambda fake, body, parts: _album_assets(fake, body, parts, False),
    ("GET", "/assets/*"): _asset,
    ("DELETE", "/assets"): _delete_assets,
}
