"""Reconnaître un film ou un épisode d'après le nom de son fichier et de ses dossiers.

« Horizon perdu (2010).mkv », « Horizon.perdu.2010.1080p.BluRay.x264.mkv » → film « Horizon perdu », 2010.
« Château Fort/Saison 1/Château Fort S01E02 Les Tartes aux myrtilles.mkv » → série « Château Fort »,
saison 1, épisode 2.

Sommaire :
  VIDEO_EXTENSIONS          : les fichiers vidéo reconnus
  is_video(name)            : vrai pour un fichier vidéo (pas les échantillons « sample »)
  movie(name)               : {"title", "year"} d'après le nom du fichier
  episode(name, folders)    : {"show", "season", "episode", "title"} ou None si ce n'est pas un épisode
  interne : _clean, _cut_at_tags, TAGS, EPISODE_PATTERNS, SEASON_FOLDER
"""

import os
import re

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".webm", ".ts", ".m2ts", ".wmv", ".mpg", ".mpeg"}
# Ce qui, dans un nom de fichier, ne fait plus partie du titre (qualité, langue, source, codec…).
TAGS = re.compile(
    r"\b(2160p|1080p|1080i|720p|576p|480p|4k|uhd|hdr10?|dv|bluray|blu-ray|brrip|bdrip|dvdrip|webrip|web-?dl|web|"
    r"hdtv|remux|x264|x265|h\.?264|h\.?265|hevc|avc|xvid|divx|aac|ac3|dts|truehd|atmos|ddp?5\.1|"
    r"multi|french|truefrench|vff|vfq|vf|vostfr|vost|subfrench|english|vo|proper|repack|extended|"
    r"director'?s\.?cut|unrated|remastered|imax|internal|limited)\b",
    re.IGNORECASE,
)
EPISODE_PATTERNS = (
    re.compile(r"\bs(\d{1,2})[ ._-]?e(\d{1,3})\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,2})x(\d{2,3})\b"),
)
SEASON_FOLDER = re.compile(r"^(saison|season|livre|s)\s*(\d{1,2})$", re.IGNORECASE)


def is_video(name):
    stem, extension = os.path.splitext(name)
    return extension.lower() in VIDEO_EXTENSIONS and not re.search(r"\bsample\b", stem, re.IGNORECASE)


def _clean(text):
    """Points et tirets bas → espaces, crochets retirés, espaces resserrés."""
    text = re.sub(r"\[[^\]]*\]", " ", text)
    text = re.sub(r"[._]+", " ", text)
    return " ".join(text.split()).strip(" -–")


def _cut_at_tags(text):
    found = TAGS.search(text)
    return text[: found.start()] if found else text


def movie(name):
    stem = _clean(os.path.splitext(name)[0])
    year = None
    # L'année entre parenthèses, sinon la dernière du nom (« Blade Runner 2049 2017 » : 2017).
    found = (
        re.search(r"\((19[2-9]\d|20[0-4]\d)\)", stem)
        or (list(re.finditer(r"\b(19[2-9]\d|20[0-4]\d)\b", stem)) or [None])[-1]
    )
    if found and found.start() > 0:
        year = int(found.group(1))
        stem = stem[: found.start()]
    title = _clean(_cut_at_tags(stem)).strip(" ()") or _clean(os.path.splitext(name)[0])
    return {"title": title, "year": year}


def episode(name, folders):
    """`folders` : les dossiers entre le dossier de la vidéothèque et le fichier (le premier = la série)."""
    stem = _clean(os.path.splitext(name)[0])
    for pattern in EPISODE_PATTERNS:
        found = pattern.search(stem)
        if found:
            season, number = int(found.group(1)), int(found.group(2))
            before, after = stem[: found.start()], stem[found.end() :]
            break
    else:
        return None
    show = _clean(folders[0]) if folders else ""
    if not show or SEASON_FOLDER.match(show):
        show = _clean(_cut_at_tags(before)).strip(" -") or show
    title = _clean(_cut_at_tags(after)).strip(" -")
    show = re.sub(r"\(?\b(19|20)\d\d\b\)?$", "", show).strip() or show
    return {"show": show, "season": season, "episode": number, "title": title}
