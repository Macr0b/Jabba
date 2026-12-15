"""API des Notes de frais et des Frais kilométriques (onglets de Papiers, mêmes droits que Papiers).

Sommaire :
  GET    /api/expenses                     expense_state (réglages, brouillon, trajets, historique)
  PUT    /api/expenses/settings            expense_settings ({name, manager, object, vehicle, plate, power, electric, mode, per_km, sign})
  POST   /api/expenses/invoices            add_from_papers ({paper} : une facture déjà dans Papiers)
  POST   /api/expenses/upload              add_upload (champ « file » : rangé dans Papiers, puis lu)
  POST   /api/expenses/card                read_card (« file » et « kind » : carte grise ou pièce d'identité, lue)
  PATCH  /api/expenses/draft               edit_draft ({period, object, invoices: [{id, vendor, number, date, lines}]})
  DELETE /api/expenses/invoices/{id}       remove_invoice (elle reste dans Papiers)
  POST   /api/expenses/trips               add_trip ({date, start, end, reason, km (vide : calculée), round_trip})
  DELETE /api/expenses/trips/{id}          remove_trip
  POST   /api/expenses/route               route ({start, end} : la distance par la route)
  POST   /api/expenses/generate            generate ({with_mileage} : le PDF, rangé dans Papiers)
  interne : _received, _ready, _login ; _run, _body (routes/tool_helpers.py)
"""

import os
import tempfile

from fastapi import APIRouter, HTTPException, Request
from starlette.datastructures import UploadFile

from routes.papers import _ready as _papers_ready
from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from services import activity_log, expense_mileage, expenses, papers, papers_access, safe_files

router = APIRouter()


def _ready(request):
    _papers_ready(request)
    if not papers._root_real(papers._read()):
        raise HTTPException(409, "Choisis d'abord le dossier des papiers (onglet Documents).")


def _login(request):
    return papers_access.who(request)


@router.get("/api/expenses")
def expense_state(request: Request):
    _ready(request)
    return expenses.state(_login(request))


@router.put("/api/expenses/settings")
async def expense_settings(request: Request):
    _ready(request)
    return _run(expenses.save_settings, _login(request), await _body(request))


@router.post("/api/expenses/invoices")
async def add_from_papers(request: Request):
    _ready(request)
    return _run(expenses.add_invoice, _login(request), str((await _body(request)).get("paper") or ""))


async def _received(request, run):
    """Le fichier envoyé (champ « file »), écrit à part le temps que `run(chemin, nom, champs)` le range."""
    form = await request.form()
    item = form.get("file")
    if not isinstance(item, UploadFile) or not item.filename:
        raise HTTPException(400, "Aucun fichier.")
    name = os.path.basename(item.filename.replace("\\", "/"))
    handle, temporary = tempfile.mkstemp(dir=papers.DATA_DIR, prefix=".facture-")
    try:
        with os.fdopen(handle, "wb") as output:
            written = 0
            while chunk := await item.read(safe_files.CHUNK_SIZE):
                written += len(chunk)
                if written > papers.MAX_SIZE:
                    raise HTTPException(413, f"« {name} » : 200 Mo au plus.")
                output.write(chunk)
        return run(temporary, name, form)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


@router.post("/api/expenses/upload")
async def add_upload(request: Request):
    _ready(request)
    return await _received(
        request,
        lambda path, name, _: _run(expenses.add_upload, _login(request), path, name, request.state.name),
    )


@router.post("/api/expenses/card")
async def read_card(request: Request):
    _ready(request)
    return await _received(
        request,
        lambda path, name, form: _run(
            expenses.read_card, _login(request), path, name, str(form.get("kind") or ""), request.state.name
        ),
    )


@router.patch("/api/expenses/draft")
async def edit_draft(request: Request):
    _ready(request)
    return _run(expenses.edit_draft, _login(request), await _body(request))


@router.delete("/api/expenses/invoices/{invoice_id}")
def remove_invoice(invoice_id: str, request: Request):
    _ready(request)
    return _run(expenses.remove_invoice, _login(request), invoice_id)


@router.post("/api/expenses/trips")
async def add_trip(request: Request):
    _ready(request)
    return _run(expense_mileage.add_trip, _login(request), await _body(request))


@router.delete("/api/expenses/trips/{trip_id}")
def remove_trip(trip_id: str, request: Request):
    _ready(request)
    return _run(expense_mileage.remove_trip, _login(request), trip_id)


@router.post("/api/expenses/route")
async def route(request: Request):
    _ready(request)
    body = await _body(request)
    return {"km": _run(expense_mileage.route_km, str(body.get("start") or ""), str(body.get("end") or ""))}


@router.post("/api/expenses/generate")
async def generate(request: Request):
    _ready(request)
    body = await _body(request)
    found = _run(expenses.generate, _login(request), request.state.name, bool(body.get("with_mileage", True)))
    activity_log.record("file", f"Note de frais {found['number']} générée", request.state.name)
    return found
