"""Affiche et résumé d'un film ou d'une série, pris sur Wikipédia (en français, puis en anglais).

Sans compte ni clé : la recherche et les résumés de Wikipédia sont ouverts à tous. Jabba se présente
(User-Agent), ne demande qu'une fiche à la fois et garde ce qu'il a trouvé : chaque titre n'est
cherché qu'une fois.

Sommaire :
  find(title, year, kind)        : {"title", "summary", "year", "url", "image_url", "wikidata"} ou None
  details(wikidata_id, kind)     : {"directors", "cast", "genres", "duration", "saga"} : réalisation (ou
                                   création d'une série), acteurs, genres, durée en minutes et saga, pris
                                   sur Wikidata (la base derrière Wikipédia, ouverte aussi)
  people(wikidata_id, kind)      : réalisation et acteurs seulement
  download_image(url, path)      : enregistre l'affiche (JPEG, PNG ou WebP, 5 Mo au plus) ; renvoie son type ou False
  interne : _get, _pick, _summary, _labels, _duration, _genre, WORDS, PEOPLE
"""

import os
import re
from urllib.parse import quote

import httpx

USER_AGENT = "Jabba/1.0 (serveur maison ; https://github.com/Macr0b/Jabba)"
# Ce que dit la description d'une page Wikipédia pour un film ou une série, selon la langue.
WORDS = {
    "fr": {"movie": ("film",), "show": ("série", "feuilleton", "sitcom", "anime", "dessin animé")},
    "en": {"movie": ("film", "movie"), "show": ("series", "sitcom", "anime", "show")},
}
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
MAX_IMAGE = 5 * 1024 * 1024


def _get(url, params=None):
    response = httpx.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=15, follow_redirects=True)
    response.raise_for_status()
    return response.json()


def _pick(pages, year, kind, language):
    """La page qui décrit un film (ou une série), de la bonne année si on la connaît."""
    words = WORDS[language][kind]

    def text(page):  # la description manque souvent sur Wikipédia en français : le titre et l'extrait aident
        return " ".join(str(page.get(k) or "") for k in ("description", "title", "excerpt")).lower()

    candidates = [p for p in pages if any(w in text(p) for w in words)]
    if year:
        dated = [p for p in candidates if str(year) in text(p)]
        candidates = dated or candidates
    return candidates[0] if candidates else None


def _summary(language, key):
    data = _get(f"https://{language}.wikipedia.org/api/rest_v1/page/summary/{quote(key, safe='')}")
    image = (data.get("originalimage") or data.get("thumbnail") or {}).get("source", "")
    found = re.search(r"\b(19|20)\d\d\b", data.get("description") or "")
    return {
        "title": data.get("title", ""),
        "summary": data.get("extract", ""),
        "year": int(found.group(0)) if found else None,
        "url": ((data.get("content_urls") or {}).get("desktop") or {}).get("page", ""),
        "image_url": image,
        "wikidata": data.get("wikibase_item", ""),
    }


def find(title, year=None, kind="movie"):
    word = {"movie": {"fr": "film", "en": "film"}, "show": {"fr": "série", "en": "TV series"}}[kind]
    for language in ("fr", "en"):
        query = f"{title} {year or ''} {word[language]}".replace("  ", " ")
        try:
            pages = _get(f"https://{language}.wikipedia.org/w/rest.php/v1/search/page", {"q": query, "limit": 8}).get(
                "pages", []
            )
            page = _pick(pages, year, kind, language)
            if page:
                return _summary(language, page["key"])
        except (httpx.HTTPError, ValueError, KeyError):
            continue
    return None


def download_image(url, path):
    """L'affiche, enregistrée telle quelle (le navigateur l'affiche ; Jabba ne l'ouvre jamais)."""
    if not url.startswith("https://upload.wikimedia.org/"):
        return False
    try:
        with httpx.stream(
            "GET", url, headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True
        ) as response:
            kind = response.headers.get("content-type", "").split(";")[0]
            if response.status_code != 200 or kind not in IMAGE_TYPES:
                return False
            data = b""
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > MAX_IMAGE:
                    return False
    except httpx.HTTPError:
        return False
    with open(path + ".tmp", "wb") as file:
        file.write(data)
    os.replace(path + ".tmp", path)
    return kind


# Sur Wikidata : réalisateur (P57) ou créateur d'une série (P170), distribution (P161), genre (P136),
# durée (P2047), fait partie de la série de films (P179).
PEOPLE = {"movie": ("P57",), "show": ("P170", "P57")}
MAX_CAST = 20


def _labels(ids):
    """Les noms (en français, sinon en anglais) d'une liste de fiches Wikidata."""
    if not ids:
        return {}
    data = _get(
        "https://www.wikidata.org/w/api.php",
        {
            "action": "wbgetentities",
            "ids": "|".join(ids[:50]),
            "props": "labels",
            "languages": "fr|en",
            "format": "json",
        },
    )
    names = {}
    for entity_id, entity in (data.get("entities") or {}).items():
        labels = entity.get("labels") or {}
        label = (labels.get("fr") or labels.get("en") or {}).get("value")
        if label:
            names[entity_id] = label
    return names


def _duration(claims):
    """La durée en minutes (P2047), quelle que soit l'unité donnée."""
    units = {"Q7727": 1, "Q11574": 1 / 60, "Q25235": 60}  # minute, seconde, heure
    for claim in claims.get("P2047", []):
        value = claim.get("mainsnak", {}).get("datavalue", {}).get("value", {})
        unit = str(value.get("unit", "")).rsplit("/", 1)[-1]
        try:
            return round(float(value.get("amount", "0")) * units.get(unit, 1)) or None
        except (TypeError, ValueError):
            continue
    return None


def _genre(label):
    """« film de science-fiction » → « Science-fiction » ; « série télévisée dramatique » → « Dramatique »."""
    text = re.sub(r"^(film|série télévisée|série|téléfilm|feuilleton télévisé)\s+(de |d'|du |des )?", "", label.strip())
    text = re.sub(r"\s+(film|series|television series)$", "", text, flags=re.IGNORECASE)
    return text[:1].upper() + text[1:] if text else ""


def details(wikidata_id, kind="movie"):
    """Réalisation, acteurs, genres, durée (minutes) et saga, d'après la fiche Wikidata ; None si elle ne répond pas."""
    empty = {"directors": [], "cast": [], "genres": [], "duration": None, "saga": ""}
    if not re.fullmatch(r"Q\d+", wikidata_id or ""):
        return empty
    try:
        entity = _get(f"https://www.wikidata.org/wiki/Special:EntityData/{wikidata_id}.json")["entities"][wikidata_id]
        claims = entity.get("claims") or {}

        def ids(prop, limit):
            values = [c.get("mainsnak", {}).get("datavalue", {}).get("value", {}) for c in claims.get(prop, [])]
            return [v["id"] for v in values if isinstance(v, dict) and v.get("id")][:limit]

        directors = [i for prop in PEOPLE[kind] for i in ids(prop, 5)]
        cast, genres, saga = ids("P161", MAX_CAST), ids("P136", 6), ids("P179", 1)
        names = _labels(list(dict.fromkeys(directors + cast + genres + saga)))
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    return {
        "directors": [names[i] for i in directors if i in names],
        "cast": [names[i] for i in cast if i in names],
        "genres": list(dict.fromkeys(g for g in (_genre(names[i]) for i in genres if i in names) if g)),
        "duration": _duration(claims),
        "saga": names.get(saga[0], "") if saga else "",
    }


def people(wikidata_id, kind="movie"):
    """Réalisation et acteurs seulement (voir details)."""
    found = details(wikidata_id, kind)
    return found and {"directors": found["directors"], "cast": found["cast"]}
