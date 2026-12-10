"""Fichiers de l'interface (JS, CSS, images), pour l'appli et pour la porte des invités.

Après une mise à jour de Jabba, le navigateur ne doit garder aucun ancien module JS ni CSS.

Sommaire :
  InterfaceFiles : comme StaticFiles, avec « no-cache » (revérifié à chaque ouverture, simple 304
                   s'il n'a pas changé), et qui accepte un préfixe de version : /static/v0.14.1/js/…
                   sert /static/js/…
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

from version import VERSION

VERSION_SEGMENT = re.compile(r"v[0-9][0-9A-Za-z.-]{0,30}")
_PAGES = {}


class InterfaceFiles(StaticFiles):
    def get_path(self, scope):
        path = super().get_path(scope)
        first, _, rest = path.partition(os.sep)
        if rest and VERSION_SEGMENT.fullmatch(first):
            return rest
        return path

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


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
}
# Outils qu'on ne gagne rien à avoir en icône à part, et pourquoi.
NOT_AS_APP = {
    "veille": "elle travaille seule et prévient par notification : on ne l'ouvre presque jamais",
    "photos": "pour l'instant elle veille seule sur le dossier ; l'icône à part viendra avec l'écran Trier",
}


def app_page(static_dir, name):
    """La page de l'appli `name` ; installée sur l'écran d'accueil, elle s'ouvre sur l'outil."""
    item = APPS[name]
    html = index_page(static_dir).body.decode()
    html = html.replace('href="/static/manifest.webmanifest"', f'href="/appli/{name}/manifest.webmanifest"')
    html = html.replace('href="/static/icone-180.png"', f'href="/static/icone-{name}-180.png"')
    html = html.replace('content="Jabba" />', f'content="{item["name"]}" />', 1)  # nom sous l'icône (iPhone)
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
