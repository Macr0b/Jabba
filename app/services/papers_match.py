"""Papiers : ce qu'on devine tout seul d'un document, d'après son texte (comme Paperless-ngx).

- la date du document : la première date plausible du texte (12/03/2025, 12.03.25, 2025-03-12,
  « 12 mars 2025 », « 1er mars 2025 ») ;
- l'expéditeur, le type et les étiquettes : par leurs mots à reconnaître (« edf, électricité de
  france ») ; sans mots réglés, par leur nom. Mode « any » : un des mots suffit ; « all » : tous ;
  « exact » : la phrase telle quelle ; « none » : jamais tout seul ; « auto » (par défaut) : un des mots, et
  en plus ce que Jabba apprend de tes documents vérifiés (services/papers_learn.py).

Sommaire :
  plain(text)                     : sans accents ni majuscules, pour comparer
  find_date(text, today)          : "AAAA-MM-JJ" ou ""
  matches(entry, text)            : vrai si l'expéditeur / le type / l'étiquette correspond au texte
  guess(text, state, today)       : {"date", "correspondent", "type", "tags"}
  interne : MONTHS, _plausible, _words
"""

import datetime
import re
import unicodedata

MONTHS = {
    "janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "fev": 2, "mars": 3, "avril": 4, "avr": 4, "mai": 5,
    "juin": 6, "juillet": 7, "juil": 7, "aout": 8, "septembre": 9, "sept": 9, "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11, "decembre": 12, "dec": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}  # fmt: skip
NUMERIC = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})\b")
ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
WRITTEN = re.compile(r"\b(\d{1,2})(?:er)?\s+([a-z]{3,9})\.?\s+(\d{4})\b")


def plain(text):
    decomposed = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def _plausible(year, month, day, today):
    if year < 100:
        year += 2000 if year <= today.year % 100 + 1 else 1900
    try:
        date = datetime.date(year, month, day)
    except ValueError:
        return None
    return date if datetime.date(1970, 1, 1) <= date <= today + datetime.timedelta(days=366) else None


def find_date(text, today=None):
    today = today or datetime.date.today()
    text = plain(text)[:20000]
    found = []
    for match in NUMERIC.finditer(text):
        found.append((match.start(), _plausible(int(match[3]), int(match[2]), int(match[1]), today)))
    for match in ISO.finditer(text):
        found.append((match.start(), _plausible(int(match[1]), int(match[2]), int(match[3]), today)))
    for match in WRITTEN.finditer(text):
        month = MONTHS.get(match[2])
        if month:
            found.append((match.start(), _plausible(int(match[3]), month, int(match[1]), today)))
    dates = [date for _, date in sorted(found, key=lambda pair: pair[0]) if date]
    return dates[0].isoformat() if dates else ""


def _words(entry):
    words = [plain(word).strip() for word in re.split(r"[,\n]", entry.get("match") or "")]
    return [word for word in words if word] or [plain(entry["name"])]


def matches(entry, text):
    mode = entry.get("mode") or "auto"
    if mode == "none":
        return False
    text = " " + re.sub(r"\s+", " ", plain(text)) + " "
    words = _words(entry)
    if mode == "exact":
        return any(f" {word} " in text or re.search(rf"\b{re.escape(word)}\b", text) for word in words[:1])
    found = [bool(re.search(rf"\b{re.escape(word)}\b", text)) for word in words]
    return all(found) if mode == "all" else any(found)


def guess(text, state, today=None):
    """Ce que le texte dit tout seul ; le premier expéditeur et le premier type qui correspondent."""
    correspondent = next((c["id"] for c in state.get("correspondents", []) if matches(c, text)), None)
    kind = next((k["id"] for k in state.get("types", []) if matches(k, text)), None)
    tags = [tag["id"] for tag in state.get("tags", []) if matches(tag, text)]
    return {"date": find_date(text, today), "correspondent": correspondent, "type": kind, "tags": tags}
