"""Recherche partout (⌘K) : les papiers, le stock et les machines de l'atelier, les films et séries, en une
seule demande. Chaque outil garde ses propres règles : s'il n'est pas ajouté, ou si ce compte n'y a pas accès,
il ne répond simplement pas. Les fichiers ont leur propre recherche (/api/search), lancée à côté par l'écran.

Routes :
  GET /api/find?q=…   find (admin) : {groups: [{id, title, items: [{title, detail, href}]}]}

Sommaire :
  LIMIT, find
  interne : _words, _matches, _papers, _stock, _machines, _videos
"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request

from routes import papers as papers_routes
from routes import video_library as video_routes
from routes import workshop as workshop_routes
from security import guard
from services import papers, papers_access, papers_match, video_library, workshop, workshop_stock

router = APIRouter()
LIMIT = 5  # résultats par groupe


def _words(query):
    return papers_match.plain(query).split()


def _matches(words, *texts):
    text = papers_match.plain(" ".join(str(part or "") for part in texts))
    return all(word in text for word in words)


def _papers(query, request):
    papers_routes._ready(request)
    found = papers.overview(query, {}, papers_access.who(request))["documents"][:LIMIT]
    return {
        "id": "papers",
        "title": "Papiers",
        "items": [
            {"title": doc["title"], "detail": doc.get("date") or "", "href": f"#/papiers?doc={doc['id']}"}
            for doc in found
        ],
    }


def _stock(query, request):
    workshop_routes._ready(request)
    words = _words(query)
    items = [
        item
        for item in workshop_stock.overview()["items"]
        if _matches(words, item.get("name"), item.get("asset"), item.get("brand"), item.get("model"))
    ]
    return {
        "id": "stock",
        "title": "Stock de l'atelier",
        "items": [
            {"title": item["name"], "detail": item.get("asset") or "", "href": f"#/atelier?article={item['id']}"}
            for item in items[:LIMIT]
        ],
    }


def _machines(query, request):
    workshop_routes._ready(request)
    words = _words(query)
    machines = [m for m in workshop.machines() if _matches(words, m.get("name"), m.get("model"))]
    return {
        "id": "machines",
        "title": "Machines",
        "items": [
            {"title": m["name"], "detail": m.get("model") or "", "href": f"#/atelier?machine={m['id']}"}
            for m in machines[:LIMIT]
        ],
    }


def _videos(query, request):
    video_routes._ready(request)
    words = _words(query)
    data = video_library.overview(request.state.name)
    found = [
        {"title": movie["name"], "detail": str(movie.get("year") or ""), "href": f"#/videotheque?film={movie['id']}"}
        for movie in data["movies"]
        if _matches(words, movie["name"], movie.get("directors"), movie.get("cast"))
    ]
    found += [
        {"title": show["name"], "detail": "Série", "href": f"#/videotheque?serie={quote(show['name'])}"}
        for show in data["shows"]
        if _matches(words, show["name"], show.get("directors"), show.get("cast"))
    ]
    return {"id": "videos", "title": "Vidéothèque", "items": found[:LIMIT]}


@router.get("/api/find")
def find(request: Request, q: str = ""):
    guard.require_admin(request)
    query = q.strip()[:100]
    if len(query) < 2:
        return {"groups": []}
    groups = []
    for builder in (_papers, _machines, _stock, _videos):
        try:
            group = builder(query, request)
        except HTTPException:
            continue  # outil absent, verrouillé, ou pas d'accès pour ce compte
        if group["items"]:
            groups.append(group)
    return {"groups": groups}
