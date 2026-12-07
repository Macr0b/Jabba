"""Papiers : un document réservé à certaines personnes (invisible pour les autres partout), et les documents
semblables."""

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
        papers_ocr, "read", lambda path: {"text": TEXTS[path.rsplit("/", 1)[1]], "pages": 1, "ocr": False}
    )
    monkeypatch.setattr(papers_ocr, "thumbnail", lambda path: b"")
    people = [{"login": "serveur-test", "name": "Rob"}, {"login": "camille", "name": "Camille"}]
    monkeypatch.setattr(papers_access, "people", lambda login: people)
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
