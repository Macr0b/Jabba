"""Papiers : où ranger chaque fichier, par modèle (les « chemins de stockage » de Paperless-ngx).

Un modèle comme « {annee}/{expediteur}/{titre} » range chaque document dans le dossier des papiers selon
ce qu'on sait de lui ; le fichier garde son extension, et « (2) » s'ajoute si le nom est déjà pris.
Par défaut « {annee}/{nom} » : l'année du document (sinon celle de son arrivée), puis son nom d'origine.
Le fichier suit quand on corrige le document (titre, date, expéditeur…), et « Ranger tout de nouveau »
applique un nouveau modèle à tous. Les dossiers vidés sont retirés. Jamais en dehors du dossier des
papiers, jamais dans « À classer ».

Sommaire :
  DEFAULT, PLACEHOLDERS
  clean_template(text)                   : le modèle vérifié (ValueError sinon)
  relative(template, document, names)    : les morceaux du chemin, prêts à l'emploi (sans caractère interdit)
  file_away(id)                          : déplace le fichier là où le modèle le veut (renvoie vrai s'il a bougé)
  set_template(text)                     : enregistre le modèle et range tous les documents (renvoie combien ont bougé)
  interne : _clean_part, _values, _free, _remove_empty
"""

import datetime
import os
import re
import shutil

DEFAULT = "{annee}/{nom}"
INBOX = "À classer"  # le dossier qui fait entrer de nouveaux papiers (services/papers.py)
PLACEHOLDERS = ("annee", "mois", "jour", "expediteur", "type", "titre", "numero", "nom")
FORBIDDEN = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')


def clean_template(text):
    template = "/".join(part.strip() for part in str(text or "").replace("\\", "/").split("/") if part.strip())
    if not template:
        return DEFAULT
    if len(template) > 200 or ".." in template:
        raise ValueError("Modèle refusé (200 caractères au plus, sans « .. »).")
    unknown = set(re.findall(r"\{(\w+)\}", template)) - set(PLACEHOLDERS)
    if unknown:
        raise ValueError(
            f"Inconnu dans le modèle : {', '.join(sorted(unknown))}. Possibles : {', '.join(PLACEHOLDERS)}."
        )
    if template.split("/")[0] == INBOX:
        raise ValueError("Pas dans « À classer » : ce dossier sert à faire entrer de nouveaux papiers.")
    if not re.search(r"\{(titre|nom|numero)\}", template.rsplit("/", 1)[-1]):
        raise ValueError("Le nom du fichier (après le dernier « / ») doit contenir {titre}, {nom} ou {numero}.")
    return template


def _clean_part(text):
    """Un morceau de chemin sans caractère interdit, ni point ni espace au bout (Windows, Nextcloud)."""
    cleaned = " ".join(FORBIDDEN.sub("-", text).split()).strip(" .")
    return cleaned[:120] or "Sans nom"


def _values(document, names):
    date = document.get("date") or ""
    year = date[:4] or str(document.get("added_year") or "")
    original = document.get("original") or os.path.splitext(document["name"])[0]
    return {
        "annee": year or "Sans date",
        "mois": date[5:7] or "Sans mois",
        "jour": date[8:10] or "Sans jour",
        "expediteur": names.get(document.get("correspondent")) or "Sans expéditeur",
        "type": names.get(document.get("type")) or "Sans type",
        "titre": document.get("title") or original,
        "numero": f"{document.get('asn', 0):05d}",
        "nom": original,
    }


def relative(template, document, names):
    values = _values(document, names)
    parts = []
    for part in template.split("/"):
        for key, value in values.items():
            part = part.replace("{" + key + "}", value.replace("/", "-"))
        parts.append(_clean_part(part))
    extension = os.path.splitext(document["name"])[1].lower()
    parts[-1] += extension
    return parts


def _free(target, current):
    """Un nom libre : « Facture (2).pdf » si « Facture.pdf » est déjà pris par un autre fichier."""
    base, extension = os.path.splitext(target)
    number = 2
    while os.path.exists(target) and os.path.realpath(target) != os.path.realpath(current):
        target, number = f"{base} ({number}){extension}", number + 1
    return target


def _remove_empty(folder, root, keep):
    while os.path.realpath(folder) != os.path.realpath(root) and folder.startswith(root) and folder != keep:
        try:
            os.rmdir(folder)  # seulement s'il est vide
        except OSError:
            return
        folder = os.path.dirname(folder)


def file_away(document_id):
    from services import disk_browser, papers, workshop  # papers utilise ce module : import ici

    with papers._lock:
        state = papers._read()
        root = papers._root_real(state)
        document = workshop._find(state["documents"], document_id, "document")
        if not root:
            return False
        current = papers.real_path(document_id)
        document.setdefault("original", os.path.splitext(document["name"])[0])
        document.setdefault("added_year", datetime.date.fromtimestamp(document.get("added") or 0).year)
        names = {e["id"]: e["name"] for kind in ("correspondents", "types") for e in state[kind]}
        parts = relative(state.get("path_template") or DEFAULT, document, names)
        target = os.path.normpath(os.path.join(root, *parts))
        if not target.startswith(root + os.sep) or parts[0] == INBOX:
            return False
        target = _free(target, current)
        if os.path.realpath(target) == os.path.realpath(current):
            return False
        folder = os.path.dirname(target)
        if not os.path.isdir(folder):
            os.makedirs(folder)
            disk_browser.finish_upload(folder)
        real_root = os.path.realpath(root)
        if os.path.realpath(folder) != real_root and not os.path.realpath(folder).startswith(real_root + os.sep):
            return False  # un lien qui mène ailleurs : jamais en dehors du dossier des papiers
        shutil.move(current, target)
        document.update(path=papers._virtual(state, target), name=os.path.basename(target))
        papers._write(state)
    _remove_empty(os.path.dirname(current), root, os.path.join(root, INBOX))
    return True


def set_template(text):
    from services import papers

    template = clean_template(text)
    with papers._lock:
        state = papers._read()
        state["path_template"] = template
        papers._write(state)
        ids = [document["id"] for document in state["documents"] if document["status"] != "pending"]
    moved = 0
    for document_id in ids:
        try:
            moved += file_away(document_id)
        except KeyError:
            continue  # fichier disparu
    return moved
