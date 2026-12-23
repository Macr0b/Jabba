"""Lit dans le code qui a le droit d'appeler chaque route de l'API (pour tests/test_route_rights.py).

Le niveau d'une route se lit dans sa fonction : les gardes qu'elle appelle (guard.require_admin, tool_access.require…),
y compris dans les petites fonctions des routes qu'elle appelle (_ready…). Une garde sous un « if » ne compte que
parfois : elle est notée avec un « ? » devant. Sans garde, c'est le contrôle commun (security/guard.py) qui
décide : public pour les adresses ouvertes, sinon une session admin (tous les comptes sont au moins admin).

Les niveaux :
  public            sans connexion (pages, connexion, invitation)
  guest             un invité du Wi-Fi, avec son jeton
  admin             n'importe quel compte connecté
  admin+            un compte connecté qui a tapé son mot de passe il y a moins de 10 minutes
  super / super+    un super admin (+ : mot de passe récent)
  server            le compte du serveur lui-même
  space             l'espace Utilisateurs (tous les admins, ou le super admin seul selon le réglage)
  tool:<outil>      un compte qui a accès à cet outil (tool:* : l'outil de l'adresse)

Sommaire :
  api_routes(app)        : toutes les routes de l'appli, [(méthode, chemin, route)]
  route_level(path, fn)  : le niveau lu dans le code, ex. « super+ » ou « tool:photos super »
  interne : _flat, _guards, _helper, _token, _admin_token, _literal
"""

import ast
import inspect
import sys
import textwrap

from fastapi.routing import APIRoute

from security import guard

GUARDS = {"require_admin", "require_super_admin", "require_server_account", "require_admin_space", "require_guest"}


def _flat(routes):
    """Les routes, y compris celles des routeurs inclus (les versions récentes de l'outil web les emballent)."""
    for route in routes:
        if hasattr(route, "original_router"):
            yield from _flat(route.original_router.routes)
        else:
            yield route


def api_routes(app):
    found = []
    for route in _flat(app.routes):
        if isinstance(route, APIRoute):
            for method in sorted(route.methods):
                found.append((method, route.path, route))
    return found


def _literal(node):
    """La valeur d'un argument écrit en clair (True, "super"…), sinon None (une variable : ça dépend)."""
    return node.value if isinstance(node, ast.Constant) else None


def _admin_token(call, rank):
    """guard.require_admin(request, "super", strong=True) → « super+ » ; un mot de passe qui dépend : « +? »."""
    keywords = {keyword.arg: keyword.value for keyword in call.keywords}
    if len(call.args) > 1:
        keywords.setdefault("rank", call.args[1])
    if "rank" in keywords:
        rank = _literal(keywords["rank"]) or "admin/super"
    strong = keywords.get("strong")
    if strong is None or _literal(strong) is False:
        return rank
    return rank + ("+" if _literal(strong) is True else "+?")


def _token(call):
    """Le niveau demandé par un appel de garde."""
    name = call.func.attr if isinstance(call.func, ast.Attribute) else call.func.id
    if name == "require_admin":
        return _admin_token(call, "admin")
    if name == "require_super_admin":
        return _admin_token(call, "super")
    if name == "require":
        tool = _literal(call.args[1]) if len(call.args) > 1 else None
        return f"tool:{tool or '*'}"
    return {"require_server_account": "server", "require_admin_space": "space", "require_guest": "guest"}[name]


def _helper(call, module):
    """La fonction d'un module de routes appelée ici (_ready…), pour y chercher ses gardes."""
    if not isinstance(call.func, ast.Name):
        return None
    function = getattr(module, call.func.id, None)
    if inspect.isfunction(function) and function.__module__.startswith(("routes", "main")):
        return function
    return None


def _guards(function, seen, conditional=False):
    """Les gardes appelées par cette fonction, dans l'ordre : [(niveau, sous condition ?)]."""
    module = sys.modules[function.__module__]
    tree = ast.parse(textwrap.dedent(inspect.getsource(function))).body[0]
    found = []

    def visit(node, inside):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            branch = inside or isinstance(node, (ast.If, ast.For, ast.While, ast.Try, ast.IfExp, ast.BoolOp))
            if isinstance(child, ast.Call):
                name = child.func.attr if isinstance(child.func, ast.Attribute) else getattr(child.func, "id", "")
                is_tool = name == "require" and ast.unparse(child.func).startswith("tool_access")
                helper = _helper(child, module)
                if name in GUARDS or is_tool:
                    found.append((_token(child), branch))
                elif helper and helper not in seen:
                    seen.add(helper)
                    found.extend((level, branch or sub) for level, sub in _guards(helper, seen))
            visit(child, branch)

    visit(tree, conditional)
    return found


def route_level(path, function):
    """Le niveau de la route : ses gardes sûres, puis celles sous condition (« ? »), sans doublon."""
    if not path.startswith("/api/") or guard.is_public(path):
        base = ["public"]
    else:
        base = ["admin"]
    sure, maybe = [], []
    for level, conditional in _guards(function, {function}):
        target = maybe if conditional else sure
        if level not in target:
            target.append(level)
    sure = [level for level in sure if level != "admin"] or base
    if "guest" in sure:
        sure = ["guest"]
    return " ".join(sure + ["?" + level for level in maybe if level not in sure and level != "admin"])
