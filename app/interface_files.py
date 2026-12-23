"""Fichiers de l'interface (JS, CSS, images), pour l'appli et pour la porte des invités.

Après une mise à jour de Jabba, le navigateur ne doit garder aucun ancien module JS ni CSS ; entre deux
mises à jour, il ne doit pas les redemander à chaque ouverture (plus de 200 allers-retours, lents en 4G).

Sommaire :
  InterfaceFiles : comme StaticFiles, et qui accepte un préfixe de version : /static/v0.14.1/js/… sert
                   /static/js/…. Sous le préfixe de la version qui tourne, le fichier est gardé un an sans
                   être redemandé (« immutable ») : une nouvelle version change les adresses. Sans préfixe,
                   ou avec celui d'une autre version : « no-cache » (revérifié à chaque fois).
  Compressed     : (intergiciel) l'interface (pages, JS, CSS, JSON, SVG) envoyée compressée ; jamais les
                   fichiers et les vidéos de l'API (déjà compressés, ou lus par morceaux)
  index_page     : la page d'accueil, dont les liens JS et CSS portent la version de Jabba. Les
                   imports relatifs entre modules en héritent : une nouvelle version = de nouvelles
                   adresses, que le navigateur ne peut pas confondre avec les anciennes.
  APPS           : les outils de Jabba qui s'installent comme une appli à part (Papiers, Vidéothèque, Courses…)
  NOT_AS_APP     : ceux qui ne s'installent pas à part, avec la raison
  app_page(name) : la même page, présentée comme cet outil (nom, icône, écran d'ouverture) : c'est elle
                   qu'on ajoute à l'écran d'accueil du téléphone ; elle s'ouvre direct sur l'outil
  app_manifest(name) : le manifeste de cette appli (nom, icône, adresse d'ouverture)
"""

import os
import re

from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from version import VERSION

VERSION_SEGMENT = re.compile(r"v[0-9][0-9A-Za-z.-]{0,30}")
KEEP = "public, max-age=31536000, immutable"
COMPRESSIBLE = (".js", ".css", ".html", ".json", ".svg", ".webmanifest", ".txt")
_PAGES = {}


class InterfaceFiles(StaticFiles):
    def get_path(self, scope):
        path = super().get_path(scope)
        first, _, rest = path.partition(os.sep)
        if rest and VERSION_SEGMENT.fullmatch(first):
            return rest
        return path

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        first = super().get_path(scope).partition(os.sep)[0]
        response.headers["Cache-Control"] = KEEP if first == f"v{VERSION}" else "no-cache"
        return response


class Compressed:
    """Compresse l'interface (environ 4 fois moins à envoyer), pas l'API : ses fichiers et vidéos se lisent par
    morceaux et sont déjà compressés pour la plupart."""

    def __init__(self, app):
        self.app = app
        self.squeezed = GZipMiddleware(app, minimum_size=1024)

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "") if scope["type"] == "http" else ""
        last = path.rsplit("/", 1)[-1]
        interface = not path.startswith("/api/") and (path.endswith(COMPRESSIBLE) or "." not in last)
        await (self.squeezed if interface else self.app)(scope, receive, send)


def index_page(static_dir):
    """index.html, avec la version dans les adresses des scripts et des feuilles de style."""
    if static_dir not in _PAGES:
        with open(os.path.join(static_dir, "index.html"), encoding="utf-8") as file:
            html = file.read()
        for folder in ("js", "css"):
            html = html.replace(f'"/static/{folder}/', f'"/static/v{VERSION}/{folder}/')
        _PAGES[static_dir] = html
    return HTMLResponse(_PAGES[static_dir], headers={"Cache-Control": "no-cache"})


# Comme une appli de scanner : une icône sur le téléphone qui ouvre l'outil directement (Papiers : sur la
# numérisation). Même Jabba, même connexion ; seuls le nom, l'icône et l'écran d'ouverture changent.
# Un nouvel outil intégré doit être rangé ici ou dans NOT_AS_APP (test_every_tool_decided_as_app) ; ses icônes
# se fabriquent avec tests/outils/app_icons.py (test_app_icons vérifie qu'elles sont là).
APPS = {
    "papiers": {"name": "Papiers", "start": "#/papiers?numeriser", "color": "#0B1514"},
    "videotheque": {"name": "Vidéothèque", "start": "#/videotheque", "color": "#0B1514"},
    "courses": {"name": "Courses", "start": "#/courses", "color": "#0B1514"},
    "taches": {"name": "Tâches", "start": "#/taches", "color": "#0B1514"},
    "atelier": {"name": "Atelier", "start": "#/atelier", "color": "#0B1514"},
    "photos": {"name": "Photos", "start": "#/photos?trier", "color": "#0B1514"},
}
# Outils qu'on ne gagne rien à avoir en icône à part, et pourquoi.
NOT_AS_APP = {
    "veille": "elle travaille seule et prévient par notification : on ne l'ouvre presque jamais",
}


def app_page(static_dir, name):
    """La page de l'appli `name` ; installée sur l'écran d'accueil, elle s'ouvre sur l'outil."""
    item = APPS[name]
    html = index_page(static_dir).body.decode()
    html = html.replace('href="/static/manifest.webmanifest"', f'href="/appli/{name}/manifest.webmanifest"')
    html = html.replace('href="/static/icone-180.png"', f'href="/static/icone-{name}-180.png"')
    html = html.replace('content="Jabba" />', f'content="{item["name"]}" />', 1)  # nom sous l'icône (téléphone)
    html = html.replace("<title>Jabba</title>", f"<title>{item['name']}</title>")
    # Ouverte directement à /appli/papiers (pour l'installer), la page montre l'outil tout de suite
    # (core/router.js lit cette balise quand l'adresse n'a pas d'écran).
    html = html.replace("<head>", f'<head>\n    <meta name="jabba-start" content="{item["start"][2:]}" />', 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


def app_manifest(name):
    item = APPS[name]
    icons = [
        {"src": f"/static/icone-{name}-{size}.png", "sizes": f"{size}x{size}", "type": "image/png"}
        for size in (192, 512)
    ]
    icons.append({**icons[-1], "purpose": "maskable"})
    manifest = {
        "id": f"/appli/{name}",
        "name": item["name"],
        "short_name": item["name"],
        "lang": "fr",
        "start_url": f"/appli/{name}{item['start']}",
        "scope": "/",
        "display": "standalone",
        "background_color": item["color"],
        "theme_color": item["color"],
        "icons": icons,
    }
    return JSONResponse(manifest, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})
