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
  candidates(words, kind)        : les pages qui répondent à ces mots, pour choisir la bonne fiche à l'œil
  summary(language, key)         : la fiche d'une page choisie à la main
  fetch_image(url)               : (octets, type) d'une image de Wikimedia, ou None (vignettes de « Corriger la fiche »)
  download_image(url, path)      : enregistre l'affiche (JPEG, PNG ou WebP, 5 Mo au plus) ; renvoie son type ou False
  clean_genres(genres)           : les genres d'une fiche, nettoyés (aussi ceux des fiches gardées d'avant)
  interne : _get, _plain, _same_title, _pick, _summary, _labels, _duration, _genre, KINDS, WORDS, PEOPLE
"""

import os
import re
import unicodedata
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


def _plain(text):
    """« Le Château des Brumes : la Rencontre » → « le chateau des brumes la rencontre »."""
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _same_title(page, title):
    """Le titre de la page est celui du film, avec au plus une précision entre parenthèses :
    « Orion (film, 2014) » pour « Orion », mais pas « Orion Dupont » (une personne)."""
    name = _plain(re.sub(r"\s*\([^)]*\)\s*$", "", str(page.get("title") or "")))
    return bool(name) and name == _plain(title)


def _pick(pages, year, kind, language, title=""):
    """La page qui décrit ce film (ou cette série), de la bonne année si on la connaît.
    D'abord une page qui porte exactement ce titre ; sinon une page dont la description même (pas
    l'extrait, où un acteur « a joué dans un film ») dit que c'est un film."""
    words = WORDS[language][kind]

    def text(page, keys=("description", "title", "excerpt")):
        return " ".join(str(page.get(k) or "") for k in keys).lower()

    described = [p for p in pages if any(w in text(p, ("description", "title")) for w in words)]
    named = [p for p in pages if _same_title(p, title) and (p in described or any(w in text(p) for w in words))]
    candidates = named or (
        described if not title else [p for p in described if _plain(title) in _plain(p.get("title"))]
    )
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
            page = _pick(pages, year, kind, language, title)
            if page:
                return _summary(language, page["key"])
        except (httpx.HTTPError, ValueError, KeyError):
            continue
    return None


def candidates(words, kind="movie", limit=6):
    """Pour « Corriger la fiche » : les pages qui répondent à ces mots, en français puis en anglais, avec
    leur petite image, pour choisir à l'œil. [{"language", "key", "title", "description", "image"}]"""
    found = []
    for language in ("fr", "en"):
        try:
            pages = _get(f"https://{language}.wikipedia.org/w/rest.php/v1/search/page", {"q": words, "limit": limit})
        except (httpx.HTTPError, ValueError):
            continue
        for page in pages.get("pages", []):
            thumbnail = (page.get("thumbnail") or {}).get("url") or ""
            found.append(
                {
                    "language": language,
                    "key": page.get("key", ""),
                    "title": page.get("title", ""),
                    "description": page.get("description") or "",
                    "image": ("https:" + thumbnail) if thumbnail.startswith("//") else thumbnail,
                }
            )
    return found[: limit * 2]


def summary(language, key):
    """La fiche d'une page choisie à la main (« Corriger la fiche »)."""
    if language not in WORDS or not key or "/" in key:
        raise ValueError("Page Wikipédia inconnue.")
    return _summary(language, key)


def fetch_image(url):
    """(octets, type) d'une image de Wikimedia (JPEG, PNG ou WebP, 5 Mo au plus), ou None."""
    if not url.startswith("https://upload.wikimedia.org/"):
        return None
    try:
        with httpx.stream(
            "GET", url, headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True
        ) as response:
            kind = response.headers.get("content-type", "").split(";")[0]
            if response.status_code != 200 or kind not in IMAGE_TYPES:
                return None
            data = b""
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > MAX_IMAGE:
                    return None
    except httpx.HTTPError:
        return None
    return data, kind


def download_image(url, path):
    """L'affiche, enregistrée telle quelle (le navigateur l'affiche ; Jabba ne l'ouvre jamais)."""
    found = fetch_image(url)
    if not found:
        return False
    data, kind = found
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


KINDS = r"(film|série télévisée|série|téléfilm|feuilleton télévisé)"


def _genre(label):
    """« film de science-fiction » → « Science-fiction » ; « série télévisée dramatique » → « Dramatique » ;
    « film ou téléfilm d'aventure » → « Aventure » ; « téléfilm pour enfants » → « Pour enfants ». Sans effet sur
    un genre déjà propre (les fiches gardées d'avant sont nettoyées à la lecture)."""
    text = label.strip()
    text = re.sub(rf"^{KINDS}?\s*(ou\s+{KINDS}\s*)?(de |d'|du |des )?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+(film|series|television series)$", "", text, flags=re.IGNORECASE)
    return text[:1].upper() + text[1:] if text else ""


def clean_genres(genres):
    """Les genres d'une fiche, nettoyés et sans doublon (« Ou téléfilm d'aventure » d'une ancienne fiche → « Aventure »)."""
    return list(dict.fromkeys(genre for genre in map(_genre, genres or []) if genre))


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
