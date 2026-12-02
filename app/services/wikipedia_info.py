"""Affiche et résumé d'un film ou d'une série, pris sur Wikipédia (en français, puis en anglais).

Sans compte ni clé : la recherche et les résumés de Wikipédia sont ouverts à tous. Jabba se présente
(User-Agent), ne demande qu'une fiche à la fois et garde ce qu'il a trouvé : chaque titre n'est
cherché qu'une fois.

Sommaire :
  find(title, year, kind)        : {"title", "summary", "year", "url", "image_url"} ou None
  download_image(url, path)      : enregistre l'affiche (JPEG, PNG ou WebP, 5 Mo au plus) ; renvoie son type ou False
  interne : _get, _pick, _summary, WORDS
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
