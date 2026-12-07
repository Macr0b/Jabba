"""Les cases d'un formulaire PDF : lues sans bibliothèque (objets simples ou rangés dans un flux compressé),
replacées sur la page en fraction, les boutons-poussoirs ignorés, un PDF tordu sans planter."""

import json
import os
import subprocess
import sys
import zlib

APP = os.path.join(os.path.dirname(__file__), "..", "app")

PAGE = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Annots [4 0 R 5 0 R 6 0 R] >>"
WIDGETS = {
    4: b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (nom) /Rect [100 650 300 670] /P 3 0 R >>",
    5: b"<< /Type /Annot /Subtype /Widget /FT /Btn /T (accord) /Rect [100 600 112 612] /P 3 0 R >>",
    6: b"<< /Type /Annot /Subtype /Widget /FT /Btn /Ff 65536 /T (imprimer) /Rect [0 0 50 20] >>",
}


def _pdf(compressed=False):
    objects = {1: b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R 5 0 R 6 0 R] >> >>"}
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = PAGE
    if compressed:
        bodies = b""
        header = b""
        for number, body in WIDGETS.items():
            header += b"%d %d " % (number, len(bodies))
            bodies += body + b"\n"
        raw = zlib.compress(header + bodies)
        objects[7] = (
            b"<< /Type /ObjStm /N 3 /First %d /Filter /FlateDecode /Length %d >>\nstream\n"
            % (
                len(header),
                len(raw),
            )
            + raw
            + b"\nendstream"
        )
    else:
        objects.update(WIDGETS)
    out = b"%PDF-1.5\n"
    for number, body in objects.items():
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    return out + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"


def _fields(data):
    code = open(os.path.join(APP, "champs_seul.py")).read()
    done = subprocess.run([sys.executable, "-I", "-c", code], input=data, capture_output=True, check=True)
    return json.loads(done.stdout)


def test_form_fields_are_found_where_they_are():
    for compressed in (False, True):
        found = _fields(_pdf(compressed))
        assert [(f["kind"], f["name"]) for f in found] == [("text", "nom"), ("check", "accord")]
        name = found[0]
        assert (name["page"], name["x"], name["y"]) == (1, round(100 / 600, 4), round(130 / 800, 4))
        assert name["width"] == round(200 / 600, 4) and name["height"] == round(20 / 800, 4)


def test_not_a_form_or_broken():
    assert _fields(b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj") == []
    assert _fields(b"pas un pdf du tout \x00\xff") == []
    assert _fields(_pdf().replace(b"/MediaBox [0 0 600 800]", b"/MediaBox [0 0 600 800] /Rotate 90")) == []


def test_a_hostile_pdf_stays_small():
    """Un flux compressé énorme (« bombe ») est lu 20 Mo au plus ; un fichier trop gros n'est pas lu."""
    bomb = zlib.compress(b"0" * (60 * 1024**2))
    data = b"%PDF-1.5\n7 0 obj\n<< /Type /ObjStm /N 1 /First 4 /Filter /FlateDecode >>\nstream\n" + bomb
    assert _fields(data + b"\nendstream\nendobj\n") == []
    assert _fields(b"%PDF" + b" " * (31 * 1024**2)) == []
