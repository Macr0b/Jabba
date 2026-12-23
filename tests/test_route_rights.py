"""La carte des droits (tests/route_rights.py) tenue à jour et respectée pour de vrai.

1. Chaque route de l'appli est sur la carte, et la carte ne garde pas de route disparue.
2. Le niveau inscrit est celui que le code demande (lu par tests/route_rights_scan.py).
3. Pour chaque route, une identité juste en dessous de son niveau l'appelle : elle doit être refusée (401 ou 403),
   avant que la route ne fasse quoi que ce soit. Un compte que le réglage « Accès » tient loin d'un outil est
   refusé sur toutes les routes de cet outil. Les routes des invités s'essaient par la porte du Wi-Fi.
4. La porte du Wi-Fi (guest_door.py) n'ouvre que les routes des invités : jamais une route d'admin.

Sommaire :
  DECLARED, BELOW         : la carte à plat ; l'identité juste en dessous de chaque niveau, et la réponse attendue
  client, wifi, identities : l'appli en démo, sa porte du Wi-Fi, et une session par identité (jetons faits sur place)
  fill(path)              : un chemin d'essai (« {id} » → « 1 »)
  ROUTES, _query          : les routes par « MÉTHODE /chemin » ; les paramètres obligatoires de l'adresse
  _every_tool_on          : chaque outil de l'appli activé, pour essayer la garde qui vient après la sienne
  test_*                  : les règles
  interne : CLOSED, _EveryToolClosed, _token, _call, _refusals
"""

import sys
import time

import pytest
from fastapi.testclient import TestClient
from route_rights import RIGHTS
from route_rights_scan import api_routes, route_level

import guest_door
import main
from security import accounts, sessions, tool_access

ROUTES = {f"{method} {path}": route for method, path, route in api_routes(main.app)}
DECLARED = {route: level for level, routes in RIGHTS.items() for route in routes}
CLOSED = {"ranks": ["super"], "accounts": []}

# Niveau → (identité juste en dessous, réponse attendue). Les « ? » (selon le geste) se vérifient sur leur base.
BELOW = {
    "guest": ("wifi_guest", 401),
    "admin": ("nobody", 401),
    "admin+": ("admin", 401),
    "admin+?": ("nobody", 401),
    "admin/super+?": ("nobody", 401),
    "space": ("admin_closed_space", 403),
    "super": ("admin+", 403),
    "super+": ("super", 401),
    "server": ("super+", 403),
}


class _EveryToolClosed:
    """Le réglage « Accès » : chaque outil réservé aux super admins (le compte d'essai est admin)."""

    def get(self, _tool, _default=None):
        return CLOSED


@pytest.fixture(scope="module")
def client():
    return TestClient(main.app, base_url="https://testserver")  # sans « with » : pas de surveillance en fond


@pytest.fixture(scope="module")
def wifi():
    """La porte du Wi-Fi, vue d'un appareil du réseau local sans code d'accès."""
    return TestClient(guest_door.app, base_url="http://testserver", client=("192.168.50.7", 50000))


def _token(username, rank, strong):
    token = sessions.create(username, rank)
    if not strong:
        sessions._read()[sessions._token_hash(token)]["confirmed"] = time.time() - 3600
        sessions._write()
    return token


@pytest.fixture(scope="module")
def identities():
    """Les identités, du plus faible au plus fort (aucune n'est le compte du serveur, qui a tous les droits)."""
    return {
        "nobody": None,
        "admin": _token("serveur-test-admin", "admin", False),
        "admin+": _token("serveur-test-admin", "admin", True),
        "admin_closed_space": _token("serveur-test-admin", "admin", True),
        "super": _token("serveur-test-super", "super", False),
        "super+": _token("serveur-test-super", "super", True),
    }


def fill(path):
    parts = []
    for part in path.split("/"):
        parts.append("1" if part.startswith("{") else part)
    return "/".join(parts)


def _query(route):
    """Les paramètres obligatoires de l'adresse (« ?path=… ») : sans eux, la réponse serait 422 avant la garde."""
    return {param.alias: "1" for param in ROUTES[route].dependant.query_params if param.field_info.is_required()}


def _every_tool_on(monkeypatch):
    for name, module in list(sys.modules.items()):
        if name.startswith("services.") and callable(getattr(module, "is_enabled", None)):
            monkeypatch.setattr(module, "is_enabled", lambda *args: True)


def _call(client, route, token):
    method, path = route.split(" ", 1)
    headers = {"X-Jabba": "1"}
    if token:
        headers["cookie"] = f"{sessions.COOKIE}={token}"
    body = None if method in ("GET", "HEAD", "DELETE") else {}
    return client.request(method, fill(path), headers=headers, json=body, params=_query(route))


def test_every_route_is_on_the_map():
    missing = sorted(set(ROUTES) - set(DECLARED))
    gone = sorted(set(DECLARED) - set(ROUTES))
    assert not missing, f"Routes à inscrire dans tests/route_rights.py, sous leur niveau : {missing}"
    assert not gone, f"Routes disparues, à retirer de tests/route_rights.py : {gone}"


def test_each_route_asks_for_its_level():
    gaps = []
    for route, found_route in ROUTES.items():
        found = route_level(found_route.path, found_route.endpoint)
        if route in DECLARED and DECLARED[route] != found:
            gaps.append(f"{route} : la carte dit « {DECLARED[route]} », le code demande « {found} »")
    assert not gaps, "\n".join(gaps)


def _refusals(level):
    """Les essais à faire pour ce niveau : [(identité, réponse attendue)]."""
    tokens = level.split()
    tried = []
    if tokens[0].startswith("tool:"):
        tried.append(("tool_closed", 403))
        tokens = tokens[1:] or ["admin"]
    if tokens[0] in BELOW:
        tried.append(BELOW[tokens[0]])
    return tried


@pytest.mark.parametrize("route", sorted(DECLARED), ids=lambda route: route)
def test_below_its_level_is_refused(route, client, wifi, identities, monkeypatch):
    level = DECLARED[route]
    tries = _refusals(level)
    if not tries:
        pytest.skip(f"ouvert à tous ({level})")
    _every_tool_on(monkeypatch)
    for who, expected in tries:
        closed = _EveryToolClosed if who == "tool_closed" else dict
        monkeypatch.setattr(tool_access, "_read", closed)
        space_open = who != "admin_closed_space"
        monkeypatch.setattr(accounts, "admin_space_open", lambda opened=space_open: opened)
        token = identities["admin+"] if who == "tool_closed" else identities.get(who)
        answer = _call(wifi if who == "wifi_guest" else client, route, token)
        message = f"{route} ({level}) appelé par « {who} » : {answer.status_code} {answer.text[:200]}"
        assert answer.status_code == expected, message


def test_the_wifi_door_opens_only_guest_routes():
    """Sur le Wi-Fi, seules les routes des invités répondent ; le reste de l'API y est indisponible (404)."""
    guest_routes = set(RIGHTS["guest"]) | {"GET /api/guest/status", "POST /api/guest/enter"}
    allowed = guest_routes | {"GET /api/me", "GET /api/{rest:path}", "POST /api/{rest:path}"}
    door = {f"{method} {path}" for method, path, _ in api_routes(guest_door.app) if path.startswith("/api/")}
    assert door <= allowed, f"Routes ouvertes sur le Wi-Fi sans être des routes d'invités : {sorted(door - allowed)}"
