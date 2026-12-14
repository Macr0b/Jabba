"""API de « Remplir et signer » (Papiers) : les pages à remplir, la copie signée, ta signature gardée.

Sommaire :
  GET    /api/papers/signature                 my_signature  ({signature, initials} : les tracés gardés, ou null)
  PUT    /api/papers/signature                 keep_signature ({signature: {ratio, strokes} ou null, mark: « initials » pour le paraphe})
  GET    /api/papers/{id}/pages                pages         ({pages})
  GET    /api/papers/{id}/page/{number}        page          (JPEG)
  GET    /api/papers/{id}/fields               form_fields   (les cases d'un formulaire PDF)
  POST   /api/papers/{id}/sign                 sign          ({items}) : la copie signée, nouveau document
"""

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import Response

from routes.papers import _ready, _seen
from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from services import activity_log, papers_access, papers_forms, papers_sign

router = APIRouter()


@router.get("/api/papers/signature")
def my_signature(request: Request):
    _ready(request)
    login = papers_access.who(request)
    return {
        "signature": papers_sign.read_signature(login),
        "initials": papers_sign.read_signature(login, "initials"),
    }


@router.put("/api/papers/signature")
async def keep_signature(request: Request):
    _ready(request)
    body = await _body(request)
    mark = "initials" if body.get("mark") == "initials" else "signature"
    return {"signature": _run(papers_sign.save_signature, papers_access.who(request), body.get("signature"), mark)}


@router.get("/api/papers/{document_id}/pages")
async def pages(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    return {"pages": await asyncio.to_thread(_run, papers_sign.page_count, document_id)}


@router.get("/api/papers/{document_id}/page/{number}")
async def page(document_id: str, number: int, request: Request):
    _ready(request)
    _seen(request, document_id)
    image = await asyncio.to_thread(_run, papers_sign.page_image, document_id, number)
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


@router.get("/api/papers/{document_id}/fields")
async def form_fields(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    return {"fields": await asyncio.to_thread(_run, papers_forms.fields, document_id)}


@router.post("/api/papers/{document_id}/sign")
async def sign(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    items = (await _body(request)).get("items")
    document = await asyncio.to_thread(_run, papers_sign.stamp, document_id, items, papers_access.who(request))
    if not document.get("visible_to"):  # le journal est lu par tous les admins : rien d'un papier réservé
        activity_log.record("papers", f"Copie signée : {document['title']}")
    return document
