"""Papiers : un document réservé à certaines personnes (invisible pour les autres partout), et les documents
semblables."""

import os

import pytest
from fastapi import HTTPException
from test_papers import shelf  # noqa: F401 (le décor des papiers)

from routes import papers as papers_routes
from services import papers, papers_access, papers_export, papers_ocr, papers_similar

TEXTS = {
    "a.pdf": "Contrat assurance habitation multirisque garanties franchise sinistre dégât des eaux",
    "b.pdf": "Avenant assurance habitation multirisque nouvelles garanties franchise sinistre",
    "c.pdf": "Recette de la tarte aux pommes farine beurre sucre cuisson four",
}


@pytest.fixture
def three(shelf, monkeypatch):  # noqa: F811
    tmp_path, _ = shelf
    monkeypatch.setattr(
        papers_ocr, "read", lambda path: {"text": TEXTS.get(path.rsplit("/", 1)[1], "fusion"), "pages": 1, "ocr": False}
    )
    monkeypatch.setattr(papers_ocr, "thumbnail", lambda path: b"")
    people = [{"login": "serveur-test", "name": "Rob"}, {"login": "camille", "name": "Camille"}]
    monkeypatch.setattr(papers_access, "people", lambda login: people)
    monkeypatch.setattr(papers_access, "PRIVATE_DIR", str(tmp_path / "donnees" / "papiers-reserves"))
    papers.set_root("Mes dossiers/Papiers")
    found = {}
    for name in TEXTS:
        (tmp_path / name).write_bytes(b"%PDF " + name.encode())
        found[name] = papers.add_file(str(tmp_path / name), name)["id"]
    return found


def test_a_reserved_paper_is_invisible_to_others(three, monkeypatch):
    private = three["a.pdf"]
    with pytest.raises(ValueError):
        papers.set_visible(private, ["inconnu"], "serveur-test")  # n'a pas Papiers
    papers.set_visible(private, [], "serveur-test")  # « moi seulement » : vide = tout le monde
    assert "visible_to" not in papers.document(private)
    papers.set_visible(private, ["serveur-test"], "serveur-test")
    assert papers.document(private)["visible_to"] == ["serveur-test"]
    seen = lambda login: {d["id"] for d in papers.overview("", viewer=login)["documents"]}  # noqa: E731
    assert private in seen("serveur-test") and private not in seen("camille")
    assert papers.overview("habitation", viewer="camille")["counts"]["all"] == 2  # même pas compté
    with pytest.raises(KeyError):
        papers.check_visible([three["b.pdf"], private], "camille")
    papers.check_visible([private], "serveur-test")
    with pytest.raises(KeyError):
        papers.set_visible(private, None, "camille")  # on ne s'ouvre pas ce qu'on ne voit pas

    class Request:
        class state:
            user = "camille"

    with pytest.raises(HTTPException) as refused:
        papers_routes._seen(Request, private)
    assert refused.value.status_code == 404  # comme s'il n'existait pas
    assert private not in {d["id"] for d in papers_similar.similar(three["b.pdf"], "camille")}
    monkeypatch.setattr(papers_export.zip_download, "_check_limits", lambda *a: None)
    import zipfile

    output, _ = papers_export.build("camille")
    names = zipfile.ZipFile(output).namelist()
    assert not any("a.pdf" in name for name in names) and any("b.pdf" in name for name in names)
    papers.set_visible(private, ["camille"], "serveur-test")  # moi et Camille : moi reste dedans
    assert papers.document(private)["visible_to"] == ["camille", "serveur-test"]


def test_similar_papers(three):
    found = papers_similar.similar(three["a.pdf"])
    assert [item["id"] for item in found] == [three["b.pdf"]]  # la recette ne ressemble pas
    assert found[0]["score"] > papers_similar.MIN_SCORE
    assert papers_similar.similar("inconnu") == []


def test_a_reserved_file_leaves_my_folders(three, shelf):  # noqa: F811
    """Réservé, le fichier quitte « Mes dossiers » (donc Fichiers et Nextcloud) ; rouvert, il y revient."""
    tmp_path, mine = shelf
    private = three["a.pdf"]
    shared_path = papers.real_path(private)
    assert shared_path.startswith(str(mine))
    papers.set_visible(private, ["serveur-test"], "serveur-test")
    hidden = papers.real_path(private)
    assert hidden.startswith(papers_access.PRIVATE_DIR) and not os.path.exists(shared_path)
    assert not any("a.pdf" in str(path) for path in mine.rglob("*"))
    assert oct(os.stat(os.path.dirname(hidden)).st_mode)[-3:] == "700"
    papers.update(private, {"title": "Contrat renommé"})  # le rangement ne le ressort pas
    assert papers.real_path(private) == hidden
    with pytest.raises(KeyError):
        papers.set_visible(private, None, "camille")  # elle ne le voit même pas
    papers.set_visible(private, ["camille"], "serveur-test")
    with pytest.raises(ValueError):
        papers.set_visible(private, None, "camille")  # elle le voit, mais ce n'est pas elle qui l'a réservé
    papers.set_visible(private, None, "serveur-test")
    back = papers.real_path(private)
    assert back.startswith(str(mine)) and open(back, "rb").read() == b"%PDF a.pdf"
    assert not os.path.exists(os.path.dirname(hidden))


def test_copies_of_a_reserved_paper_stay_reserved(three, monkeypatch):
    from services import papers_pdf

    private = three["a.pdf"]
    papers.set_visible(private, ["serveur-test"], "serveur-test")
    monkeypatch.setattr(
        papers_pdf.papers_ocr, "_run", lambda command, *a, **k: open(command[-1], "wb").write(b"%PDF fusion") and b""
    )
    merged = papers_pdf.merge([private, three["b.pdf"]], "Fusion", "serveur-test")
    assert merged["visible_to"] == ["serveur-test"] and papers_access.is_private(merged)
    assert papers_access.combined([{"visible_to": ["a", "b"]}, {"visible_to": ["b", "c"]}, {}]) == ["b"]
    assert papers_access.combined([{}, {}]) is None
    (three_dir := os.path.dirname(papers.real_path(three["b.pdf"])))
    duplicate = os.path.join(three_dir, "..", "copie.pdf")
    open(duplicate, "wb").write(open(papers.real_path(private), "rb").read())
    with pytest.raises(ValueError) as refused:
        papers.add_file(duplicate, "copie.pdf")
    assert "Contrat" not in str(refused.value) and "n°" not in str(refused.value)  # rien sur le réservé


def test_the_account_not_the_device_decides(monkeypatch):
    """La personne, c'est le compte Jabba (nom de connexion), pas la connexion Tailscale de l'appareil."""

    class Request:
        class state:
            user = "telephone-partage@exemple.fr"
            session = {"username": "camille"}

    assert papers_access.who(Request) == "camille"
    Request.state.session = None
    assert papers_access.who(Request) == ""
    monkeypatch.setattr(
        papers_access.accounts,
        "list_accounts",
        lambda: {"accounts": [{"username": "camille", "tailscale": "camille@exemple.fr"}, {"username": "rob"}]},
    )
    assert papers_access.devices(["camille", "rob"]) == {"camille@exemple.fr"}


def test_nobody_hides_a_paper_from_the_server_account(three, monkeypatch, tmp_path):
    """Le compte du serveur voit tout et peut tout rouvrir ; un papier réservé ne passe jamais par « Mes dossiers »."""
    monkeypatch.setattr(papers_access.guard, "hostname", lambda: "serveur-test")
    private = three["a.pdf"]
    papers.set_visible(private, ["camille"], "camille")  # Camille se le réserve
    assert papers_access.can_see(papers.document(private), "serveur-test")
    papers.set_visible(private, None, "serveur-test")  # le compte du serveur le rouvre
    assert "visible_to" not in papers.document(private)
    papers.set_visible(private, ["camille"], "camille")
    original = papers.document(private)
    copy = tmp_path / "copie-reservee.pdf"
    copy.write_bytes(b"%PDF copie reservee")
    made = papers.add_file(str(copy), "copie.pdf", preset={"visible_to": ["camille"], "owner": "camille"})
    assert papers_access.is_private(made) and made["owner"] == "camille" and original["owner"] == "camille"
    papers.delete(made["id"])
    trash = os.path.join(papers_access.PRIVATE_DIR, ".corbeille", made["id"])
    assert os.path.isdir(trash)
    papers.purge_private_trash(days=30)
    assert os.path.isdir(trash)  # pas encore 30 jours
    os.utime(trash, (0, 0))
    papers.purge_private_trash(days=30)
    assert not os.path.exists(trash)


def test_no_paper_in_the_guests_folder(shelf, monkeypatch):  # noqa: F811
    from services import guests

    tmp_path, mine = shelf
    (mine / "Partagé avec les invités").mkdir()
    monkeypatch.setattr(guests, "GUEST_FOLDER", str(mine / "Partagé avec les invités"))
    with pytest.raises(ValueError):
        papers.set_root("Mes dossiers/Partagé avec les invités/Papiers")
    assert papers_access.in_guest_folder(str(mine / "Partagé avec les invités" / "x"))
    assert not papers_access.in_guest_folder(str(mine / "Papiers"))
