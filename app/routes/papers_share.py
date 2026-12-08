"""API des Papiers : qui voit un document, les documents semblables, les échéances repérées.

Sommaire :
  GET    /api/papers/people                    people       (les comptes qui ont Papiers, pour choisir)
  PUT    /api/papers/{id}/visible              visible      ({visible_to: [logins] | null})
  GET    /api/papers/{id}/similar              similar      (jusqu'à 6 documents semblables)
  GET    /api/papers/{id}/deadlines            deadlines    (les échéances repérées dans le texte)
  POST   /api/papers/{id}/deadlines            deadline     ({kind, date, action: "remind" | "dismiss"})
"""

import asyncio

from fastapi import APIRouter, Request

from routes.papers import _ready, _seen
from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from services import activity_log, papers, papers_access, papers_deadlines, papers_similar

router = APIRouter()


@router.get("/api/papers/people")
def people(request: Request):
    _ready(request)
    return {"people": papers_access.people(papers_access.who(request)), "me": papers_access.who(request)}


@router.put("/api/papers/{document_id}/visible")
async def visible(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    value = (await _body(request)).get("visible_to")
    document = _run(papers.set_visible, document_id, value, papers_access.who(request))
    # Le journal est lu par tous les admins : rien sur un papier réservé (ni titre, ni personnes).
    if not document.get("visible_to"):
        activity_log.record("file", f"Papier « {document['title']} » rouvert à tous", request.state.name)
    else:  # sans titre ni personnes : on sait seulement qu'un papier a été réservé, et par qui
        activity_log.record("file", f"Un papier a été réservé par {papers_access.who(request)}", request.state.name)
    return document


@router.get("/api/papers/{document_id}/similar")
async def similar(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    return {"similar": await asyncio.to_thread(papers_similar.similar, document_id, papers_access.who(request))}


@router.get("/api/papers/{document_id}/deadlines")
async def deadlines(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    return {"deadlines": await asyncio.to_thread(_run, papers_deadlines.pending, document_id)}


@router.post("/api/papers/{document_id}/deadlines")
async def deadline(document_id: str, request: Request):
    """« Me prévenir » (un champ date avec rappel) ou « Ignorer » (ne plus la proposer)."""
    _ready(request)
    _seen(request, document_id)
    body = await _body(request)
    kind, date = str(body.get("kind") or ""), str(body.get("date") or "")
    if body.get("action") == "dismiss":
        _run(papers_deadlines.dismiss, document_id, kind, date)
        return {"ok": True}
    return _run(papers_deadlines.accept, document_id, kind, date)
