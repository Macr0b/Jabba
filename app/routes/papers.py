"""API des Papiers : déposer, lire, ranger et retrouver ses documents.

Sommaire :
  GET    /api/papers?q=&correspondent=&type=&tag=&inbox=  paper_list
  GET    /api/papers/separator                            separator (la page intercalaire à imprimer)
  GET    /api/papers/export                               export_all (un .zip : fichiers, papiers.csv, papiers.json)
  PUT    /api/papers/template                             choose_template ({template} : où ranger chaque fichier)
  PUT    /api/papers/root                                 choose_root ({path} : le dossier des papiers)
  POST   /api/papers/upload                               upload (un ou plusieurs fichiers, champ « files »)
  GET    /api/papers/{id}                                 paper (avec son texte)
  PATCH  /api/papers/{id}                                 edit_paper ({title, date, correspondent, type, tags, note, inbox})
  DELETE /api/papers/{id}                                 remove_paper (à la corbeille)
  POST   /api/papers/{id}/reprocess                       reprocess (relire le texte)
  GET    /api/papers/{id}/file                            original (à ouvrir dans le navigateur)
  GET    /api/papers/{id}/download?as=light|jpeg            download_as (PDF léger, ou les pages en JPEG)
  GET    /api/papers/{id}/thumb                           thumb (aperçu de la première page)
  GET    /api/papers/mail                                 mail_accounts (les boîtes relevées, sans mot de passe)
  POST   /api/papers/mail                                 add_mail ({server, user, password, folder, sender, subject, after, move_to, tag})
  PATCH  /api/papers/mail/{id}                            edit_mail
  DELETE /api/papers/mail/{id}                            remove_mail
  POST   /api/papers/mail/{id}/check                      check_mail (relever tout de suite)
  POST   /api/papers/scan/preview                         scan_preview ({page}) : la page redressée et filtrée, en JPEG
  POST   /api/papers/scan/pdf-pages                       scan_pdf_pages (un PDF : ses pages en images, à recadrer)
  POST   /api/papers/scan/pdf                             scan_to_device ({pages, title, mode}) : le PDF, gardé nulle part
  POST   /api/papers/scan                                 scan_pages ({pages: [{image, corners, rotate, filter}], title})
  POST   /api/papers/bulk                                 bulk_edit ({ids, action, value} : plusieurs documents d'un coup)
  GET    /api/papers/folders                              folder_tree (les dossiers des papiers, les derniers choisis)
  POST   /api/papers/folders                              new_folder ({parent, name})
  POST   /api/papers/folder                               choose_folder ({ids, folder} : « Ranger dans… »)
  POST   /api/papers/export-to                            export_to ({ids, destination} : une copie dans Fichiers)
  POST   /api/papers/merge                                merge_papers ({ids, title} : un nouveau document)
  POST   /api/papers/{id}/split                           split_paper ({ranges : « 1-2, 3 »})
  POST   /api/papers/{id}/rotate                          rotate_paper ({angle : 90/180/270, pages : « 2, 4-5 » ou vide})
  POST   /api/papers/lists/{kind}                         add_entry (expéditeurs, types, étiquettes, champs, règles, vues)
  PATCH  /api/papers/lists/{kind}/{id}                    edit_entry
  DELETE /api/papers/lists/{kind}/{id}                    remove_entry
  interne : _ready, _seen ; _run, _body (routes/tool_helpers.py)
"""

import asyncio
import os
import tempfile
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask
from starlette.datastructures import UploadFile

from routes.tool_helpers import json_body as _body
from routes.tool_helpers import run as _run
from security import tool_access
from services import (
    activity_log,
    data_lock,
    papers,
    papers_access,
    papers_bulk,
    papers_convert,
    papers_export,
    papers_folders,
    papers_mail,
    papers_paths,
    papers_pdf,
    papers_scan,
    papers_separator,
    safe_files,
)

router = APIRouter()
TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".tif": "image/tiff", ".tiff": "image/tiff"}  # fmt: skip


def _ready(request):
    tool_access.require(request, "papiers")
    if data_lock.locked():
        raise HTTPException(423, "Le disque de données est verrouillé : tape ta phrase sur l'Accueil.")
    if not papers.is_enabled():
        raise HTTPException(404, "Les papiers ne sont pas activés (Établi).")


def _seen(request, *ids):
    """Un document réservé à d'autres (papers_access) : 404, comme s'il n'existait pas."""
    _run(papers.check_visible, list(ids), papers_access.who(request))


@router.get("/api/papers")
def paper_list(
    request: Request, q: str = "", correspondent: str = "", type: str = "", tag: str = "", inbox: bool = False
):
    _ready(request)
    filters = {"correspondent": correspondent, "type": type, "tag": tag, "inbox": inbox}
    data = papers.overview(q, {key: value for key, value in filters.items() if value}, papers_access.who(request))
    return {**data, "mail": papers_mail.accounts()}


# Avant « /api/papers/{id} » : sinon « folders » serait pris pour l'identifiant d'un document.
@router.get("/api/papers/folders")
def folder_tree(request: Request):
    _ready(request)
    return papers_folders.tree()


@router.get("/api/papers/separator")
def separator(request: Request):
    _ready(request)
    headers = {"Content-Disposition": "inline; filename=page-intercalaire.pdf"}
    return Response(papers_separator.separator_pdf(), media_type="application/pdf", headers=headers)


@router.get("/api/papers/export")
async def export_all(request: Request):
    _ready(request)
    output, name = await asyncio.to_thread(papers_export.build, papers_access.who(request))
    activity_log.record("file", f"Papiers exportés ({name})", request.state.name)
    return FileResponse(
        output, filename=name, media_type="application/zip", background=BackgroundTask(os.unlink, output)
    )


@router.put("/api/papers/template")
async def choose_template(request: Request):
    _ready(request)
    template = (await _body(request)).get("template")
    moved = await asyncio.to_thread(_run, papers_paths.set_template, template)
    activity_log.record(
        "file", f"Papiers rangés selon « {papers._read().get('path_template')} » ({moved} déplacés)", request.state.name
    )
    return {"moved": moved}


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
                written = 0
                while chunk := await item.read(safe_files.CHUNK_SIZE):
                    written += len(chunk)
                    if written > papers.MAX_SIZE:  # arrêté tout de suite : le disque ne se remplit pas pour rien
                        raise ValueError(f"« {name} » : 200 Mo au plus.")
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


@router.post("/api/papers/scan/preview")
async def scan_preview(request: Request):
    _ready(request)
    body = await _body(request)
    image = await asyncio.to_thread(_run, papers_scan.preview, body.get("page") or {})
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/api/papers/scan/pdf-pages")
async def scan_pdf_pages(request: Request):
    """Numériser depuis l'ordinateur : un PDF glissé devient des pages à recadrer et filtrer."""
    _ready(request)
    if int(request.headers.get("content-length") or 0) > papers_scan.MAX_PDF + 1024**2:
        raise HTTPException(413, "Un PDF de 50 Mo au plus.")  # refusé avant d'être reçu
    form = await request.form()
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise HTTPException(400, "Envoie un PDF.")
    data = await upload.read(papers_scan.MAX_PDF + 1)
    return {"pages": await asyncio.to_thread(_run, papers_scan.pdf_pages, data)}


@router.post("/api/papers/scan/pdf")
async def scan_to_device(request: Request):
    """« Sur cet appareil » : le PDF part vers le téléphone ou l'ordinateur, le serveur n'en garde rien."""
    _ready(request)
    body = await _body(request)
    pdf, name = await asyncio.to_thread(
        _run, papers_scan.pdf_only, body.get("pages"), str(body.get("title") or ""), body.get("mode") or "pages"
    )
    disposition = "attachment; filename*=UTF-8''" + quote(name)
    return Response(
        pdf, media_type="application/pdf", headers={"Content-Disposition": disposition, "Cache-Control": "no-store"}
    )


@router.post("/api/papers/scan")
async def scan_pages(request: Request):
    _ready(request)
    body = await _body(request)
    document = await asyncio.to_thread(
        _run,
        papers_scan.scan,
        body.get("pages"),
        request.state.name,
        str(body.get("title") or ""),
        body.get("folder"),
        body.get("mode") or "pages",
    )
    return document


@router.get("/api/papers/{document_id}")
def paper(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    return _run(papers.document, document_id)


@router.patch("/api/papers/{document_id}")
async def edit_paper(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    return _run(papers.update, document_id, await _body(request))


@router.delete("/api/papers/{document_id}")
def remove_paper(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    _run(papers.delete, document_id)
    return {"ok": True}


@router.post("/api/papers/{document_id}/reprocess")
def reprocess(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    _run(papers.reprocess, document_id)
    return {"ok": True}


@router.get("/api/papers/{document_id}/file")
def original(document_id: str, request: Request, cherchable: bool = False):
    _ready(request)
    _seen(request, document_id)
    path = _run(papers.archive_path if cherchable else papers.real_path, document_id)
    name = os.path.basename(path)
    media_type = TYPES.get(os.path.splitext(name)[1].lower(), "application/octet-stream")
    # Montré dans la visionneuse de Jabba (un cadre de la même adresse), jamais par un autre site. Un PDF
    # garde la lecture du navigateur (comme dans Fichiers) ; le reste ne peut lancer aucun script.
    headers = {
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "SAMEORIGIN",
        "Content-Security-Policy": "frame-ancestors 'self'"
        if media_type == "application/pdf"
        else "sandbox; frame-ancestors 'self'",
    }
    return FileResponse(path, media_type=media_type, headers=headers)


@router.get("/api/papers/{document_id}/download")
async def download_as(document_id: str, request: Request, kind: str = Query("", alias="as")):
    _ready(request)
    _seen(request, document_id)
    data, name, media_type = await asyncio.to_thread(_run, papers_convert.convert, document_id, kind)
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
    return Response(data, media_type=media_type, headers=headers)


@router.get("/api/papers/{document_id}/thumb")
def thumb(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    return FileResponse(_run(papers.thumbnail_path, document_id), media_type="image/jpeg")


@router.post("/api/papers/bulk")
async def bulk_edit(request: Request):
    _ready(request)
    body = await _body(request)
    _run(papers.check_visible, body.get("ids"), papers_access.who(request))
    count = await asyncio.to_thread(_run, papers_bulk.apply, body.get("ids"), body.get("action"), body.get("value"))
    if body.get("action") == "delete":
        activity_log.record("file", f"{count} papier(s) mis à la corbeille", request.state.name)
    return {"changed": count}


@router.post("/api/papers/folders")
async def new_folder(request: Request):
    _ready(request)
    body = await _body(request)
    return {"folder": _run(papers_folders.create, body.get("parent"), body.get("name"))}


@router.post("/api/papers/folder")
async def choose_folder(request: Request):
    _ready(request)
    body = await _body(request)
    _run(papers.check_visible, body.get("ids"), papers_access.who(request))
    count = await asyncio.to_thread(_run, papers_folders.choose, body.get("ids"), body.get("folder"))
    return {"changed": count}


@router.post("/api/papers/export-to")
async def export_to(request: Request):
    _ready(request)
    body = await _body(request)
    _run(papers.check_visible, body.get("ids"), papers_access.who(request))
    count = await asyncio.to_thread(_run, papers_folders.export_to, body.get("ids"), body.get("destination"))
    activity_log.record(
        "file", f"{count} papier(s) copié(s) vers {str(body.get('destination'))[:200]}", request.state.name
    )
    return {"copied": count}


@router.post("/api/papers/merge")
async def merge_papers(request: Request):
    _ready(request)
    body = await _body(request)
    _run(papers.check_visible, body.get("ids"), papers_access.who(request))
    return await asyncio.to_thread(
        _run, papers_pdf.merge, body.get("ids"), str(body.get("title") or ""), request.state.name
    )


@router.post("/api/papers/{document_id}/rotate")
async def rotate_paper(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
    body = await _body(request)
    return await asyncio.to_thread(_run, papers_pdf.rotate, document_id, body.get("angle"), body.get("pages") or "")


@router.post("/api/papers/{document_id}/split")
async def split_paper(document_id: str, request: Request):
    _ready(request)
    _seen(request, document_id)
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
