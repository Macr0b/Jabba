"""Papiers : règles, champs à toi et vues enregistrées (les « workflows », « champs personnalisés » et
« vues enregistrées » de Paperless-ngx).

Règle : « quand un document arrive (déposé, dossier À classer, courriel, numérisé) et que son nom de
fichier / son texte / l'expéditeur du courriel contient… », alors titre (modèle : {expediteur} {type}
{mois} {annee} {date} {titre}), expéditeur, type, étiquettes, valeurs de champs. Les règles passent après
ce que Jabba devine, dans l'ordre, et ont le dernier mot.
Champ à toi : texte, nombre, montant ou date ; une date peut prévenir N jours avant (une échéance, une
fin de garantie, un contrat à résilier).
Vue enregistrée : une recherche et ses filtres, rappelés d'un toucher en haut de la liste.

Sommaire :
  SOURCES, FIELD_KINDS
  clean_rule(fields) / clean_field(fields) / clean_view(fields)   : vérifiés (ValueError sinon)
  apply(rules, document, text, state)    : ce que les règles changent (dict de champs), dans l'ordre
  field_values(fields, values)            : les valeurs de champs d'un document, vérifiées
  due_soon(state, today)                  : les échéances à annoncer : [(document, champ, date)]
  interne : _matches, _title, _contains
"""

import datetime

from services import papers_match, papers_paths, price_parse, workshop

SOURCES = ("any", "upload", "folder", "mail", "scan")
FIELD_KINDS = ("text", "number", "money", "date")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre")  # fmt: skip


def clean_rule(fields):
    when, then = fields.get("when") or {}, fields.get("then") or {}
    if when.get("source", "any") not in SOURCES:
        raise ValueError("Origine inconnue.")
    if not isinstance(then.get("tags", []), list) or not isinstance(then.get("fields", {}), dict):
        raise ValueError("Règle illisible.")
    return {
        "name": workshop._text(fields.get("name"), "name", required=True),
        "when": {
            "source": when.get("source", "any"),
            **{key: workshop._text(when.get(key), "name") for key in ("filename", "contains", "sender")},
        },
        "then": {
            "title": workshop._text(then.get("title"), "title"),
            "correspondent": then.get("correspondent") or None,
            "type": then.get("type") or None,
            "tags": [str(tag) for tag in then.get("tags", [])][:20],
            "fields": {str(key): str(value)[:200] for key, value in then.get("fields", {}).items()},
            "folder": papers_paths.clean_folder(then.get("folder")),
        },
    }


def clean_field(fields):
    kind = fields.get("kind") or "text"
    if kind not in FIELD_KINDS:
        raise ValueError("Type de champ inconnu.")
    remind = fields.get("remind_days")
    remind = None if remind in (None, "", 0, "0") else int(remind)
    if remind is not None and (kind != "date" or not 1 <= remind <= 365):
        raise ValueError("Prévenir : de 1 à 365 jours avant, pour un champ date.")
    return {"name": workshop._text(fields.get("name"), "name", required=True), "kind": kind, "remind_days": remind}


def clean_view(fields):
    filters = fields.get("filters") or {}
    return {
        "name": workshop._text(fields.get("name"), "name", required=True),
        "q": workshop._text(fields.get("q"), "title"),
        "filters": {key: str(filters[key])[:40] for key in ("correspondent", "type", "tag") if filters.get(key)}
        | ({"inbox": True} if filters.get("inbox") else {}),
    }


def _contains(haystack, needle):
    return not needle or papers_match.plain(needle) in papers_match.plain(haystack)


def _matches(rule, document, text):
    when = rule["when"]
    return (
        when["source"] in ("any", document.get("source", "upload"))
        and _contains(document["name"], when["filename"])
        and _contains(text, when["contains"])
        and _contains(document.get("by") or "", when["sender"])
    )


def _title(template, document, state):
    names = {entry["id"]: entry["name"] for kind in ("correspondents", "types") for entry in state[kind]}
    date = document["date"] or ""
    values = {
        "expediteur": names.get(document["correspondent"], ""),
        "type": names.get(document["type"], ""),
        "annee": date[:4],
        "mois": MONTHS[int(date[5:7]) - 1] if len(date) >= 7 else "",
        "date": f"{date[8:10]}/{date[5:7]}/{date[:4]}" if len(date) == 10 else "",
        "titre": document["title"],
    }
    title = template
    for key, value in values.items():
        title = title.replace("{" + key + "}", value)
    return " ".join(title.split())[:200] or document["title"]


def apply(rules, document, text, state):
    """Les règles qui correspondent, dans l'ordre : chacune peut remplacer ce que les précédentes ont mis."""
    changes = {}
    known = {kind: {entry["id"] for entry in state[kind]} for kind in ("correspondents", "types", "tags", "fields")}
    for rule in rules:
        if not _matches(rule, {**document, **changes}, text):
            continue
        then = rule["then"]
        if then["correspondent"] in known["correspondents"]:
            changes["correspondent"] = then["correspondent"]
        if then["type"] in known["types"]:
            changes["type"] = then["type"]
        tags = [tag for tag in then["tags"] if tag in known["tags"]]
        changes["tags"] = list(dict.fromkeys(changes.get("tags", document["tags"]) + tags))
        values = {key: value for key, value in then["fields"].items() if key in known["fields"]}
        changes["fields"] = {**changes.get("fields", document.get("fields", {})), **values}
        if then["title"]:
            changes["title"] = _title(then["title"], {**document, **changes}, state)
        if then.get("folder"):
            changes["folder"] = then["folder"]
    return changes


def field_values(fields, values):
    """{id du champ: valeur} vérifiées selon le type du champ ; une valeur vide retire le champ."""
    if not isinstance(values, dict):
        raise ValueError("Champs illisibles.")
    kinds = {field["id"]: field["kind"] for field in fields}
    result = {}
    for key, value in values.items():
        if key not in kinds:
            raise ValueError("Champ inconnu.")
        text = str(value or "").strip()[:200]
        if not text:
            continue
        if kinds[key] == "date":
            text = workshop._date(text)
        elif kinds[key] in ("number", "money") and price_parse.number(text) is None:
            raise ValueError(f"« {text} » n'est pas un nombre.")
        result[key] = text
    return result


def due_soon(state, today=None):
    """Les dates de champs à rappeler (au plus `remind_days` jours avant), pas encore annoncées."""
    today = datetime.date.fromisoformat(today or workshop._today())
    reminders = {field["id"]: field for field in state.get("fields", []) if field.get("remind_days")}
    due = []
    for document in state["documents"]:
        for key, value in document.get("fields", {}).items():
            field = reminders.get(key)
            if not field or f"{key}:{value}" in document.get("announced", []):
                continue
            date = datetime.date.fromisoformat(value)
            if today <= date <= today + datetime.timedelta(days=field["remind_days"]):
                due.append((document, field, value))
    return due
