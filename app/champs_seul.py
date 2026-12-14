"""Les cases à remplir d'un formulaire PDF (champs « AcroForm ») : le PDF sur l'entrée, leur liste en JSON
sur la sortie. Sans bibliothèque : on lit les objets du fichier (y compris ceux rangés dans des « flux
d'objets » compressés), on garde les annotations « Widget », et on les replace sur leurs pages.

Lancé sans aucun droit par services/papers_forms.py (bac à sable), comme scan_seul.py : ne voit que ce
qu'on lui passe, n'ouvre aucun fichier et n'écrit que sur sa sortie. Un PDF chiffré ou trop tordu donne
simplement une liste vide : on remplit alors à la main, comme avant.
Sortie : [{"page": 1, "kind": "text"|"check"|"signature"|"initials", "name", "x", "y", "width", "height"}] ; positions en fraction
de la page, depuis le haut à gauche (comme l'écran « Remplir et signer »).

Sommaire :
  main : lit le PDF, écrit la liste
  interne : MAX_FIELDS, MAX_INPUT, MAX_STREAM, MAX_OBJECTS, _objects, _stream_objects, _ref, _refs, _inherited, _numbers, _pages, _fields
"""

import json
import re
import sys
import zlib

MAX_FIELDS = 300
MAX_INPUT, MAX_STREAM, MAX_OBJECTS = 30 * 1024**2, 20 * 1024**2, 200_000
OBJECT = re.compile(rb"(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj", re.S)


def _stream_objects(body):
    """Les objets rangés dans un flux d'objets (/Type /ObjStm, compressé)."""
    head = body.split(b"stream", 1)[0]
    data = re.search(rb"stream\r?\n(.*?)\r?\n?endstream", body, re.S)
    first, count = re.search(rb"/First\s+(\d+)", head), re.search(rb"/N\s+(\d+)", head)
    if not (data and first and count) or b"/FlateDecode" not in head:
        return {}
    try:
        raw = zlib.decompressobj().decompress(data.group(1), MAX_STREAM)  # pas de « bombe » : 20 Mo au plus
    except zlib.error:
        return {}
    numbers = [int(value) for value in raw[: int(first[1])].split()]
    pairs = list(zip(numbers[0::2], numbers[1::2]))[: int(count[1])]
    found = {}
    for index, (number, offset) in enumerate(pairs):
        end = pairs[index + 1][1] if index + 1 < len(pairs) else len(raw) - int(first[1])
        found[number] = raw[int(first[1]) + offset : int(first[1]) + end]
    return found


def _objects(data):
    """Numéro -> texte de l'objet (la dernière version l'emporte, comme les mises à jour d'un PDF)."""
    found = {}
    for count, match in enumerate(OBJECT.finditer(data)):
        if count > MAX_OBJECTS:
            break
        body = match.group(3)
        found[int(match.group(1))] = body
        if re.search(rb"/Type\s*/ObjStm", body.split(b"stream", 1)[0]):
            for number, inner in _stream_objects(body).items():
                found.setdefault(number, inner)
    return found


def _ref(body, key):
    found = re.search(rb"/" + key + rb"\s+(\d+)\s+\d+\s+R", body)
    return int(found[1]) if found else None


def _refs(text):
    return [int(number) for number in re.findall(rb"(\d+)\s+\d+\s+R", text)]


def _numbers(body, key):
    found = re.search(rb"/" + key + rb"\s*\[\s*([-+\d.\s]+)\]", body)
    try:
        return [float(value) for value in found[1].split()][:4] if found else None
    except ValueError:
        return None


def _inherited(objects, number, find, depth=0):
    """Une valeur cherchée sur l'objet, sinon sur ses parents (/Parent), comme le veut la norme."""
    body = objects.get(number, b"")
    value = find(body)
    if value is not None or depth > 20:
        return value
    parent = _ref(body, rb"Parent")
    return _inherited(objects, parent, find, depth + 1) if parent is not None else None


def _pages(objects):
    """Les pages dans l'ordre (l'arbre /Pages parcouru depuis sa racine)."""
    roots = [n for n, b in objects.items() if re.search(rb"/Type\s*/Pages\b", b) and _ref(b, rb"Parent") is None]
    order, todo, seen = [], list(roots[:1]), set()
    while todo and len(order) < 2000:
        number = todo.pop(0)
        if number in seen:
            continue
        seen.add(number)
        body = objects.get(number, b"")
        if re.search(rb"/Type\s*/Pages\b", body):
            kids = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S)
            todo = (_refs(kids[1]) if kids else []) + todo
        elif re.search(rb"/Type\s*/Page\b", body):
            order.append(number)
    return order


def _kind(objects, number, name=b""):
    """« text », « check », « signature » (une case de signature du PDF, ou une case de texte qui s'appelle
    « Signature ») ou « initials » (une case de texte « Paraphe », « Initiales ») ; None pour le reste."""
    kind = _inherited(objects, number, lambda b: (re.search(rb"/FT\s*/(Tx|Btn|Sig)\b", b) or [None, None])[1])
    flags = _inherited(objects, number, lambda b: (re.search(rb"/Ff\s+(\d+)", b) or [None, None])[1])
    if kind == b"Btn" and int(flags or 0) & (1 << 16):
        return None  # un bouton-poussoir : rien à remplir
    if kind == b"Tx" and re.search(rb"signat", name or b"", re.I):
        return "signature"
    if kind == b"Tx" and re.search(rb"paraph|initiales|initials", name or b"", re.I):
        return "initials"
    return {b"Tx": "text", b"Btn": "check", b"Sig": "signature"}.get(kind)


def _fields(objects):
    found = []
    for page_index, page in enumerate(_pages(objects), 1):
        body = objects.get(page, b"")
        box = _inherited(objects, page, lambda b: _numbers(b, rb"MediaBox"))
        rotate = _inherited(objects, page, lambda b: (re.search(rb"/Rotate\s+(-?\d+)", b) or [None, None])[1])
        if not box or len(box) < 4 or int(rotate or 0) % 360:
            continue  # page tournée : on laisse remplir à la main
        annots = re.search(rb"/Annots\s*\[(.*?)\]", body, re.S)
        refs = _refs(annots[1]) if annots else _refs(objects.get(_ref(body, rb"Annots"), b""))
        left, bottom, right, top = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
        for number in refs:
            widget = objects.get(number, b"")
            rect = _numbers(widget, rb"Rect")
            name = _inherited(objects, number, lambda b: (re.search(rb"/T\s*\(([^)]{0,80})\)", b) or [None, None])[1])
            kind = _kind(objects, number, name) if re.search(rb"/Subtype\s*/Widget", widget) else None
            if not kind or not rect or len(rect) < 4:
                continue
            x0, y0, x1, y1 = min(rect[0], rect[2]), min(rect[1], rect[3]), max(rect[0], rect[2]), max(rect[1], rect[3])
            found.append(
                {
                    "page": page_index,
                    "kind": kind,
                    "name": (name or b"").decode("latin-1", "replace"),
                    "x": round((x0 - left) / (right - left), 4),
                    "y": round((top - y1) / (top - bottom), 4),
                    "width": round((x1 - x0) / (right - left), 4),
                    "height": round((y1 - y0) / (top - bottom), 4),
                }
            )
    return [f for f in found if 0 <= f["x"] <= 1 and 0 <= f["y"] <= 1 and f["width"] > 0][:MAX_FIELDS]


def main():
    data = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        sys.stdout.write("[]")  # trop gros pour un formulaire : on remplit à la main
        return
    try:
        fields = _fields(_objects(data))
    except (ValueError, IndexError, ZeroDivisionError, RecursionError):
        fields = []
    sys.stdout.write(json.dumps(fields))


if __name__ == "__main__":
    main()
