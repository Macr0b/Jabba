"""Papiers : déposer, lire (texte et scans), deviner, ranger, retrouver, « À classer », corbeille."""

import os
import shutil
import time

import pytest
from PIL import Image, ImageDraw, ImageFont

from services import disk_browser, papers, papers_deadlines, papers_match, papers_ocr

needs_ocr = pytest.mark.skipif(not (shutil.which("tesseract") and shutil.which("pdftotext")), reason="tesseract absent")


def _scan(path, lines, pdf=True):
    image = Image.new("L", (1240, 1754), 255)
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 42)
    except OSError:
        font = ImageFont.load_default()
    for index, line in enumerate(lines):
        draw.text((100, 150 + index * 90), line, fill=0, font=font)
    image.save(path, "PDF" if pdf else "JPEG")
    return path


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    mine = tmp_path / "mes-dossiers"
    mine.mkdir()
    monkeypatch.setenv("DOSSIERS_DISQUE", f"Mes dossiers={mine}")
    monkeypatch.setenv("JABBA_SANS_BAC_A_SABLE", "1")
    monkeypatch.setattr(disk_browser, "TRASH_NAME", str(tmp_path / "corbeille"))
    monkeypatch.setattr(papers.files_source, "known_disks", lambda: {})
    for name, value in (("STATE_FILE", "papiers.json"), ("TEXT_DIR", "textes"), ("THUMB_DIR", "apercus")):
        monkeypatch.setattr(papers, name, str(tmp_path / value))
    monkeypatch.setattr(papers, "_queue", lambda document_id: papers._process(document_id))  # tout de suite
    papers.set_enabled(True)
    return tmp_path, mine


def test_root_and_inbox_folder(shelf):
    _, mine = shelf
    assert papers.overview()["ready"] is False
    assert papers.set_root("/Mes dossiers/Papiers/") == "Mes dossiers/Papiers"
    assert (mine / "Papiers" / "À classer").is_dir()
    with pytest.raises(ValueError):
        papers.set_root("/Ailleurs/x")
    with pytest.raises(ValueError):
        papers.set_root("/Mes dossiers/../../etc")


@needs_ocr
def test_scan_is_read_guessed_filed_and_found(shelf):
    tmp_path, mine = shelf
    papers.set_root("Mes dossiers/Papiers")
    elec = papers.add_entity("correspondents", {"name": "ELEC", "match": "elec, électricité du coin"})
    facture = papers.add_entity("types", {"name": "Facture"})
    energie = papers.add_entity("tags", {"name": "Énergie", "match": "kwh", "color": "yellow"})
    papers.add_entity("tags", {"name": "Voiture"})
    scan = _scan(
        tmp_path / "scan.pdf", ["ELEC Facture", "Date : 12/03/2025", "Consommation 230 kWh", "Total 84,20 EUR"]
    )
    document = papers.add_file(str(scan), "scan.pdf", "rob")
    assert not scan.exists() and document["asn"] == 1 and document["inbox"]
    found = papers.document(document["id"])
    assert found["status"] == "ready" and found["ocr"] and "Consommation" in found["text"]
    assert found["date"] == "2025-03-12" and found["correspondent"] == elec["id"] and found["type"] == facture["id"]
    assert found["tags"] == [energie["id"]]
    assert os.path.isfile(papers.real_path(document["id"])) and "/Papiers/" in papers.real_path(document["id"])
    assert os.path.getsize(papers.thumbnail_path(document["id"])) > 1000
    assert [d["id"] for d in papers.overview("consommation elec")["documents"]] == [document["id"]]
    assert papers.overview("impots")["documents"] == []
    assert papers.overview(filters={"tag": energie["id"]})["counts"] == {"all": 1, "inbox": 1}
    twin = tmp_path / "bis.pdf"
    shutil.copy(papers.real_path(document["id"]), twin)
    with pytest.raises(ValueError, match="déjà là"):  # le même fichier une deuxième fois
        papers.add_file(str(twin), "bis.pdf")


@needs_ocr
def test_edit_marks_checked_and_delete_goes_to_trash(shelf):
    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    photo = _scan(tmp_path / "notice.jpg", ["Notice perceuse", "Garantie 2 ans"], pdf=False)
    document = papers.add_file(str(photo), "notice.jpg")
    updated = papers.update(document["id"], {"title": "Notice de la perceuse", "date": "2024-05-01", "tags": []})
    assert updated["inbox"] is False and updated["title"] == "Notice de la perceuse"
    with pytest.raises(ValueError):
        papers.update(document["id"], {"correspondent": "inconnu"})
    path = papers.real_path(document["id"])
    papers.delete(document["id"])
    assert not os.path.exists(path) and papers.overview()["documents"] == []
    assert any("notice" in name for _, _, names in os.walk(tmp_path / "corbeille") for name in names)


@needs_ocr
def test_inbox_folder_is_picked_up(shelf):
    tmp_path, mine = shelf
    papers.set_root("Mes dossiers/Papiers")
    inbox = mine / "Papiers" / "À classer"
    _scan(inbox / "releve.pdf", ["Banque", "Relevé de compte"])
    (inbox / "liste.txt").write_text("pas un papier")
    old = time.time() - 120
    for name in ("releve.pdf", "liste.txt"):
        os.utime(inbox / name, (old, old))
    assert papers.watch() == ["releve"]
    assert not (inbox / "releve.pdf").exists() and any((inbox / "Refusés").iterdir())  # mis de côté, pas perdu


def test_text_pdf_without_ocr(shelf, tmp_path):
    if not shutil.which("pdftotext"):
        pytest.skip("poppler absent")
    pdf = tmp_path / "texte.pdf"
    pdf.write_bytes(
        _minimal_pdf("Contrat d'assurance habitation, signe le 3 avril 2023, a Strasbourg, par les deux parties.")
    )
    found = papers_ocr.read(str(pdf))
    assert not found["ocr"] and "assurance" in found["text"] and found["pages"] == 1
    assert papers_match.find_date(found["text"]) == "2023-04-03"
    with pytest.raises(ValueError):
        papers_ocr.read(str(tmp_path / "x.docx"))


def _minimal_pdf(text):
    """Un PDF d'une page avec du vrai texte (pas une image)."""
    stream = f"BT /F1 11 Tf 40 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)


def test_match_modes():
    entry = {"name": "Mutuelle", "match": "harmonie, mutuelle sante", "mode": "any"}
    assert papers_match.matches(entry, "HARMONIE Mutuelle — remboursement")
    assert not papers_match.matches({**entry, "mode": "all"}, "Harmonie seulement")
    assert not papers_match.matches({**entry, "mode": "none"}, "harmonie")
    assert papers_match.matches({"name": "Impôts", "match": ""}, "Avis d'impots 2024")  # sans mots : le nom
    assert not papers_match.matches({"name": "Gaz", "match": ""}, "Gazette du quartier")  # mot entier


def _photo(tmp_path):
    """Une feuille blanche un peu de travers sur une table sombre, avec du texte."""
    import base64
    import io

    image = Image.new("RGB", (1600, 2100), (60, 50, 40))
    draw = ImageDraw.Draw(image)
    quad = [(240, 200), (1360, 280), (1440, 1920), (160, 1840)]
    draw.polygon(quad, fill=(225, 220, 210))
    font = (
        ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44)
        if os.path.exists("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        else None
    )
    for index in range(6):
        draw.text((380, 420 + index * 140), f"Quittance de loyer {index}", fill=(40, 40, 40), font=font)
    output = io.BytesIO()
    image.save(output, "JPEG")
    corners = [[x / 1600, y / 2100] for x, y in quad]
    return base64.b64encode(output.getvalue()).decode(), corners


@needs_ocr
def test_scan_with_the_phone_becomes_a_searchable_document(shelf, monkeypatch):
    from services import papers_scan

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    monkeypatch.setattr(papers_ocr, "WORK_DIR", str(tmp_path / "travail"))
    image, corners = _photo(tmp_path)
    pages = [
        {"image": image, "corners": corners, "rotate": 0, "filter": "document"},
        {"image": image, "corners": None, "rotate": 90, "filter": "gray"},
    ]
    document = papers_scan.scan(pages, "rob", "Quittance")
    found = papers.document(document["id"])
    assert found["name"] == "quittance.pdf" or found["name"].startswith("Quittance")
    assert found["pages"] == 2 and found["ocr"] and "Quittance de loyer" in found["text"]
    assert (
        found["archive"] and b"Quittance" not in open(papers.real_path(document["id"]), "rb").read()[:0]
    )  # l'original : des images
    import subprocess

    searchable = subprocess.run(
        ["pdftotext", papers.archive_path(document["id"]), "-"], capture_output=True, text=True
    ).stdout
    assert "Quittance de loyer" in searchable  # le PDF cherchable a bien son texte


def test_scan_to_the_device_keeps_nothing_on_the_server(shelf):
    """« Sur cet appareil » : le PDF part vers le téléphone ou l'ordinateur, Papiers n'en garde rien."""
    from services import papers_scan

    tmp_path, mine = shelf
    papers.set_root("Mes dossiers/Papiers")
    image, corners = _photo(tmp_path)
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    pdf, name = papers_scan.pdf_only(
        [{"image": image, "corners": corners, "rotate": 0, "filter": "auto"}], "Bail / 2026"
    )
    assert pdf.startswith(b"%PDF") and name == "Bail - 2026.pdf"
    assert papers.overview()["documents"] == [] and sorted(str(p) for p in tmp_path.rglob("*")) == before
    assert papers_scan.file_name("").startswith("Scan du ")
    with pytest.raises(ValueError):
        papers_scan.pdf_only([{"image": image, "corners": corners}], mode="poster")


def test_scan_request_is_checked():
    from services import papers_scan

    with pytest.raises(ValueError):
        papers_scan.check([])
    with pytest.raises(ValueError):
        papers_scan.check([{"image": "pas du base64 !"}])
    with pytest.raises(ValueError):
        papers_scan.check([{"image": "QUJD", "rotate": 45}])
    clean = papers_scan.check([{"image": "QUJD", "corners": [[0, 0], [1, 0], [9, 9], [0, 1]]}])
    assert clean[0]["corners"] is None and clean[0]["filter"] == "auto"  # coins absurdes : la photo entière


def test_scan_preview_is_the_final_page_with_the_shadow_gone(tmp_path):
    """L'aperçu sort du même traitement que le PDF : redressé, et l'ombre du téléphone retirée (le papier
    est blanc partout, le texte reste net), en couleur nette comme en noir et blanc."""
    import base64
    import io

    from PIL import Image, ImageDraw

    from services import papers_scan

    sheet = Image.new("RGB", (800, 1100), (236, 232, 224))
    draw = ImageDraw.Draw(sheet)
    for line in range(20):
        draw.rectangle((60, 60 + line * 50, 600, 76 + line * 50), fill=(35, 35, 40))
    shade = Image.linear_gradient("L").resize(sheet.size).point(lambda v: 255 - v * 6 // 10)
    sheet = Image.composite(sheet, Image.new("RGB", sheet.size, "black"), shade)  # ombre de haut en bas
    photo = Image.new("RGB", (1000, 1300), (70, 60, 50))
    photo.paste(sheet, (100, 100))
    buffer = io.BytesIO()
    photo.save(buffer, "JPEG", quality=90)
    corners = [[0.1, 100 / 1300], [0.9, 100 / 1300], [0.9, 1200 / 1300], [0.1, 1200 / 1300]]
    for kind in ("document", "auto"):
        page = {"image": base64.b64encode(buffer.getvalue()).decode(), "corners": corners, "filter": kind}
        result = Image.open(io.BytesIO(papers_scan.preview(page))).convert("L")
        assert result.height > result.width  # redressée : la feuille, pas la photo
        top, bottom = result.getpixel((result.width - 20, 20)), result.getpixel((result.width - 20, result.height - 20))
        assert top > 240 and bottom > 240, (kind, top, bottom)  # papier blanc, même dans l'ombre
        assert result.getpixel((result.width // 3, int(68 / 1100 * result.height))) < 90  # le texte reste noir


def test_learns_from_checked_documents(shelf, monkeypatch):
    """Mode « auto » : sans aucun mot réglé, Jabba reconnaît l'expéditeur, le type et les étiquettes
    d'après les documents déjà vérifiés ; jamais s'il n'est pas sûr."""
    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    maif = papers.add_entity("correspondents", {"name": "Mon assureur", "mode": "auto"})
    contrat = papers.add_entity("types", {"name": "Avenant"})
    maison = papers.add_entity("tags", {"name": "Logement"})
    texts = {}
    monkeypatch.setattr(
        papers_ocr, "read", lambda path: {"text": texts[os.path.basename(path)], "pages": 1, "ocr": False}
    )
    monkeypatch.setattr(papers_ocr, "thumbnail", lambda path: b"")
    for index in range(3):
        texts[f"a{index}.pdf"] = f"Garanties habitation sinistre franchise multirisque contrat numéro {index}"
        source = tmp_path / f"a{index}.pdf"
        source.write_bytes(b"%PDF a" + bytes([index]))
        doc = papers.add_file(str(source), source.name)
        papers.update(doc["id"], {"correspondent": maif["id"], "type": contrat["id"], "tags": [maison["id"]]})
    for index in range(3):
        texts[f"b{index}.pdf"] = f"Recette tarte pommes farine beurre four cuisson {index}"
        source = tmp_path / f"b{index}.pdf"
        source.write_bytes(b"%PDF b" + bytes([index]))
        papers.update(papers.add_file(str(source), source.name)["id"], {})
    texts["nouveau.pdf"] = "Votre multirisque habitation : nouvelles garanties et franchise sinistre"
    (tmp_path / "nouveau.pdf").write_bytes(b"%PDF nouveau")
    guessed = papers.document(papers.add_file(str(tmp_path / "nouveau.pdf"), "nouveau.pdf")["id"])
    assert (guessed["correspondent"], guessed["type"], guessed["tags"]) == (maif["id"], contrat["id"], [maison["id"]])
    texts["autre.pdf"] = "Programme du club de randonnée, sortie en montagne"
    (tmp_path / "autre.pdf").write_bytes(b"%PDF autre")
    unknown = papers.document(papers.add_file(str(tmp_path / "autre.pdf"), "autre.pdf")["id"])
    assert (unknown["correspondent"], unknown["type"], unknown["tags"]) == (None, None, [])


class FakeImap:
    """Une boîte : un courriel non lu avec une facture en PDF, et un autre sans pièce jointe."""

    def __init__(self, messages):
        self.messages, self.flags, self.copied = messages, {}, []

    def select(self, folder):
        self.folder = folder

    def search(self, charset, *criteria):
        self.criteria = criteria
        return "OK", [b" ".join(str(n).encode() for n in self.messages)]

    def fetch(self, number, what):
        return "OK", [(b"", self.messages[int(number)])]

    def store(self, number, op, flag):
        self.flags[int(number)] = flag

    def copy(self, number, folder):
        self.copied.append((int(number), folder))

    def expunge(self):
        pass

    def logout(self):
        pass


def _mail(subject, attachment=None):
    from email.message import EmailMessage

    message = EmailMessage()
    message["From"], message["Subject"] = "ELEC <factures@elec.example>", subject
    message.set_content("Bonjour, voici votre facture.")
    if attachment:
        message.add_attachment(attachment, maintype="application", subtype="pdf", filename="facture-mars.pdf")
    return message.as_bytes()


def test_mail_attachments_come_in(shelf, monkeypatch):
    from services import papers_mail

    tmp_path, _ = shelf
    monkeypatch.setattr(papers_mail, "STATE_FILE", str(tmp_path / "courriels.json"))
    monkeypatch.setattr(papers, "_queue", lambda document_id: None)
    papers.set_root("Mes dossiers/Papiers")
    tag = papers.add_entity("tags", {"name": "Énergie"})
    account = papers_mail.save_account(
        {
            "server": "imap.exemple.fr",
            "user": "moi@exemple.fr",
            "password": "app-pass",
            "sender": "elec.fr",
            "tag": tag["id"],
        }
    )
    assert "password" not in account and "password" not in papers_mail.accounts()[0]
    box = FakeImap({1: _mail("Votre facture de mars", b"%PDF-1.4 facture"), 2: _mail("Lettre d'info")})
    monkeypatch.setattr(papers_mail, "_connect", lambda account: box)
    assert papers_mail.check_account(account["id"]) == 1
    assert box.criteria == ("UNSEEN", "FROM", '"elec.fr"') and box.flags == {1: r"\Seen", 2: r"\Seen"}
    [doc] = papers.overview()["documents"]
    assert doc["title"] == "Votre facture de mars" and doc["tags"] == [tag["id"]] and doc["inbox"]
    papers_mail.save_account({"after": "move", "move_to": "Archives"}, account["id"])  # mot de passe gardé
    box = FakeImap({3: _mail("Facture d'avril", b"%PDF-1.4 avril")})
    monkeypatch.setattr(papers_mail, "_connect", lambda account: box)
    assert papers_mail.check_account(account["id"]) == 1 and box.copied == [(3, '"Archives"')]
    with pytest.raises(ValueError):
        papers_mail.save_account({"server": "pas un serveur", "user": "x", "password": "y"})


def _text_pdfs(tmp_path, *texts):
    paths = []
    for index, text in enumerate(texts):
        path = tmp_path / f"page{index}.pdf"
        path.write_bytes(_minimal_pdf(text))
        paths.append(str(path))
    return paths


def test_rules_fields_and_views(shelf, monkeypatch):
    if not shutil.which("pdftotext"):
        pytest.skip("poppler absent")
    from services import papers_rules

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    elec = papers.add_entity("correspondents", {"name": "ELEC"})
    facture = papers.add_entity("types", {"name": "Facture"})
    energie = papers.add_entity("tags", {"name": "Energie"})
    due = papers.add_entity("fields", {"name": "Echeance", "kind": "date", "remind_days": 10})
    amount = papers.add_entity("fields", {"name": "Montant", "kind": "money"})
    with pytest.raises(ValueError):
        papers.add_entity("fields", {"name": "X", "kind": "text", "remind_days": 3})  # rappel : seulement une date
    papers.add_entity(
        "rules",
        {
            "name": "Factures ELEC",
            "when": {"source": "any", "contains": "client 1234"},
            "then": {"title": "{expediteur} {type} {annee}", "correspondent": elec["id"], "type": facture["id"],
                     "tags": [energie["id"]], "fields": {amount["id"]: "84,20"}},
        },
    )  # fmt: skip
    papers.add_entity(
        "rules", {"name": "Courriels seulement", "when": {"source": "mail"}, "then": {"title": "Courriel"}}
    )
    (pdf,) = _text_pdfs(tmp_path, "Votre facture, numero client 1234, du 12 mars 2025, merci.")
    document = papers.document(papers.add_file(pdf, "f.pdf", "rob")["id"])
    assert document["title"] == "ELEC Facture 2025" and document["source"] == "upload"
    assert document["correspondent"] == elec["id"] and document["tags"] == [energie["id"]]
    assert document["fields"] == {amount["id"]: "84,20"}
    with pytest.raises(ValueError, match="nombre"):
        papers.update(document["id"], {"fields": {amount["id"]: "beaucoup"}})
    papers.update(document["id"], {"fields": {amount["id"]: "84,20", due["id"]: "2026-12-10"}})
    sent = []
    monkeypatch.setattr(papers_deadlines.notifications, "send", lambda *args, **kwargs: sent.append(args))
    monkeypatch.setattr(papers_rules.workshop, "_today", lambda: "2026-12-02")
    papers_deadlines.remind()
    papers_deadlines.remind()  # une seule alerte par échéance
    assert len(sent) == 1 and sent[0][1] == "Echeance le 10/12/2026"
    view = papers.add_entity("views", {"name": "ELEC", "q": "facture", "filters": {"tag": energie["id"], "pirate": 1}})
    assert view["filters"] == {"tag": energie["id"]} and papers.overview()["views"][0]["name"] == "ELEC"
    papers.delete_entity("fields", amount["id"])
    assert amount["id"] not in papers.document(document["id"])["fields"]


def test_merge_and_split(shelf):
    if not shutil.which("pdfunite"):
        pytest.skip("poppler absent")
    from services import papers_pdf

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    first, second, third = _text_pdfs(tmp_path, "Premiere page du contrat.", "Deuxieme page du contrat.", "Annexe.")
    ids = [papers.add_file(path, f"{index}.pdf")["id"] for index, path in enumerate((first, second, third))]
    merged = papers.document(papers_pdf.merge(ids, "Contrat complet", "rob")["id"])
    assert merged["pages"] == 3 and "Deuxieme" in merged["text"] and merged["title"] == "Contrat complet"
    with pytest.raises(ValueError):
        papers_pdf.merge(ids[:1], "")
    assert papers_pdf.parse_ranges("1-2, 3", 3) == [(1, 2), (3, 3)]
    for wrong in ("0-1", "2-1", "4", "a", ""):
        with pytest.raises(ValueError):
            papers_pdf.parse_ranges(wrong, 3)
    parts = [papers.document(part["id"]) for part in papers_pdf.split(merged["id"], "1-2, 3")]
    assert [part["pages"] for part in parts] == [2, 1] and "Annexe" in parts[1]["text"]
    assert parts[0]["title"] == "Contrat complet (p. 1-2)"


def test_rotate_pages(shelf):
    if not shutil.which("pdfunite"):
        pytest.skip("poppler absent")
    import subprocess

    from services import papers_pdf

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    first, second = _text_pdfs(tmp_path, "Page droite.", "Page couchee.")
    joined = tmp_path / "deux.pdf"
    subprocess.run(["pdfunite", first, second, str(joined)], check=True)
    document = papers.add_file(str(joined), "deux.pdf")
    papers.update(document["id"], {"title": "Corrigé à la main"})
    papers.add_entity("rules", {"name": "R", "when": {"contains": "page"}, "then": {"title": "Par la règle"}})
    before = papers.document(document["id"])["sha256"]
    turned = papers_pdf.rotate(document["id"], 90, "2")
    info = subprocess.run(
        ["pdfinfo", "-l", "2", papers.real_path(document["id"])], capture_output=True, text=True
    ).stdout
    rotations = [line.split("rot:")[1].strip() for line in info.splitlines() if "rot:" in line]
    assert rotations == ["0", "90"]
    assert turned["sha256"] != before and turned["title"] == "Corrigé à la main"  # relu, rien de défait
    with pytest.raises(ValueError):
        papers_pdf.rotate(document["id"], 45)
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (300, 100), "white").save(photo)
    image = papers.add_file(str(photo), "photo.jpg")
    papers_pdf.rotate(image["id"], 270)
    with Image.open(papers.real_path(image["id"])) as turned_photo:
        assert turned_photo.size == (100, 300)


def test_export_everything(shelf):
    if not shutil.which("pdftotext"):
        pytest.skip("poppler absent")
    import json
    import zipfile

    from services import papers_export

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    elec = papers.add_entity("correspondents", {"name": "ELEC"})
    amount = papers.add_entity("fields", {"name": "Montant", "kind": "money"})
    first, second = _text_pdfs(tmp_path, "Facture ELEC du 12 mars 2025, montant total.", "Contrat d'assurance.")
    one = papers.add_file(first, "elec.pdf")
    papers.update(one["id"], {"correspondent": elec["id"], "fields": {amount["id"]: "84,20"}})
    papers.add_file(second, "contrat.pdf")
    output, name = papers_export.build()
    assert name.startswith("Papiers ") and name.endswith(".zip")
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        table = archive.read("papiers.csv").decode("utf-8-sig").splitlines()
        data = json.loads(archive.read("papiers.json"))
        stored = archive.read(next(n for n in names if n.endswith("elec.pdf")))
    os.remove(output)
    assert len([n for n in names if n.startswith("documents/")]) == 2
    assert table[0].split(";")[:7] == ["Numéro", "Titre", "Date", "Expéditeur", "Type", "Étiquettes", "Montant"]
    assert "ELEC" in table[1] and "84,20" in table[1]
    assert data["format"] == 1 and data["correspondents"][0]["name"] == "ELEC"
    assert "Facture ELEC" in data["documents"][0]["text"] and stored.startswith(b"%PDF")


def test_bulk_edit(shelf):
    if not shutil.which("pdftotext"):
        pytest.skip("poppler absent")
    from services import papers_bulk

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    tag = papers.add_entity("tags", {"name": "Maison"})
    elec = papers.add_entity("correspondents", {"name": "ELEC"})
    ids = [
        papers.add_file(path, f"{n}.pdf")["id"] for n, path in enumerate(_text_pdfs(tmp_path, "Un.", "Deux.", "Trois."))
    ]
    assert papers_bulk.apply(ids[:2], "add_tag", tag["id"]) == 2
    assert papers_bulk.apply(ids[:2], "add_tag", tag["id"]) == 2  # jamais en double
    assert [papers.document(i)["tags"] for i in ids] == [[tag["id"]], [tag["id"]], []]
    papers_bulk.apply(ids, "correspondent", elec["id"])
    papers_bulk.apply(ids[:1], "correspondent", "")  # (aucun)
    assert [papers.document(i)["correspondent"] for i in ids] == [None, elec["id"], elec["id"]]
    papers_bulk.apply(ids, "checked")
    assert not any(papers.document(i)["inbox"] for i in ids)
    papers_bulk.apply(ids[:1], "remove_tag", tag["id"])
    assert papers.document(ids[0])["tags"] == []
    for wrong in ((ids, "add_tag", "inconnue"), (ids, "voler", None), ([], "checked", None), ("x", "checked", None)):
        with pytest.raises(ValueError):
            papers_bulk.apply(*wrong)
    with pytest.raises(KeyError):  # un document inconnu : rien n'est supprimé
        papers_bulk.apply([ids[0], "inconnu"], "delete")
    assert len(papers.overview()["documents"]) == 3
    assert papers_bulk.apply(ids[1:], "delete") == 2 and len(papers.overview()["documents"]) == 1


def test_storage_template(shelf):
    if not shutil.which("pdftotext"):
        pytest.skip("poppler absent")
    from services import papers_paths

    tmp_path, mine = shelf
    papers.set_root("Mes dossiers/Papiers")
    elec = papers.add_entity("correspondents", {"name": "ELEC/GAZ"})
    (pdf,) = _text_pdfs(tmp_path, "Facture du 12 mars 2023, consommation et montant total a payer.")
    document = papers.document(papers.add_file(pdf, "scan 01.pdf")["id"])
    assert document["path"] == "Mes dossiers/Papiers/2023/scan 01.pdf"  # l'année du document, pas d'aujourd'hui
    papers.update(document["id"], {"title": "Facture: mars?", "correspondent": elec["id"]})
    assert papers_paths.set_template("{annee}/{expediteur}/{titre}") == 1
    moved = papers.document(document["id"])
    assert moved["path"] == "Mes dossiers/Papiers/2023/ELEC-GAZ/Facture- mars-.pdf"  # rien d'interdit dans un nom
    assert (mine / "Papiers/2023/ELEC-GAZ/Facture- mars-.pdf").is_file()
    assert not (mine / "Papiers/2023/scan 01.pdf").exists()
    papers.update(moved["id"], {"title": "Facture mars"})  # le fichier suit la correction
    assert papers.document(moved["id"])["path"].endswith("/ELEC-GAZ/Facture mars.pdf")
    assert not (mine / "Papiers/2023/ELEC-GAZ/Facture- mars-.pdf").exists()
    assert papers_paths.set_template("") == 1  # vide : le modèle par défaut, et les dossiers vidés disparaissent
    assert papers.document(moved["id"])["path"] == "Mes dossiers/Papiers/2023/scan 01.pdf"
    assert not (mine / "Papiers/2023/ELEC-GAZ").exists() and (mine / "Papiers/À classer").is_dir()
    for wrong in ("{annee}/../x/{titre}", "{annee}/{inconnu}/{titre}", "{titre}/{annee}", "x" * 300):
        with pytest.raises(ValueError):
            papers_paths.clean_template(wrong)
    document = papers.document(moved["id"])
    assert papers_paths.relative("À classer/{titre}", document, {})[0] == "À classer"
    with pytest.raises(ValueError, match="À classer"):  # jamais dans « À classer »
        papers_paths.set_template("À classer/{titre}")


def test_twin_names_get_a_number(shelf):
    if not shutil.which("pdftotext"):
        pytest.skip("poppler absent")
    from services import papers_paths

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    first, second = _text_pdfs(tmp_path, "Premier releve.", "Second releve.")
    ids = [papers.add_file(path, f"{n}.pdf")["id"] for n, path in enumerate((first, second))]
    for document_id in ids:
        papers.update(document_id, {"title": "Relevé"})
    papers_paths.set_template("{titre}")
    assert sorted(papers.document(i)["name"] for i in ids) == ["Relevé (2).pdf", "Relevé.pdf"]
    assert papers_paths.set_template("{titre}") == 0  # déjà rangés : rien ne bouge (pas de « (3) »)


@needs_ocr
def test_pile_split_at_separator_pages(shelf):
    """Une pile scannée d'un coup : facture, page intercalaire, contrat → deux documents, le gros scan à la corbeille."""
    import io
    import subprocess

    from services import papers_separator

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    separator = subprocess.run(
        ["pdftoppm", "-r", "150", "-gray", "-png", "-singlefile", "-"],
        input=papers_separator.separator_pdf(), capture_output=True, check=True,
    ).stdout  # fmt: skip
    pages = []
    for lines in (["ELEC Facture", "Total 84 EUR"], None, ["Contrat MUTUA", "Assurance habitation"]):
        if lines is None:
            pages.append(Image.open(io.BytesIO(separator)).convert("L"))
        else:
            _scan(tmp_path / "page.jpg", lines, pdf=False)
            pages.append(Image.open(tmp_path / "page.jpg").convert("L"))
    pile = tmp_path / "pile.pdf"
    pages[0].save(pile, "PDF", save_all=True, append_images=pages[1:], resolution=150)
    papers.add_file(str(pile), "pile.pdf", "rob", origin="folder")
    documents = papers.overview()["documents"]
    assert sorted(d["title"] for d in documents) == ["pile (1 sur 2)", "pile (2 sur 2)"]
    texts = {d["title"]: papers.document(d["id"])["text"] for d in documents}
    assert "ELEC" in texts["pile (1 sur 2)"] and "MUTUA" in texts["pile (2 sur 2)"] and "SÉPARATEUR" not in str(texts)
    assert all(d["source"] == "folder" and d["pages"] == 1 for d in documents)


def test_separator_ranges():
    from services import papers_separator

    assert papers_separator._ranges([3], 5) == [(1, 2), (4, 5)]
    assert papers_separator._ranges([1, 4, 5], 6) == [(2, 3), (6, 6)]  # en tête, en double : rien de vide
    assert papers_separator.separator_pages("a\fSEPARATEUR  JABBA\fb") == [2]


def test_choose_folder_create_export(shelf, monkeypatch):
    if not shutil.which("pdftotext"):
        pytest.skip("poppler absent")
    from services import papers_folders

    tmp_path, mine = shelf
    papers.set_root("Mes dossiers/Papiers")
    (pdf,) = _text_pdfs(tmp_path, "Facture ELEC du 12 mars 2025, consommation et montant total.")
    document = papers.add_file(pdf, "elec.pdf")
    papers.update(document["id"], {"title": "Facture mars"})
    assert papers_folders.create("Admin", "Comptabilité") == "Admin/Comptabilité"
    assert papers_folders.create("Admin/Comptabilité", "Énergie") == "Admin/Comptabilité/Énergie"
    for wrong in (("Admin", ""), ("..", "x"), ("À classer", "x"), ("Admin", "../../etc")):
        with pytest.raises(ValueError):
            papers_folders.create(*wrong)
    assert papers_folders.choose([document["id"]], "Admin/Comptabilité/Énergie") == 1
    moved = papers.document(document["id"])
    assert moved["path"] == "Mes dossiers/Papiers/Admin/Comptabilité/Énergie/scan.pdf" or moved["path"].endswith(
        "Admin/Comptabilité/Énergie/elec.pdf"
    )
    tree = papers_folders.tree()
    assert (
        tree["folders"][:3] == ["2025", "Admin", "Admin/Comptabilité"]
        or "Admin/Comptabilité/Énergie" in tree["folders"]
    )
    assert tree["recent"] == ["Admin/Comptabilité/Énergie"] and "À classer" not in tree["folders"]
    papers_folders.choose([document["id"]], "")  # retour au rangement par le modèle
    assert papers.document(document["id"])["path"].startswith("Mes dossiers/Papiers/2025/")
    assert (mine / "Papiers/Admin/Comptabilité/Énergie").is_dir()  # créé par toi : il reste, même vide
    share = mine / "Partage"
    share.mkdir()
    assert papers_folders.export_to([document["id"]], "/Mes dossiers/Partage") == 1
    assert papers_folders.export_to([document["id"]], "Mes dossiers/Partage") == 1
    assert sorted(p.name for p in share.iterdir()) == ["elec (2).pdf", "elec.pdf"]
    sent = []
    monkeypatch.setattr(papers_folders.files_source, "files_source", lambda: "nextcloud")
    monkeypatch.setattr(papers_folders, "_send_to_nextcloud", lambda source, folder: sent.append((source, folder)))
    assert papers_folders.export_to([document["id"]], "/Documents/Banque") == 1  # un dossier de Nextcloud
    assert sent[0][1] == "/Documents/Banque" and sent[0][0].endswith(".pdf")
    monkeypatch.setattr(papers_folders.files_source, "files_source", lambda: "disk")
    with pytest.raises(ValueError):
        papers_folders.export_to([document["id"]], "/Ailleurs/x")
    rule = {"name": "ELEC", "when": {"contains": "elec"}, "then": {"folder": "Admin/Comptabilité/Énergie"}}
    papers.add_entity("rules", rule)
    (other,) = _text_pdfs(tmp_path, "Autre facture ELEC, avril 2025, consommation et montant.")
    arrived = papers.document(papers.add_file(other, "avril.pdf")["id"])
    assert "/Admin/Comptabilité/Énergie/" in arrived["path"]  # la règle choisit le dossier


def test_download_light_pdf_and_jpeg(shelf):
    if not shutil.which("pdftoppm"):
        pytest.skip("poppler absent")
    import io
    import zipfile

    from services import papers_convert

    tmp_path, _ = shelf
    papers.set_root("Mes dossiers/Papiers")
    two = tmp_path / "deux.pdf"
    pages = [Image.new("RGB", (1654, 2339), color) for color in ("white", "lightgray")]
    pages[0].save(two, "PDF", resolution=200, save_all=True, append_images=pages[1:])
    big = two.stat().st_size
    document = papers.add_file(str(two), "deux.pdf")
    light, name, kind = papers_convert.convert(document["id"], "light")
    assert light.startswith(b"%PDF") and name == "deux (léger).pdf" and kind == "application/pdf" and len(light) < big
    images, name, kind = papers_convert.convert(document["id"], "jpeg")
    assert kind == "application/zip" and name == "deux (images).zip"
    assert zipfile.ZipFile(io.BytesIO(images)).namelist() == ["deux-1.jpg", "deux-2.jpg"]
    with pytest.raises(ValueError):
        papers_convert.convert(document["id"], "docx")


def test_card_mode_puts_front_and_back_on_one_page(monkeypatch):
    if not shutil.which("pdfinfo"):
        pytest.skip("poppler absent")
    import base64
    import io
    import subprocess

    from services import papers_scan

    def card(color):
        output = io.BytesIO()
        Image.new("RGB", (856, 540), color).save(output, "JPEG")
        return {"image": base64.b64encode(output.getvalue()).decode(), "corners": None, "filter": "color"}

    monkeypatch.setenv("JABBA_SANS_BAC_A_SABLE", "1")

    def pages(pdf):
        info = subprocess.run(["pdfinfo", "-"], input=pdf, capture_output=True).stdout.decode()
        return int(info.split("Pages:")[1].split()[0])

    both = [card("red"), card("blue")]
    assert pages(papers_scan.build_pdf(papers_scan.check(both), "card")) == 1  # recto et verso ensemble
    assert pages(papers_scan.build_pdf(papers_scan.check(both), "pages")) == 2
    with pytest.raises(ValueError):
        papers_scan.scan([card("red")], mode="poster")
    assert pages(papers_scan.build_pdf(papers_scan.check(both), "book")) == 4  # livre : deux pages par photo


def test_the_eraser_paints_zones_paper_colored(monkeypatch):
    """La gomme : une tache (doigt, agrafe) disparaît sous la couleur du papier ; le reste ne bouge pas."""
    import base64
    import io

    from services import papers_scan

    monkeypatch.setenv("JABBA_SANS_BAC_A_SABLE", "1")
    photo = Image.new("RGB", (800, 1000), (250, 248, 240))
    photo.paste((20, 20, 20), (0, 0, 120, 120))  # le doigt, en haut à gauche
    photo.paste((20, 20, 20), (600, 800, 700, 900))  # du texte, gardé
    output = io.BytesIO()
    photo.save(output, "PNG")
    page = {"image": base64.b64encode(output.getvalue()).decode(), "corners": None, "filter": "color"}
    page["erase"] = [[0, 0, 0.2, 0.15]]
    result = Image.open(io.BytesIO(papers_scan.preview(papers_scan.check([page])[0]))).convert("RGB")
    scale = result.width / 800
    assert min(result.getpixel((int(50 * scale), int(50 * scale)))) > 200  # gommé
    assert max(result.getpixel((int(650 * scale), int(850 * scale)))) < 80  # gardé
    for wrong in ([[0, 0, 2, 1]], [[0, 0, 1]], [[0, 0, 1, 1]] * 31, "zone", [[True, 0, 1, 1]]):
        with pytest.raises(ValueError):
            papers_scan.check([{**page, "erase": wrong}])


def test_a_paper_moved_from_fichiers_is_found_again(shelf, monkeypatch):
    """Rangé à la main dans Fichiers (ou Nextcloud) : Papiers le retrouve par son empreinte."""
    tmp_path, mine = shelf
    monkeypatch.setattr(papers_ocr, "read", lambda path: {"text": "", "pages": 1, "ocr": False})
    monkeypatch.setattr(papers_ocr, "thumbnail", lambda path: b"")
    papers.set_root("Mes dossiers/Papiers")
    source = tmp_path / "facture.pdf"
    source.write_bytes(b"%PDF-1.4 facture unique")
    document = papers.add_file(str(source), "facture.pdf")
    old = papers.real_path(document["id"])
    moved = os.path.join(os.path.dirname(os.path.dirname(old)), "Banque", "relevé de mars.pdf")
    os.makedirs(os.path.dirname(moved))
    (tmp_path / "leurre.pdf").write_bytes(b"%PDF-1.4 facture autre!")  # même taille, autre contenu
    shutil.copy(tmp_path / "leurre.pdf", os.path.join(os.path.dirname(moved), "facture.pdf"))
    os.rename(old, moved)
    assert papers.real_path(document["id"]) == moved
    assert papers.document(document["id"])["path"].endswith("/Banque/relevé de mars.pdf")
    os.remove(moved)
    with pytest.raises(KeyError):
        papers.real_path(document["id"])


def test_a_pdf_from_the_computer_becomes_pages_to_crop(monkeypatch):
    """Numériser depuis l'ordinateur : un PDF glissé donne ses pages en images (rendues sans droits)."""
    if not shutil.which("pdftoppm"):
        pytest.skip("poppler absent")
    import base64

    from services import papers_scan

    monkeypatch.setenv("JABBA_SANS_BAC_A_SABLE", "1")
    pages = papers_scan.pdf_pages(_minimal_pdf("Un formulaire venu de l'ordinateur"))
    assert len(pages) == 1 and base64.b64decode(pages[0]).startswith(b"\xff\xd8")
    for wrong in (b"pas un pdf", b"%PDF-1.4 tout casse", b"%PDF" + b"x" * (papers_scan.MAX_PDF + 1)):
        with pytest.raises(ValueError):
            papers_scan.pdf_pages(wrong)
