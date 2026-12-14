"""Photos, étape 2 : le Ménage. Doublons exacts et quasi-doublons, la meilleure version gardée, le choix montré
avant toute action, et ce qui part va dans la corbeille (30 jours). Comme l'album « Doublons » des photothèques :
un bouton « Fusionner » par groupe, avec la raison du choix bien en vue.

- Doublons exacts : des déclics identiques octet pour octet (même empreinte ; une Live Photo compte avec sa
  vidéo). On garde celui qui est déjà rangé (hors « À ranger »), sinon le plus ancien.
- Quasi-doublons : la même photo en plusieurs versions (copie reçue par messagerie, export réduit, JPEG tiré
  d'un HEIC…). Repérés par une empreinte d'image (dHash 64 bits, image réduite à 9 × 8 en gris), proches à
  4 bits près, prises à la même seconde ou dont l'une a perdu sa date, et qui diffèrent par la définition, le
  format ou la date : deux photos d'une rafale, toutes deux d'origine, ne sont jamais mélangées (Trier s'en
  occupe). La meilleure : définition, puis moins compressée, puis le format d'origine (RAW > HEIC > JPEG…),
  puis celle qui a sa date.
Les empreintes d'image sont calculées par ffmpeg dans le bac à sable (sans droits, fichier déjà ouvert), aux
heures de travail ou à la demande : une photo que ffmpeg ne sait pas lire reste comparée octet pour octet.

Sommaire :
  NEAR                    : l'écart d'empreinte toléré (4 bits sur 64)
  probe(path)             : (empreinte, largeur, hauteur) d'une image, ou None
  prepare(real, index, deadline) : calcule les empreintes manquantes ; vrai si tout est fait
  groups(index)           : {"exact": [...], "similar": [...]} : les groupes, la version gardée et pourquoi
  merge(choices, who)     : met à la corbeille ce qui n'est pas gardé (choix vérifiés de nouveau)
  thumbnail(relative, size) : l'aperçu JPEG d'une photo du dossier (HEIC compris), 320 ou 1280 px, gardé en cache
  interne : _declics, _main, _item, _group, _exact, _score, _reason, _close, _buckets, _similar
"""

import collections
import hashlib
import os
import re
import subprocess
import time

from services import activity_log, disk_browser, photos, photos_media, sandbox

NEAR = 4
FORMAT_RANK = {"raw": 3, ".heic": 2, ".heif": 2, ".jpg": 1, ".jpeg": 1}
SIZE = re.compile(r" s:(\d+)x(\d+)")


def probe(path):
    """dHash : l'image réduite à 9 × 8 en gris ; chaque bit dit si un point est plus clair que son voisin."""
    try:
        with sandbox.open_input({"entry": path}) as (arguments, descriptors):
            done = sandbox.run(
                ["ffmpeg", "-nostdin", "-hide_banner", "-v", "info", *arguments, "-frames:v", "1"]
                + ["-vf", "showinfo,scale=9:8:flags=area,format=gray", "-f", "rawvideo", "-"],
                descriptors,
                capture_output=True,
                timeout=60,
            )
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None
    pixels, size = done.stdout, SIZE.search(done.stderr.decode("utf-8", "replace"))
    if done.returncode != 0 or len(pixels) != 72 or not size:
        return None
    bits = 0
    for row in range(8):
        for column in range(8):
            bits = (bits << 1) | (pixels[row * 9 + column] > pixels[row * 9 + column + 1])
    return f"{bits:016x}", int(size.group(1)), int(size.group(2))


def prepare(real, index, deadline):
    for relative, entry in index.items():
        if "dhash" in entry or photos_media.kind(relative) != "photo":
            continue
        if time.time() > deadline:
            return False
        found = probe(os.path.join(real, relative))
        entry["dhash"], entry["w"], entry["h"] = found if found else ("", 0, 0)
    return True


# ---------------------------------------------------------------- les groupes
def _declics(index):
    """Les déclics : clé -> {chemin: fiche} (une photo seule, ou une Live Photo avec sa vidéo)."""
    found = collections.defaultdict(dict)
    for relative, entry in index.items():
        found[photos_media.group_key(relative)][relative] = entry
    return found


def _main(members):
    """La photo qui représente le déclic (pas sa petite vidéo)."""
    photos_only = [path for path in members if photos_media.kind(path) != "video"]
    return sorted(photos_only or members)[0]


def _item(path, entry, keep, reason=""):
    extension = os.path.splitext(path)[1].lower()
    return {
        "path": path.replace(os.sep, "/"),
        "size": entry["size"],
        "width": entry.get("w") or None,
        "height": entry.get("h") or None,
        "format": extension.lstrip(".").upper(),
        "taken": entry.get("taken"),
        "keep": keep,
        "reason": reason,
    }


def _group(kind, members, kept, reason):
    """Un groupe : ses déclics (la photo de chacun), celui qu'on garde, et ce qu'on gagne."""
    paths = sorted(members)
    items = [_item(path, entry, path == kept, reason if path == kept else "") for path, entry in members.items()]
    items.sort(key=lambda item: not item["keep"])
    gain = sum(item["size"] for item in items if not item["keep"])
    identifier = hashlib.sha1("|".join(paths).encode()).hexdigest()[:16]
    return {"id": identifier, "kind": kind, "items": items, "gain": gain}


def _exact(declics):
    by_signature = collections.defaultdict(list)
    for key, members in declics.items():
        signature = tuple(sorted(entry["hash"] for entry in members.values()))
        by_signature[signature].append(key)
    found = []
    for keys in by_signature.values():
        if len(keys) < 2:
            continue
        mains = {_main(declics[key]): declics[key][_main(declics[key])] for key in keys}
        kept = min(mains, key=lambda path: (path.startswith(photos.INBOX + os.sep), mains[path]["mtime"], path))
        inbox = [path.startswith(photos.INBOX + os.sep) for path in mains]
        reason = "déjà rangée" if any(inbox) and not all(inbox) else "la plus ancienne"
        found.append(_group("exact", mains, kept, reason))
    return found


def _score(path, entry):
    pixels = (entry.get("w") or 0) * (entry.get("h") or 0)
    density = entry["size"] / pixels if pixels else 0  # plus d'octets par point = moins compressée
    rank = FORMAT_RANK.get("raw" if photos_media.kind(path) == "raw" else os.path.splitext(path)[1].lower(), 0)
    return (pixels, round(density, 2), rank, bool(entry.get("taken")))


def _reason(best, other):
    if best[0] != other[0]:
        return "plus grande définition"
    if best[1] != other[1]:
        return "moins compressée"
    if best[2] != other[2]:
        return "format d'origine"
    if best[3] != other[3]:
        return "a sa date de prise de vue"
    return "versions équivalentes"


def _close(first, second):
    """Deux versions de la même photo, pas deux photos d'une rafale."""
    if bin(int(first["dhash"], 16) ^ int(second["dhash"], 16)).count("1") > NEAR:
        return False
    if first.get("taken") and second.get("taken") and first["taken"] != second["taken"]:
        return False
    same_size = (first.get("w"), first.get("h")) == (second.get("w"), second.get("h"))
    same_kind = os.path.splitext(first["_path"])[1].lower() == os.path.splitext(second["_path"])[1].lower()
    return not (same_size and same_kind and bool(first.get("taken")) == bool(second.get("taken")))


def _buckets(candidates):
    """À 4 bits près, au moins un des 5 morceaux de 13 bits est identique : on ne compare que ceux-là."""
    buckets = collections.defaultdict(list)
    for position, entry in enumerate(candidates):
        value = int(entry["dhash"], 16)
        for chunk in range(5):
            buckets[(chunk, (value >> (chunk * 13)) & 0x1FFF)].append(position)
    return buckets.values()


def _similar(declics, exact_paths):
    candidates = []
    for members in declics.values():
        main = _main(members)
        entry = members[main]
        if entry.get("dhash") and main.replace(os.sep, "/") not in exact_paths:
            candidates.append({**entry, "_path": main})
    parent = list(range(len(candidates)))

    def root(position):
        while parent[position] != position:
            parent[position] = parent[parent[position]]
            position = parent[position]
        return position

    for bucket in _buckets(candidates):
        for left_index, left in enumerate(bucket):
            for right in bucket[left_index + 1 :]:
                if root(left) != root(right) and _close(candidates[left], candidates[right]):
                    parent[root(left)] = root(right)
    clusters = collections.defaultdict(list)
    for position in range(len(candidates)):
        clusters[root(position)].append(candidates[position])
    found = []
    for cluster in clusters.values():
        if len(cluster) < 2:
            continue
        scored = sorted(cluster, key=lambda entry: _score(entry["_path"], entry), reverse=True)
        best, runner = _score(scored[0]["_path"], scored[0]), _score(scored[1]["_path"], scored[1])
        members = {entry["_path"]: entry for entry in cluster}
        found.append(_group("similar", members, scored[0]["_path"], _reason(best, runner)))
    return found


def groups(index):
    declics = _declics(index)
    exact = _exact(declics)
    exact_paths = {item["path"] for group in exact for item in group["items"] if not item["keep"]}
    similar = _similar(declics, exact_paths)
    photo_count = sum(1 for path in index if photos_media.kind(path) == "photo")
    prepared = sum(1 for path, entry in index.items() if photos_media.kind(path) == "photo" and "dhash" in entry)
    return {
        "exact": sorted(exact, key=lambda group: -group["gain"]),
        "similar": sorted(similar, key=lambda group: -group["gain"]),
        "prepared": prepared,
        "photos": photo_count,
    }


# ---------------------------------------------------------------- fusionner
def merge(choices, who=None):
    """`choices` : [{"id", "keep"}]. Les groupes sont recalculés : un choix périmé ou étranger est ignoré.
    Pour chaque déclic qui part, la photo et sa petite vidéo vont ensemble à la corbeille."""
    index = photos._index()
    current = {group["id"]: group for kind in ("exact", "similar") for group in groups(index)[kind]}
    declics = _declics(index)
    base = photos.root_path()
    moved = 0
    for choice in choices:
        group = current.get(str(choice.get("id")))
        keep = str(choice.get("keep") or "")
        if not group or keep not in {item["path"] for item in group["items"]}:
            continue
        for item in group["items"]:
            if item["path"] == keep:
                continue
            for relative in declics[photos_media.group_key(item["path"].replace("/", os.sep))]:
                try:
                    disk_browser.delete(base + "/" + relative.replace(os.sep, "/"), *photos._disks())
                except disk_browser.Refusal:
                    continue
                index.pop(relative, None)
                moved += 1
    photos._save_index(index)
    if moved:
        activity_log.record("file", f"Photos, Ménage : {moved} fichier(s) mis à la corbeille (30 jours)", who)
    return {"moved": moved}


def thumbnail(relative, size=320):
    """L'aperçu d'une photo du dossier : Pillow pour les formats qu'il lit, sinon ffmpeg (HEIC, vidéo), sans
    droits. 320 px pour les listes, 1280 px pour la photo en grand de Trier."""
    size = 1280 if size == 1280 else 320
    real_root = photos.root_real()
    path = os.path.realpath(os.path.join(real_root or "/nulle-part", str(relative)))
    if not real_root or not path.startswith(real_root + os.sep) or not os.path.isfile(path):
        raise disk_browser.Refusal(404, "Photo introuvable")
    if os.path.splitext(path)[1].lower() in disk_browser.IMAGE_EXTENSIONS:
        return disk_browser.thumbnail(path, size)
    info = os.stat(path)
    key = hashlib.sha1(f"{path}|{info.st_mtime_ns}|{info.st_size}|ffmpeg{size}".encode()).hexdigest()
    cache = os.path.join(disk_browser.THUMBNAILS_DIR, key[:2], key + ".jpg")
    if os.path.exists(cache):
        return cache
    try:
        with sandbox.open_input({"entry": path}) as (arguments, descriptors):
            done = sandbox.run(
                ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", *arguments, "-frames:v", "1"]
                + ["-vf", f"scale='min({size},iw)':-2", "-f", "mjpeg", "-q:v", "5", "-"],
                descriptors,
                capture_output=True,
                timeout=60,
            )
    except (OSError, RuntimeError, subprocess.SubprocessError):
        raise disk_browser.Refusal(404, "Pas d'aperçu")
    if done.returncode != 0 or not done.stdout:
        raise disk_browser.Refusal(404, "Pas d'aperçu")
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    with open(cache + ".tmp", "wb") as file:
        file.write(done.stdout)
    os.replace(cache + ".tmp", cache)
    return cache
