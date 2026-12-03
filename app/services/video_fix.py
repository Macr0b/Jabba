"""« Corriger la fiche » d'un film ou d'une série : quand Wikipédia a donné la mauvaise page (un film
avait pris celle d'une personne du même nom), on cherche avec ses mots, on voit les pages avec leur image, on
choisit. Comme « Identifier » dans Jellyfin. La fiche choisie n'est plus jamais remplacée
toute seule ; « Aucune de ces fiches » la retire (une image du film sert alors d'affiche).

Sommaire :
  matches(target, words)          : les pages Wikipédia qui répondent (par défaut : le titre de la vidéo)
  choose(target, language, page)  : prend cette page comme fiche ; renvoie la fiche
  clear(target)                   : plus de fiche pour cette vidéo (choisi à la main : pas recherchée de nouveau)
  interne : _item
"""

import httpx

from services import video_library, wikipedia_info


def _item(target):
    """(clé de fiche, vidéo, genre) pour {"movie": id} ou {"show": nom} ; KeyError si inconnue."""
    items = video_library._read()["items"]
    if target.get("movie"):
        item = items.get(str(target["movie"]))
        if not item or item.get("show"):
            raise KeyError("vidéo")
        return item["info"], item, "movie"
    name = str(target.get("show") or "")
    for item in items.values():
        if name and item.get("show") == name:
            return item["info"], item, "show"
    raise KeyError("série")


def matches(target, words=""):
    key, item, kind = _item(target)
    words = (words or "").strip()[:120] or (item.get("show") or item["title"])
    return wikipedia_info.candidates(words, kind)


def choose(target, language, page):
    key, item, _ = _item(target)
    try:
        found = wikipedia_info.summary(language, page)
    except httpx.HTTPError:
        raise ValueError("Wikipédia ne répond pas : réessaie dans un moment.") from None
    return video_library.fill_info(key, item, found, chosen=True)


def clear(target):
    key, item, _ = _item(target)
    return video_library.fill_info(key, item, None, chosen=True)
