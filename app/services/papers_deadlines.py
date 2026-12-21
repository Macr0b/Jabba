"""Papiers : les échéances repérées dans le texte d'un document — fin de garantie, fin de contrat, date limite
de paiement, résiliation possible jusqu'au…, expiration — proposées sous la fiche : « Me prévenir » en fait
un champ date avec rappel (le même que si on l'avait saisi), « Ignorer » ne la propose plus.

Lu à la demande sur le texte déjà extrait (rien de stocké) ; seules les dates à venir (moins de 15 ans)
sont proposées. Une garantie « de 2 ans » sans date compte depuis la date du document.

Sommaire :
  KINDS                         : type -> (nom du champ date, jours de rappel)
  find(text, doc_date, today)   : [{kind, label, date, quote}] (5 au plus, dans l'ordre du texte)
  pending(id)                   : celles d'un document, sans les ignorées ni celles déjà en champ
  accept(id, kind, date)        : le champ date (créé au besoin, avec son rappel) reçoit cette date
  dismiss(id, kind, date)       : ne plus la proposer
  remind()                      : les échéances des champs date (« prévenir N jours avant ») : une alerte chacune
  interne : MONTHS, DATE, CUES, DURATION, _dates, _kind_before, _guarantee, _field_for
"""

import datetime
import re

from services import notifications, papers, papers_access, papers_match, papers_rules, workshop

KINDS = {
    "garantie": ("Fin de garantie", 30),
    "contrat": ("Fin de contrat", 45),
    "resiliation": ("Résiliation possible jusqu'au", 30),
    "paiement": ("Paiement à faire", 5),
    "expiration": ("Expiration", 30),
}
MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}  # fmt: skip
DATE = re.compile(
    r"\b(?:(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})|(\d{4})-(\d{2})-(\d{2})|(\d{1,2})(?:er)?\s+([a-z]+)\s+(\d{4}))\b"
)
# Les mots qui, juste avant une date, disent de quelle échéance il s'agit (sans accents, en minuscules),
# du plus parlant au plus vague : le premier trouvé l'emporte.
CUES = (
    ("resiliation", r"resili|preavis|denonc"),
    ("garantie", r"garanti"),
    ("expiration", r"expir|perime|valable jusqu|validite"),
    ("paiement", r"payer|paiement|regler|reglement|echeance|prelev|exigible|avant le"),
    ("contrat", r"prend fin|fin du contrat|fin de contrat|date de fin|jusqu.au|terme|echu|renouvel"),
)
DURATION = re.compile(r"garantie[^.\n]{0,40}?(\d{1,2})\s*(ans?|annees?|mois)\b")


def _dates(plain):
    """Chaque date du texte : (position, datetime.date)."""
    for match in DATE.finditer(plain):
        day, month, year, iso_y, iso_m, iso_d, word_day, word_month, word_year = match.groups()
        try:
            if day:
                year = int(year) + (2000 if len(year) == 2 else 0)
                found = datetime.date(year, int(month), int(day))
            elif iso_y:
                found = datetime.date(int(iso_y), int(iso_m), int(iso_d))
            elif word_month in MONTHS:
                found = datetime.date(int(word_year), MONTHS[word_month], int(word_day))
            else:
                continue
        except ValueError:
            continue
        yield match.start(), match.end(), found


def _kind_before(plain, start, previous_end=0):
    """Le type d'échéance d'après les mots juste avant la date (pas avant la date précédente), par priorité
    (« résilier avant le » est une résiliation, « garantie valable jusqu'au » une garantie)."""
    before = plain[max(previous_end, start - 70) : start]
    return next((kind for kind, cue in CUES if re.search(cue, before)), None)


def _guarantee(plain, doc_date):
    """« garantie de 2 ans » sans date écrite : jusqu'à la date du document + la durée."""
    match = DURATION.search(plain)
    if not match or not doc_date:
        return None
    try:
        start = datetime.date.fromisoformat(doc_date)
    except ValueError:
        return None
    count = int(match.group(1))
    months = count if match.group(2).startswith("mois") else count * 12
    year, month = start.year + (start.month - 1 + months) // 12, (start.month - 1 + months) % 12 + 1
    day = min(start.day, 28)
    return match, datetime.date(year, month, day)


def find(text, doc_date="", today=None):
    plain = papers_match.plain(text or "")
    today = today or datetime.date.today()
    horizon = today + datetime.timedelta(days=15 * 365)
    found, seen, previous_end = [], set(), 0
    for start, end, date in _dates(plain):
        kind, previous_end = _kind_before(plain, start, previous_end), end
        if kind and today < date <= horizon and (kind, date) not in seen:
            seen.add((kind, date))
            quote = re.sub(r"\s+", " ", plain[max(0, start - 50) : end]).strip()
            found.append({"kind": kind, "label": KINDS[kind][0], "date": date.isoformat(), "quote": quote})
    guarantee = _guarantee(plain, doc_date)
    if guarantee and not any(item["kind"] == "garantie" for item in found) and today < guarantee[1] <= horizon:
        quote = re.sub(r"\s+", " ", guarantee[0].group(0)).strip()
        found.append(
            {"kind": "garantie", "label": KINDS["garantie"][0], "date": guarantee[1].isoformat(), "quote": quote}
        )
    return found[:5]


def pending(document_id):
    document = papers.document(document_id)
    state = papers._read()
    names = {field["id"]: field["name"] for field in state.get("fields", [])}
    already = {(names.get(key), value) for key, value in (document.get("fields") or {}).items()}
    dismissed = set(document.get("deadlines_dismissed") or [])
    return [
        item
        for item in find(document.get("text", ""), document.get("date", ""))
        if f"{item['kind']}:{item['date']}" not in dismissed and (item["label"], item["date"]) not in already
    ]


def _field_for(kind):
    """Le champ date de ce type d'échéance (créé la première fois, avec son rappel)."""
    name, days = KINDS[kind]
    field = next((f for f in papers._read().get("fields", []) if f["name"].lower() == name.lower()), None)
    return field or papers.add_entity("fields", {"name": name, "kind": "date", "remind_days": days})


def accept(document_id, kind, date):
    if kind not in KINDS:
        raise ValueError("Échéance inconnue.")
    date = workshop._date(date)
    field = _field_for(kind)
    document = papers.document(document_id)
    values = {**(document.get("fields") or {}), field["id"]: date}
    return papers.update(document_id, {"fields": values})


def dismiss(document_id, kind, date):
    if kind not in KINDS:
        raise ValueError("Échéance inconnue.")
    key = f"{kind}:{workshop._date(date)}"
    with papers._lock:
        state = papers._read()
        document = workshop._find(state["documents"], document_id, "document")
        document["deadlines_dismissed"] = sorted({*(document.get("deadlines_dismissed") or []), key})[-50:]
        papers._write(state)


def remind():
    """Les échéances des champs date (« prévenir N jours avant ») : une alerte chacune, une seule fois."""
    with papers._lock:
        state = papers._read()
        due = papers_rules.due_soon(state)
        for document, field, value in due:
            document.setdefault("announced", []).append(f"{field['id']}:{value}")
        if due:
            papers._write(state)
    for document, field, value in due:
        day = f"{value[8:10]}/{value[5:7]}/{value[:4]}"
        private = document.get("visible_to")  # réservé : l'alerte ne va qu'à leurs appareils, hors du journal
        notifications.send(
            "papers",
            f"{field['name']} le {day}",
            document["title"],
            f"/#/papiers?doc={document['id']}",
            family="file",
            recipients=papers_access.devices(private) if private else None,
            log=not private,
        )
