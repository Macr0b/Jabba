"""Déménager le dossier d'un outil (comme le dossier d'un service de fichiers en ligne) : tout part au nouvel endroit, l'outil suit,
l'ancien va à la corbeille après vérification ; pendant ce temps, l'outil n'écrit rien."""

import os
import time

import pytest
from test_papers import shelf  # noqa: F401 (le décor des papiers)

from services import optional_tools, papers, papers_ocr, tool_folders


def _wait(folder_id):
    for _ in range(200):
        job = tool_folders._jobs[folder_id]
        if job["state"] != "copying":
            return job
        time.sleep(0.02)
    raise AssertionError("déménagement trop long")


@pytest.fixture
def filled(shelf, monkeypatch):  # noqa: F811
    tmp_path, mine = shelf
    monkeypatch.setattr(papers_ocr, "read", lambda path: {"text": "facture", "pages": 1, "ocr": False})
    monkeypatch.setattr(papers_ocr, "thumbnail", lambda path: b"")
    papers.set_root("Mes dossiers/Papiers")
    source = tmp_path / "facture.pdf"
    source.write_bytes(b"%PDF facture")
    document = papers.add_file(str(source), "facture.pdf")
    (mine / "Archives").mkdir()
    tool_folders._jobs.clear()
    return mine, document


def test_papers_move_and_follow(filled):
    mine, document = filled
    before = papers.real_path(document["id"])
    tool_folders.start("papiers", "/Mes dossiers/Archives", "serveur-test")
    assert _wait("papiers")["state"] == "done"
    assert papers._read()["root"] == "Mes dossiers/Archives/Papiers"
    after = papers.real_path(document["id"])
    assert after.startswith(str(mine / "Archives" / "Papiers")) and not os.path.exists(before)
    assert open(after, "rb").read() == b"%PDF facture"
    assert [f["path"] for f in tool_folders.listing() if f["id"] == "papiers"] == ["/Mes dossiers/Archives/Papiers"]


def test_a_copy_to_another_disk_is_checked_then_the_old_goes_to_the_trash(filled, monkeypatch):
    mine, document = filled
    real_stat = os.stat

    def other_disk(path, *args, **kwargs):  # l'arrivée sur un autre disque : copie, pas renommage
        result = real_stat(path, *args, **kwargs)
        if "Archives" in str(path):
            return os.stat_result((*result[:2], result.st_dev + 1, *result[3:]))
        return result

    monkeypatch.setattr(tool_folders.os, "stat", other_disk)
    trashed = []
    monkeypatch.setattr(tool_folders.disk_browser, "delete", lambda path, *a: trashed.append(path))
    tool_folders.start("papiers", "/Mes dossiers/Archives", "serveur-test")
    job = _wait("papiers")
    assert job["state"] == "done" and job["done"] == job["total"] > 0
    assert trashed == ["Mes dossiers/Papiers"]  # l'ancien, à la corbeille (30 jours)
    assert open(papers.real_path(document["id"]), "rb").read() == b"%PDF facture"


def test_refusals(filled):
    mine, _ = filled
    with pytest.raises(ValueError):
        tool_folders.start("papiers", "/Mes dossiers", "serveur-test")  # il y est déjà
    with pytest.raises(ValueError):
        tool_folders.start("papiers", "/Mes dossiers/Papiers/2025", "serveur-test")  # dans lui-même
    (mine / "Archives" / "Papiers").mkdir()
    with pytest.raises(ValueError):
        tool_folders.start("papiers", "/Mes dossiers/Archives", "serveur-test")  # nom déjà pris
    with pytest.raises(KeyError):
        tool_folders.start("inconnu", "/Mes dossiers", "serveur-test")


def test_the_tool_waits_during_the_move(filled, tmp_path):
    tool_folders._jobs["papiers"] = {"state": "copying", "done": 0, "total": 1}
    source = tmp_path / "autre.pdf"
    source.write_bytes(b"%PDF autre")
    with pytest.raises(ValueError):
        papers.add_file(str(source), "autre.pdf")
    assert papers.watch() == []
    tool_folders._jobs.clear()


def test_every_tool_with_a_folder():
    """Les outils qui rangent des fichiers dans un dossier à eux sont déménageables."""
    assert {"papiers", "atelier"} <= set(tool_folders.FOLDERS)
    assert {entry["tool"] for entry in tool_folders.FOLDERS.values()} <= set(optional_tools.BUILT_IN)


def test_atelier_items_follow_their_folder(tmp_path, monkeypatch):
    from services import workshop_stock

    monkeypatch.setattr(workshop_stock, "STATE_FILE", str(tmp_path / "stock.json"))
    workshop_stock._write(
        {
            "categories": [],
            "locations": [],
            "attachments_root": "/Atelier",
            "items": [{"id": "a", "folder": "/Atelier/000-001 Perceuse"}, {"id": "b", "folder": "/Ailleurs/x"}],
        }
    )
    workshop_stock.rebase_attachments("/Mes dossiers/Atelier")
    state = workshop_stock._read()
    assert state["attachments_root"] == "/Mes dossiers/Atelier"
    assert [item["folder"] for item in state["items"]] == ["/Mes dossiers/Atelier/000-001 Perceuse", "/Ailleurs/x"]
