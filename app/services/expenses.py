"""Notes de frais (onglet de Papiers) : « je donne la facture, Jabba remplit la fiche ».

Chaque compte a sa fiche en cours (le brouillon), ses réglages et son historique. Une facture vient de
Papiers (déposée depuis l'onglet, ou choisie parmi les documents) : son texte est lu (services/papers_ocr.py)
et compris (services/expense_reader.py) ; vendeur, numéro, date, articles, HT et TVA arrivent tout seuls,
modifiables avant de générer. Le nom d'un vendeur corrigé est retenu pour la fois suivante.
« Générer » fait la fiche au style du modèle (services/expense_pdf.py), avec, si on le veut, les frais
kilométriques et le total à rembourser (services/expense_mileage.py), puis les factures à la suite ; le
PDF est rangé dans Papiers, numéroté, et le brouillon repart à zéro.

Fichier : notes-de-frais.json ({comptes: {login: {settings, draft, history, counter}}}) ; notes-de-frais/ :
la version PDF des factures en photo, tant que Papiers ne l'a pas encore faite.

Sommaire :
  SETTINGS                     : les réglages et leur valeur de base
  state(login)                 : réglages, brouillon (avec ses totaux) et historique
  save_settings(login, values) : nom, gérant, objet par défaut, véhicule, calcul des km
  add_invoice(login, paper_id) : lit la facture et l'ajoute au brouillon
  add_upload(login, path, name, who) : un fichier déposé : dans Papiers (ou celui qui y est déjà), puis add_invoice
  read_card(login, path, name, kind, who) : carte grise ou pièce d'identité : dans Papiers, puis lue (card_reader)
  edit_draft(login, values)    : période, objet, factures corrigées (vendeur, numéro, date, articles)
  remove_invoice(login, id)    : retire une facture du brouillon (elle reste dans Papiers)
  generate(login, who, with_mileage) : le PDF, rangé dans Papiers ; {document, number}
  interne : _read, _write, _account, _period, _clean_line, _clean_invoice, _totals, _vendor_name, _text, _store,
            _attachment, _sheet, _render
"""

import datetime
import hashlib
import os
import re
import shutil
import threading
import time

from services import card_reader, expense_pdf, expense_reader, json_files, papers, papers_access, papers_ocr, workshop

DATA_DIR = os.environ.get("JABBA_DATA", "/data")
STATE_FILE = os.path.join(DATA_DIR, "notes-de-frais.json")
CACHE_DIR = os.path.join(DATA_DIR, "notes-de-frais")
MONTHS = ("Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre",
          "Novembre", "Décembre")  # fmt: skip
SETTINGS = {
    "name": "",
    "manager": "",
    "object": "Achats fournitures",
    "vehicle": "",
    "plate": "",
    "power": 5,
    "electric": False,
    "mode": "scale",
    "per_km": 0.0,
    "sign": True,
}
MAX_INVOICES = 60
_lock = threading.Lock()


def _read():
    return json_files.load(STATE_FILE, {"accounts": {}})


def _write(data):
    json_files.save(STATE_FILE, data, private=True)


def _account(data, login):
    account = data["accounts"].setdefault(login or "", {})
    account.setdefault("settings", dict(SETTINGS))
    account.setdefault("draft", {"invoices": [], "trips": []})
    account.setdefault("history", [])
    account.setdefault("vendors", {})
    account.setdefault("counter", 0)
    for key, value in SETTINGS.items():
        account["settings"].setdefault(key, value)
    return account


def _period(today=None):
    today = today or datetime.date.today()
    return f"{MONTHS[today.month - 1]} {today.year}"


def _totals(invoices):
    ht = round(sum(line["ht"] for invoice in invoices for line in invoice["lines"]), 2)
    tva = round(sum(line["tva"] for invoice in invoices for line in invoice["lines"]), 2)
    return {"ht": ht, "tva": tva, "ttc": round(ht + tva, 2)}


def state(login):
    from services import expense_mileage  # les kilomètres lisent ce module : import à la demande

    with _lock:
        account = _account(_read(), login)
    draft = account["draft"]
    draft.setdefault("period", _period())
    draft.setdefault("object", account["settings"]["object"])
    return {
        "settings": account["settings"],
        "draft": {**draft, "totals": _totals(draft["invoices"])},
        "mileage": expense_mileage.summary(account),
        "history": account["history"][:50],
        "places": account.get("places", [])[:40],
    }


def save_settings(login, values):
    clean = {}
    for key, default in SETTINGS.items():
        if key not in values:
            continue
        value = values[key]
        if isinstance(default, bool):
            clean[key] = bool(value)
        elif isinstance(default, int):
            clean[key] = max(1, min(int(value or default), 50))
        elif isinstance(default, float):
            clean[key] = max(0.0, min(float(value or 0), 10.0))
        else:
            clean[key] = str(value or "").strip()[:120]
    if clean.get("mode", "scale") not in ("scale", "fixed"):
        raise ValueError("Calcul des kilomètres : « scale » (barème) ou « fixed » (prix au km).")
    with _lock:
        data = _read()
        _account(data, login)["settings"].update(clean)
        _write(data)
    return state(login)


# ---------------------------------------------------------------- les factures
def _vendor_name(account, vendor):
    return account["vendors"].get(vendor.lower(), vendor)


def _text(paper_id):
    """Le texte d'un document de Papiers : celui qu'il a déjà lu, sinon lu tout de suite (et gardé en cache)."""
    document = papers.document(paper_id)
    text, archive = document.get("text") or "", None
    if len(text.strip()) < 20:  # pas encore lu par Papiers : on le lit tout de suite
        found = papers_ocr.read(papers.real_path(paper_id))
        text, archive = found["text"], found.get("archive")
    if archive:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(os.path.join(CACHE_DIR, f"{document['id']}.pdf"), "wb") as file:
            file.write(archive)
    return document, text


def _store(login, path, name, who):
    """Rangé dans Papiers ; s'il y est déjà (même contenu, visible de ce compte), celui-là."""
    with open(path, "rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    twin = next((doc for doc in papers._read()["documents"] if doc.get("sha256") == digest), None)
    if twin and papers_access.can_see(twin, login):
        return twin["id"]
    return papers.add_file(path, name, who)["id"]


def read_card(login, path, name, kind, who=None):
    """Une carte grise (« vehicle ») ou une pièce d'identité (« identity ») : rangée dans Papiers, puis lue.
    Renvoie ce qui a été lu, pour remplir le formulaire (rien n'est enregistré dans les réglages ici)."""
    if kind not in ("vehicle", "identity"):
        raise ValueError("Carte grise (« vehicle ») ou pièce d'identité (« identity »).")
    paper_id = _store(login, path, name, who)
    _, text = _text(paper_id)
    read = card_reader.vehicle(text) if kind == "vehicle" else card_reader.identity(text)
    if not any(value not in ("", None) for value in read.values()):
        raise ValueError(
            "Rien de lisible : reprends la photo bien à plat, nette et sans reflet (elle est dans Papiers)."
        )
    return {"kind": kind, "read": read, "paper": paper_id}


def add_invoice(login, paper_id):
    papers.check_visible([paper_id], login)
    document, text = _text(paper_id)
    read = expense_reader.parse(text)
    with _lock:
        data = _read()
        account = _account(data, login)
        invoices = account["draft"]["invoices"]
        if any(invoice["paper"] == document["id"] for invoice in invoices):
            raise ValueError("Cette facture est déjà sur la fiche.")
        if len(invoices) >= MAX_INVOICES:
            raise ValueError(f"{MAX_INVOICES} factures au plus sur une fiche.")
        invoice = {
            "id": workshop._new_id(),
            "paper": document["id"],
            "title": document.get("title", ""),
            "read_vendor": read["vendor"],
            **{key: read[key] for key in ("number", "date", "lines", "total_ttc", "checked")},
            "vendor": _vendor_name(account, read["vendor"]),
        }
        invoices.append(invoice)
        _write(data)
    return invoice


def add_upload(login, path, name, who=None):
    """Un fichier déposé dans l'onglet : rangé dans Papiers (ou, s'il y est déjà, celui-là), puis lu."""
    return add_invoice(login, _store(login, path, name, who))


def _clean_line(line):
    label = str(line.get("label") or "").strip()[:200]
    try:
        ht, tva, rate = (round(float(line.get(key) or 0), 2) for key in ("ht", "tva", "rate"))
    except (TypeError, ValueError):
        raise ValueError("Montant illisible.")
    if not label or abs(ht) > 1_000_000 or abs(tva) > 1_000_000 or not 0 <= rate <= 100:
        raise ValueError("Article incomplet : désignation, HT, taux et TVA.")
    return {"label": label, "qty": max(1, int(line.get("qty") or 1)), "ht": ht, "rate": rate, "tva": tva}


def _clean_invoice(invoice, values):
    if "date" in values:
        invoice["date"] = workshop._date(values["date"]) if values["date"] else ""
    for key in ("vendor", "number"):
        if key in values:
            invoice[key] = str(values[key] or "").strip()[:120]
    if "lines" in values:
        if not isinstance(values["lines"], list) or not 1 <= len(values["lines"]) <= 40:
            raise ValueError("De 1 à 40 articles par facture.")
        invoice["lines"] = [_clean_line(line) for line in values["lines"] if isinstance(line, dict)]
        total = sum(line["ht"] + line["tva"] for line in invoice["lines"])
        invoice["checked"] = abs(total - (invoice.get("total_ttc") or 0)) <= expense_reader.TOLERANCE


def edit_draft(login, values):
    with _lock:
        data = _read()
        account = _account(data, login)
        draft = account["draft"]
        for key in ("period", "object"):
            if key in values:
                draft[key] = str(values[key] or "").strip()[:120]
        for change in values.get("invoices") or []:
            invoice = workshop._find(draft["invoices"], str(change.get("id")), "facture")
            _clean_invoice(invoice, change)
            if "vendor" in change and invoice.get("read_vendor"):  # retenu : la prochaine fois, ce nom-là
                account["vendors"][invoice["read_vendor"].lower()] = invoice["vendor"]
        _write(data)
    return state(login)


def remove_invoice(login, invoice_id):
    with _lock:
        data = _read()
        draft = _account(data, login)["draft"]
        workshop._find(draft["invoices"], invoice_id, "facture")
        draft["invoices"] = [invoice for invoice in draft["invoices"] if invoice["id"] != invoice_id]
        _write(data)
    return state(login)


# ---------------------------------------------------------------- générer
def _attachment(paper_id):
    """La facture à joindre : son PDF, ou la version PDF d'une photo (celle de Papiers, sinon la nôtre)."""
    source = papers.real_path(paper_id)
    if source.lower().endswith(".pdf"):
        return source
    for candidate in (lambda: papers.archive_path(paper_id), lambda: os.path.join(CACHE_DIR, f"{paper_id}.pdf")):
        try:
            path = candidate()
        except KeyError:
            continue
        if os.path.isfile(path):
            return path
    return None


def _sheet(account, today):
    settings, draft = account["settings"], account["draft"]
    signature = None
    if settings.get("sign"):
        from services import papers_sign

        signature = papers_sign.read_signature(account.get("login", ""))
    return {
        "name": settings["name"],
        "manager": settings["manager"],
        "period": draft.get("period") or _period(today),
        "object": draft.get("object") or settings["object"],
        "date": today.strftime("%d/%m/%Y"),
        "signature": signature,
        "invoices": [invoice for invoice in draft["invoices"] if invoice["lines"]],
    }


def _render(account, with_mileage, folder, today):
    from services import expense_mileage

    sheet = _sheet(account, today)
    trips = account["draft"].get("trips") or []
    if with_mileage and trips and sheet["invoices"]:
        body = expense_pdf.both(sheet, expense_mileage.sheet(account, sheet))
    elif with_mileage and trips:
        body = expense_pdf.mileage(expense_mileage.sheet(account, sheet))
    elif sheet["invoices"]:
        body = expense_pdf.purchases(sheet)
    else:
        raise ValueError("La fiche est vide : ajoute une facture (ou un trajet).")
    fiche = os.path.join(folder, "fiche.pdf")
    with open(fiche, "wb") as file:
        file.write(body)
    parts = [fiche]
    for index, invoice in enumerate(sheet["invoices"]):
        source = _attachment(invoice["paper"])
        if source:
            copy = os.path.join(folder, f"facture-{index:03d}.pdf")
            shutil.copyfile(source, copy)
            parts.append(copy)
    if len(parts) == 1:
        return fiche
    merged = os.path.join(folder, "note.pdf")
    papers_ocr._run(["pdfunite", *parts, merged], data=b"")
    return merged


def generate(login, who=None, with_mileage=True):
    from services import expense_mileage, papers_pdf

    today = datetime.date.today()
    with _lock:
        data = _read()
        account = _account(data, login)
        account["login"] = login
        number = f"NDF-{today.year}-{account['counter'] + 1:03d}"
        with papers_pdf._work() as folder:
            path = _render(account, with_mileage, folder, today)
            title = f"Note de frais {number} – {account['draft'].get('period') or _period(today)}"
            document = papers.add_file(path, re.sub(r"[/\\]", "-", title) + ".pdf", who, {"title": title})
        totals = _totals(account["draft"]["invoices"])
        mileage = expense_mileage.summary(account) if with_mileage else {"km": 0, "total": 0}
        account["counter"] += 1
        account["history"].insert(0, {
            "number": number, "t": int(time.time()), "period": account["draft"].get("period") or _period(today),
            "total": round(totals["ttc"] + mileage["total"], 2), "document": document["id"],
            "km": mileage["km"], "year": today.year,
        })  # fmt: skip
        account["draft"] = {"invoices": [], "trips": [] if with_mileage else account["draft"].get("trips", [])}
        account.pop("login", None)
        _write(data)
    return {"document": document["id"], "number": number}
