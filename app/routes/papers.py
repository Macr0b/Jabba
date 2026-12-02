"""API des Papiers : déposer, lire, ranger et retrouver ses documents.

Sommaire :
  GET    /api/papers?q=&correspondent=&type=&tag=&inbox=  paper_list
  PUT    /api/papers/root                                 choose_root ({path} : le dossier des papiers)
  POST   /api/papers/upload                               upload (un ou plusieurs fichiers, champ « files »)
  GET    /api/papers/{id}                                 paper (avec son texte)
  PATCH  /api/papers/{id}                                 edit_paper ({title, date, correspondent, type, tags, note, inbox})
  DELETE /api/papers/{id}                                 remove_paper (à la corbeille)
  POST   /api/papers/{id}/reprocess                       reprocess (relire le texte)
  GET    /api/papers/{id}/file                            original (à ouvrir dans le navigateur)
  GET    /api/papers/{id}/thumb                           thumb (aperçu de la première page)
  GET    /api/papers/mail                                 mail_accounts (les boîtes relevées, sans mot de passe)
  POST   /api/papers/mail                                 add_mail ({server, user, password, folder, sender, subject, after, move_to, tag})
  PATCH  /api/papers/mail/{id}                            edit_mail
  DELETE /api/papers/mail/{id}                            remove_mail
  POST   /api/papers/mail/{id}/check                      check_mail (relever tout de suite)
  POST   /api/papers/scan                                 scan_pages ({pages: [{image, corners, rotate, filter}], title})
  POST   /api/papers/import-paperless                     import_paperless (reprendre tout Paperless)
  GET    /api/papers/import-paperless                     import_progress
  POST   /api/papers/merge                                merge_papers ({ids, title} : un nouveau document)
  POST   /api/papers/{id}/split                           split_paper ({ranges : « 1-2, 3 »})
  POST   /api/papers/{id}/rotate                          rotate_paper ({angle : 90/180/270, pages : « 2, 4-5 » ou vide})
  POST   /api/papers/lists/{kind}                         add_entry (expéditeurs, types, étiquettes, champs, règles, vues)
  PATCH  /api/papers/lists/{kind}/{id}                    edit_entry
  DELETE /api/papers/lists/{kind}/{id}                    remove_entry
  interne : _ready, _run, _body
"""

import asyncio
import os
import tempfile
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.datastructures import UploadFile

from security import tool_access
from services import (
    activity_log,
    papers,
    papers_import,
    papers_mail,
    papers_pdf,
    papers_scan,
    safe_files,
    tool_credentials,
)

router = APIRouter()
TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".tif": "image/tiff", ".tiff": "image/tiff"}  # fmt: skip


def _ready(request):
    tool_access.require(request, "papiers")
    if not papers.is_enabled():
        raise HTTPException(404, "Les papiers ne sont pas activés (Établi).")


def _run(action, *args):
    try:
        return action(*args)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except KeyError as error:
        raise HTTPException(404, f"Introuvable : {error.args[0]}.")


async def _body(request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête illisible.")
    return body


@router.get("/api/papers")
def paper_list(
    request: Request, q: str = "", correspondent: str = "", type: str = "", tag: str = "", inbox: bool = False
):
    _ready(request)
    filters = {"correspondent": correspondent, "type": type, "tag": tag, "inbox": inbox}
    data = papers.overview(q, {key: value for key, value in filters.items() if value})
    # Paperless installé (Jabba a ses identifiants) : le bouton « Reprendre tout Paperless » apparaît.
    return {
        **data,
        "paperless": tool_credentials.read("paperless") is not None,
        "import": papers_import.progress(),
        "mail": papers_mail.accounts(),
    }


@router.put("/api/papers/root")
async def choose_root(request: Request):
    _ready(request)
    return {"root": _run(papers.set_root, (await _body(request)).get("path"))}


@router.post("/api/papers/upload")
async def upload(request: Request):
    _ready(request)
    form = await request.form()
    added, refused = [], []
    for item in form.getlist("files"):
        if not isinstance(item, UploadFile) or not item.filename:
            continue
        name = os.path.basename(item.filename.replace("\\", "/"))
        handle, temporary = tempfile.mkstemp(dir=papers.DATA_DIR, prefix=".papier-")
        try:
            with os.fdopen(handle, "wb") as output:
                while chunk := await item.read(safe_files.CHUNK_SIZE):
                    output.write(chunk)
            added.append(papers.add_file(temporary, name, request.state.name)["id"])
        except ValueError as error:
            refused.append(str(error))
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
    if added:
        activity_log.record(
            "file",
            f"{len(added)} papier{'s' if len(added) > 1 else ''} déposé{'s' if len(added) > 1 else ''}",
            request.state.name,
        )
    return {"added": added, "refused": refused}


@router.get("/api/papers/mail")
def mail_accounts(request: Request):
    _ready(request)
    return papers_mail.accounts()


@router.post("/api/papers/mail")
async def add_mail(request: Request):
    _ready(request)
    return _run(papers_mail.save_account, await _body(request))


@router.patch("/api/papers/mail/{account_id}")
async def edit_mail(account_id: str, request: Request):
    _ready(request)
    return _run(papers_mail.save_account, await _body(request), account_id)


@router.delete("/api/papers/mail/{account_id}")
def remove_mail(account_id: str, request: Request):
    _ready(request)
    _run(papers_mail.delete_account, account_id)
    return {"ok": True}


@router.post("/api/papers/mail/{account_id}/check")
def check_mail(account_id: str, request: Request):
    _ready(request)  # route « def » : la connexion se fait hors de la boucle du serveur
    return {"imported": _run(papers_mail.check_account, account_id)}


@router.post("/api/papers/scan")
async def scan_pages(request: Request):
    _ready(request)
    body = await _body(request)
    document = await asyncio.to_thread(
        _run, papers_scan.scan, body.get("pages"), request.state.name, str(body.get("title") or "")
    )
    return document


@router.post("/api/papers/import-paperless")
def import_paperless(request: Request):
    _ready(request)
    return _run(papers_import.start, request.state.name)


@router.get("/api/papers/import-paperless")
def import_progress(request: Request):
    _ready(request)
    return papers_import.progress()


@router.get("/api/papers/{document_id}")
def paper(document_id: str, request: Request):
    _ready(request)
    return _run(papers.document, document_id)


@router.patch("/api/papers/{document_id}")
async def edit_paper(document_id: str, request: Request):
    _ready(request)
    return _run(papers.update, document_id, await _body(request))


@router.delete("/api/papers/{document_id}")
def remove_paper(document_id: str, request: Request):
    _ready(request)
    _run(papers.delete, document_id)
    return {"ok": True}


@router.post("/api/papers/{document_id}/reprocess")
def reprocess(document_id: str, request: Request):
    _ready(request)
    _run(papers.reprocess, document_id)
    return {"ok": True}


@router.get("/api/papers/{document_id}/file")
def original(document_id: str, request: Request, cherchable: bool = False):
    _ready(request)
    path = _run(papers.archive_path if cherchable else papers.real_path, document_id)
    name = os.path.basename(path)
    headers = {
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox",
    }
    return FileResponse(
        path, media_type=TYPES.get(os.path.splitext(name)[1].lower(), "application/octet-stream"), headers=headers
    )


@router.get("/api/papers/{document_id}/thumb")
def thumb(document_id: str, request: Request):
    _ready(request)
    return FileResponse(_run(papers.thumbnail_path, document_id), media_type="image/jpeg")


@router.post("/api/papers/merge")
async def merge_papers(request: Request):
    _ready(request)
    body = await _body(request)
    return await asyncio.to_thread(
        _run, papers_pdf.merge, body.get("ids"), str(body.get("title") or ""), request.state.name
    )


@router.post("/api/papers/{document_id}/rotate")
async def rotate_paper(document_id: str, request: Request):
    _ready(request)
    body = await _body(request)
    return await asyncio.to_thread(_run, papers_pdf.rotate, document_id, body.get("angle"), body.get("pages") or "")


@router.post("/api/papers/{document_id}/split")
async def split_paper(document_id: str, request: Request):
    _ready(request)
    body = await _body(request)
    return await asyncio.to_thread(_run, papers_pdf.split, document_id, body.get("ranges"), request.state.name)


@router.post("/api/papers/lists/{kind}")
async def add_entry(kind: str, request: Request):
    _ready(request)
    return _run(papers.add_entity, kind, await _body(request))


@router.patch("/api/papers/lists/{kind}/{entry_id}")
async def edit_entry(kind: str, entry_id: str, request: Request):
    _ready(request)
    return _run(papers.update_entity, kind, entry_id, await _body(request))


@router.delete("/api/papers/lists/{kind}/{entry_id}")
def remove_entry(kind: str, entry_id: str, request: Request):
    _ready(request)
    _run(papers.delete_entity, kind, entry_id)
    return {"ok": True}
