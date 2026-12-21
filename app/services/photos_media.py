"""Photos : ce qu'est un fichier (photo, vidéo, RAW), sa date de prise de vue et son empreinte, sans
programme extérieur. La date est lue dans le fichier lui-même, sans jamais l'exécuter ni le décoder :
- photos (JPEG, HEIC des téléphones, RAW de type TIFF : DNG, CR2, NEF, ARW…) : l'EXIF « DateTimeOriginal » ;
- vidéos (MOV des téléphones, MP4) : la date de création de l'en-tête « mvhd ».
Les fichiers qui vont ensemble (Live Photo : IMG_1234.HEIC + IMG_1234.MOV ; RAW + JPEG du même déclic)
portent le même nom sans extension, dans le même dossier : ils ne sont jamais séparés.

Sommaire :
  PHOTO, RAW, VIDEO        : les extensions reconnues
  kind(name)               : "photo", "raw", "video" ou None (autre fichier : ignoré)
  group_key(path)          : la clé qui lie les fichiers d'un même déclic (dossier + nom sans extension)
  fingerprint(path)        : l'empreinte SHA-256 du contenu (doublons exacts, vérification d'intégrité)
  taken(path)              : la date de prise de vue (datetime), ou None si le fichier n'en dit rien
  interne : _exif_date, _tiff_date, _ifd, _video_date, _boxes
"""

import datetime
import hashlib
import os
import struct

PHOTO = {".jpg", ".jpeg", ".heic", ".heif", ".png", ".gif", ".webp", ".tif", ".tiff", ".avif"}
RAW = {".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2", ".pef", ".srw"}
VIDEO = {".mov", ".mp4", ".m4v", ".3gp", ".avi", ".mkv", ".mts", ".m2ts"}
HEAD = 512 * 1024  # l'EXIF est au début du fichier (JPEG, HEIC des téléphones, RAW) : on n'en lit pas plus
EPOCH_1904 = datetime.datetime(1904, 1, 1)


def kind(name):
    extension = os.path.splitext(name)[1].lower()
    if extension in PHOTO:
        return "photo"
    if extension in RAW:
        return "raw"
    if extension in VIDEO:
        return "video"
    return None


def group_key(path):
    folder, name = os.path.split(path)
    return os.path.join(folder, os.path.splitext(name)[0].lower())


def fingerprint(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def taken(path):
    try:
        if kind(path) == "video":
            return _video_date(path)
        with open(path, "rb") as file:
            return _exif_date(file.read(HEAD))
    except (OSError, ValueError, struct.error):
        return None


def _exif_date(data):
    """Cherche l'en-tête TIFF de l'EXIF (après « Exif\\0\\0 » en JPEG et HEIC, au tout début en RAW)."""
    starts = [0] if data[:4] in (b"II*\x00", b"MM\x00*") else []
    position = data.find(b"Exif\x00\x00")
    while position != -1 and len(starts) < 4:
        starts.append(position + 6)
        position = data.find(b"Exif\x00\x00", position + 6)
    for start in starts:
        found = _tiff_date(data, start)
        if found:
            return found
    return None


def _tiff_date(data, start):
    order = data[start : start + 2]
    if order not in (b"II", b"MM"):
        return None
    endian = "<" if order == b"II" else ">"
    first = struct.unpack_from(endian + "I", data, start + 4)[0]
    main = _ifd(data, start, start + first, endian)
    exif_offset = main.get(0x8769)
    tags = _ifd(data, start, start + exif_offset, endian) if exif_offset else {}
    for tag, where in ((0x9003, tags), (0x9004, tags), (0x0132, main)):  # prise de vue, numérisation, fichier
        offset = where.get(tag)
        if offset is None or start + offset + 19 > len(data):
            continue
        text = data[start + offset : start + offset + 19].decode("ascii", "replace")
        try:
            value = datetime.datetime.strptime(text, "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
        if value.year > 1900:
            return value
    return None


def _ifd(data, start, position, endian):
    """Les étiquettes d'un répertoire TIFF : numéro -> valeur (un nombre, ou l'adresse d'un texte)."""
    if position + 2 > len(data):
        return {}
    count = struct.unpack_from(endian + "H", data, position)[0]
    found = {}
    for index in range(min(count, 512)):
        entry = position + 2 + index * 12
        if entry + 12 > len(data):
            break
        tag, _, _ = struct.unpack_from(endian + "HHI", data, entry)
        found[tag] = struct.unpack_from(endian + "I", data, entry + 8)[0]
    return found


def _video_date(path):
    """La date de l'en-tête « mvhd » (secondes depuis 1904, en UTC), lue boîte par boîte sans tout charger."""
    with open(path, "rb") as file:
        size = os.fstat(file.fileno()).st_size
        for name, body_start, body_end in _boxes(file, 0, size):
            if name != b"moov":
                continue
            for inner, inner_start, _ in _boxes(file, body_start, body_end):
                if inner != b"mvhd":
                    continue
                file.seek(inner_start)
                head = file.read(12)
                version = head[0]
                seconds = struct.unpack(">Q", head[4:12])[0] if version == 1 else struct.unpack(">I", head[4:8])[0]
                if seconds < 86400 * 365:  # 0 ou presque : appareil qui ne remplit pas la date
                    return None
                return EPOCH_1904 + datetime.timedelta(seconds=seconds)
    return None


def _boxes(file, start, end):
    position = start
    while position + 8 <= end:
        file.seek(position)
        header = file.read(8)
        if len(header) < 8:
            return
        length, name = struct.unpack(">I4s", header)
        offset = 8
        if length == 1:
            length = struct.unpack(">Q", file.read(8))[0]
            offset = 16
        elif length == 0:
            length = end - position
        if length < offset:
            return
        yield name, position + offset, min(position + length, end)
        position += length
