"""Remplir et signer : la demande vérifiée, la copie signée (originale intacte), la signature gardée."""

import io
import re
import shutil
import subprocess

import pytest
from PIL import Image
from test_papers import _minimal_pdf, shelf  # noqa: F401 (le décor des papiers)

from services import papers, papers_ocr, papers_sign

SIGNATURE = {"ratio": 3, "strokes": [[[0.1, 0.8], [0.3, 0.2], [0.5, 0.7], [0.9, 0.3]]]}


def test_items_are_checked():
    ok = [{"kind": "text", "page": 1, "x": 0.1, "y": 0.2, "size": 0.02, "text": " Lu et approuvé\n"}]
    assert papers_sign.check_items(ok, 1)[0]["text"] == "Lu et approuvé"
    signature = {"kind": "signature", "page": 1, "x": 0.5, "y": 0.8, "width": 0.3, **SIGNATURE}
    assert papers_sign.check_items([signature], 1)[0]["strokes"][0][0] == [0.1, 0.8]
    for wrong in (
        [],
        [{**ok[0], "page": 2}],
        [{**ok[0], "x": 1.5}],
        [{**ok[0], "kind": "script"}],
        [{**ok[0], "size": True}],
        [{**signature, "strokes": []}],
        [{**signature, "strokes": [[[0, 0]] * 4001]}],
        [{**ok[0], "text": "   "}],  # rien à poser
        [ok[0]] * 61,
    ):
        with pytest.raises(ValueError):
            papers_sign.check_items(wrong, 1)


def test_signed_copy_beside_the_original(shelf, monkeypatch):  # noqa: F811
    if not shutil.which("pdftoppm"):
        pytest.skip("poppler absent")
    tmp_path, mine = shelf
    monkeypatch.setattr(papers_ocr, "thumbnail", lambda path: b"")
    monkeypatch.setattr(papers_sign, "SIGNATURES_FILE", str(tmp_path / "signatures.json"))
    papers.set_root("Mes dossiers/Papiers")
    source = tmp_path / "bail.pdf"
    source.write_bytes(_minimal_pdf("Bail d'habitation entre les parties, fait pour servir et valoir ce que de droit."))
    original = papers.add_file(str(source), "bail.pdf")
    before = open(papers.real_path(original["id"]), "rb").read()
    assert papers_sign.page_count(original["id"]) == 1
    assert papers_sign.page_image(original["id"], 1).startswith(b"\xff\xd8")
    items = [
        {"kind": "text", "page": 1, "x": 0.1, "y": 0.6, "size": 0.03, "text": "Lu et approuvé"},
        {"kind": "check", "page": 1, "x": 0.1, "y": 0.7, "size": 0.03},
        {"kind": "signature", "page": 1, "x": 0.5, "y": 0.8, "width": 0.3, **SIGNATURE},
    ]
    signed = papers_sign.stamp(original["id"], items, "serveur-test")
    assert signed["title"] == "bail (signé)" and signed["id"] != original["id"]
    assert open(papers.real_path(original["id"]), "rb").read() == before  # l'original ne bouge pas
    pdf = open(papers.real_path(signed["id"]), "rb").read()
    info = subprocess.run(["pdfinfo", "-"], input=pdf, capture_output=True).stdout.decode()
    assert re.search(r"Pages:\s+1\n", info) and "612 x 792" in info  # même taille de page
    ink = Image.open(io.BytesIO(papers_sign.page_image(signed["id"], 1))).convert("RGB")
    blue = sum(1 for r, g, b in ink.getdata() if b > r + 40)  # l'encre bleue de la signature et du texte
    assert blue > 500
    with pytest.raises(KeyError):
        papers_sign.page_image(original["id"], 2)


def test_the_signature_is_kept_per_account(tmp_path, monkeypatch):
    monkeypatch.setattr(papers_sign, "SIGNATURES_FILE", str(tmp_path / "signatures.json"))
    assert papers_sign.read_signature("serveur-test") is None
    papers_sign.save_signature("serveur-test", SIGNATURE)
    assert papers_sign.read_signature("serveur-test")["ratio"] == 3
    assert papers_sign.read_signature("serveur-demo") is None  # chacun la sienne
    assert oct((tmp_path / "signatures.json").stat().st_mode)[-3:] == "600"  # privé
    papers_sign.save_signature("serveur-test", None)
    assert papers_sign.read_signature("serveur-test") is None
    with pytest.raises(ValueError):
        papers_sign.save_signature("serveur-test", {"ratio": 3, "strokes": "x"})


def test_the_initials_are_kept_next_to_the_signature(tmp_path, monkeypatch):
    """Le paraphe : gardé à côté de la signature, sans la remplacer ; oublié sans toucher à elle."""
    monkeypatch.setattr(papers_sign, "SIGNATURES_FILE", str(tmp_path / "signatures.json"))
    papers_sign.save_signature("serveur-test", SIGNATURE)
    initials = {"ratio": 2, "strokes": [[[0.1, 0.5], [0.4, 0.2], [0.9, 0.6]]]}
    papers_sign.save_signature("serveur-test", initials, "initials")
    assert papers_sign.read_signature("serveur-test", "initials")["ratio"] == 2
    assert papers_sign.read_signature("serveur-test")["ratio"] == 3
    papers_sign.save_signature("serveur-test", None, "initials")
    assert papers_sign.read_signature("serveur-test", "initials") is None
    assert papers_sign.read_signature("serveur-test") is not None
    with pytest.raises(ValueError):
        papers_sign.read_signature("serveur-test", "tampon")
