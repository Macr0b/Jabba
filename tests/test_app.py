"""L'appli en démo : plus de terminal (retiré en 0.14), Dockge jamais ouvert au Wi-Fi (point 3)."""

import pytest
from fastapi.testclient import TestClient

import main
from security import accounts
from services import guest_network

H = {"X-Jabba": "1"}


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app, base_url="https://testserver") as c:
        yield c


def log_in_as(client, identifier, password):
    client.cookies.clear()
    r = client.post("/api/admin/login", json={"username": identifier, "password": password}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_terminal_is_gone(client):
    """Retiré en 0.14 : un shell complet ne rentre pas dans la liste fermée des actions du serveur."""
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.post("/api/terminal/ticket", headers=H).status_code in (404, 405)


def test_dockge_never_open_to_wifi(client):
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    r = client.post("/api/guests", json={"action": "wifi", "tool": "dockge", "wifi": True}, headers=H)
    assert r.status_code == 403
    r = client.post("/api/guests", json={"action": "wifi", "tool": "jellyfin", "wifi": True}, headers=H)
    assert r.status_code == 200


def test_firewall_rules_always_block_dockge():
    ports = guest_network.closed_ports({"wifi": {"dockge": True, "jellyfin": True}})
    assert 5001 in ports  # Dockge n'est jamais ouvert au Wi-Fi, même coché
    assert 8096 not in ports


def test_admin_api_without_session(client):
    client.cookies.clear()
    assert client.get("/api/status").status_code in (401, 403)


def test_restart_choice(client):
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/system/restart-policy", headers=H).json()["mode"] in ("auto", "manuel")
    assert client.post("/api/system/restart-policy", json={"mode": "manuel"}, headers=H).status_code == 200
    assert client.get("/api/system/restart-policy", headers=H).json() == {"mode": "manuel", "chosen": True}
    assert client.post("/api/system/restart-policy", json={"mode": "reboot"}, headers=H).status_code == 400
    assert client.post("/api/system/restart-policy", json={"mode": "auto"}, headers=H).status_code == 200
    assert client.get("/api/system/restart-policy", headers=H).json()["mode"] == "auto"
    from services import activity_log

    assert any("Redémarrage après une mise à jour" in str(e) for e in activity_log.read(20))


def test_restart_choice_for_super_admin_only(client):
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    c, _ = accounts.create("simple", "Simple", "admin", None, "test", "admin", set())
    new = "Un-mot-de-passe-solide-43"
    accounts.change_own_password("simple", new)
    log_in_as(client, "simple", new)
    assert client.get("/api/system/restart-policy", headers=H).status_code == 200
    assert client.post("/api/system/restart-policy", json={"mode": "manuel"}, headers=H).status_code == 403


def test_nextcloud_xml_read_with_the_safe_parser():
    """Une réponse XML piégée (entités en cascade) est refusée au lieu de saturer la mémoire."""
    import pytest
    from defusedxml import EntitiesForbidden

    from services import nextcloud_files

    trap = b"""<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>
<d:multistatus xmlns:d="DAV:"><d:response>&b;</d:response></d:multistatus>"""
    with pytest.raises(EntitiesForbidden):
        nextcloud_files.parse_xml(trap)
    normal = b'<d:multistatus xmlns:d="DAV:"><d:response><d:href>/x</d:href></d:response></d:multistatus>'
    assert nextcloud_files.parse_xml(normal).find("d:response/d:href", nextcloud_files.DAV_NS).text == "/x"


def test_wrong_passwords_block_only_their_author(client, monkeypatch):
    from security import server_password

    monkeypatch.setattr(server_password, "_failures", {})
    client.cookies.clear()
    curious = {**H, "X-Demo-Login": "curieux@exemple.fr"}
    for _ in range(server_password.MAX_ATTEMPTS):
        client.post("/api/admin/login", json={"username": "serveur-demo", "password": "faux"}, headers=curious)
    r = client.post("/api/admin/login", json={"username": "serveur-demo", "password": "faux"}, headers=curious)
    assert r.status_code == 429
    r = client.post("/api/admin/login", json={"username": "serveur-demo", "password": "demo-mot-de-passe"}, headers=H)
    assert r.status_code == 200  # l'admin, lui, se connecte normalement


def test_shares_api(client):
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    r = client.get("/api/shares", headers=H)
    assert r.status_code == 200 and r.json()["shares"] == [] and set(r.json()["modes"]) == {"read", "write"}
    r = client.post("/api/shares", json={"path": "/R2-D2/Projets", "group": "membres", "mode": "read"}, headers=H)
    assert r.status_code == 409  # pas de Nextcloud dans la démo
    assert client.post("/api/shares/inconnu/stop", headers=H).status_code == 400


def test_interface_rechecked_on_every_open(client):
    """Après une mise à jour, le navigateur ne garde pas d'anciens modules JS : il redemande (304 si inchangé)."""
    r = client.get("/static/js/main.js")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    etag = r.headers["etag"]
    assert client.get("/static/js/main.js", headers={"If-None-Match": etag}).status_code == 304


def test_interface_addresses_change_with_each_version(client):
    """Une nouvelle version = de nouvelles adresses pour les scripts et les styles (et les imports qui en partent)."""
    from version import VERSION

    page = client.get("/").text
    assert f'src="/static/v{VERSION}/js/main.js"' in page and f'href="/static/v{VERSION}/css/base.css"' in page
    assert 'href="/static/manifest.webmanifest"' in page  # le manifeste garde son adresse (appli installée)
    r = client.get(f"/static/v{VERSION}/js/pages/tools.js")
    # sous l'adresse de la version qui tourne : gardé, jamais redemandé (une nouvelle version change l'adresse)
    assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.content == client.get("/static/js/pages/tools.js").content
    # l'adresse d'une autre version (une fenêtre ouverte avant une mise à jour) : revérifiée, jamais gardée
    assert client.get("/static/v0.0.1/js/pages/tools.js").headers["cache-control"] == "no-cache"
    for adresse in ("/static/v1/../../main.py", "/static/v1/%2e%2e/%2e%2e/main.py", "/static/v1/..%2f..%2fmain.py"):
        assert "app.mount" not in client.get(adresse).text  # jamais un fichier hors de l'interface
    assert client.get("/static/vX/js/main.js").status_code == 404  # « vX » n'est pas une version


def test_interface_is_compressed_not_the_api(client):
    """L'interface part compressée (environ 4 fois moins à envoyer) ; l'API jamais (fichiers, vidéos lus par
    morceaux, déjà compressés)."""
    from version import VERSION

    gzip = {"Accept-Encoding": "gzip"}
    script = client.get(f"/static/v{VERSION}/js/pages/tools.js", headers=gzip)
    assert script.headers.get("content-encoding") == "gzip"
    assert client.get("/", headers=gzip).headers.get("content-encoding") == "gzip"
    icon = client.get("/static/icone-192.png", headers=gzip)
    assert icon.status_code == 200 and "content-encoding" not in icon.headers  # déjà compressée
    assert "content-encoding" not in client.get("/api/me", headers=gzip).headers


def test_disk_antivirus_through_the_api(client, tmp_path, monkeypatch):
    """La carte de l'Établi : les disques, cocher pour la semaine, analyser maintenant (démo)."""
    from services import antivirus

    monkeypatch.setattr(antivirus, "STATE_FILE", str(tmp_path / "av.json"))
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    disks = client.get("/api/antivirus", headers=H).json()["disks"]
    assert disks[0] == {"path": "/srv/data", "name": "Disque de données", "monthly": True, "scan": None}
    r = client.post("/api/antivirus/disks", json={"path": "/srv/data", "monthly": False}, headers=H)
    assert r.status_code == 200
    assert client.get("/api/antivirus", headers=H).json()["disks"][0]["monthly"] is False
    assert client.post("/api/antivirus/scan", json={"path": "/etc"}, headers=H).status_code == 404
    assert client.post("/api/antivirus/scan", json={"path": "/srv/data"}, headers=H).status_code == 200


def test_workshop_log_through_the_api(client, tmp_path, monkeypatch):
    from services import workshop

    monkeypatch.setattr(workshop, "STATE_FILE", str(tmp_path / "atelier.json"))
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/workshop", headers=H).status_code == 404  # pas activée
    assert client.post("/api/workbench/atelier/install", json={}, headers=H).status_code == 200
    machine = client.post("/api/workshop/machines", json={"name": "Laser"}, headers=H).json()
    r = client.post(f"/api/workshop/machines/{machine['id']}/log", json={"title": "Miroir nettoyé"}, headers=H)
    assert r.status_code == 200
    assert client.post(f"/api/workshop/machines/{machine['id']}/log", json={"title": ""}, headers=H).status_code == 400
    assert client.get("/api/workshop/machines/inconnue", headers=H).status_code == 404
    assert client.get("/api/workshop", headers=H).json()["machines"][0]["entries"] == 1


def test_server_version_in_every_answer(client):
    """Sert aux fenêtres restées ouvertes pendant une mise à jour : elles se rechargent seules (core/api.js)."""
    from version import VERSION

    assert client.get("/api/me", headers=H).headers["X-Jabba-Version"] == VERSION
    assert client.get("/", headers=H).headers["X-Jabba-Version"] == VERSION


def test_a_service_error_becomes_a_readable_answer(client):
    """Les services lèvent ServiceError (sans dépendre du serveur web) ; l'appli en fait {"detail": …} et le code."""
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    r = client.post("/api/tools/outil-qui-n-existe-pas/start", headers=H)
    assert r.status_code == 404
    assert r.json() == {"detail": "Outil inconnu"}


def test_services_do_not_depend_on_the_web_server():
    import os

    dossier = os.path.join(os.path.dirname(main.__file__), "services")
    culprits = [
        f for f in os.listdir(dossier) if f.endswith(".py") and "fastapi" in open(os.path.join(dossier, f)).read()
    ]
    assert not culprits


def test_workshop_stock_loans_and_labels_through_the_api(client, tmp_path, monkeypatch):
    from services import workshop, workshop_loans, workshop_stock

    monkeypatch.setattr(workshop, "STATE_FILE", str(tmp_path / "atelier.json"))
    monkeypatch.setattr(workshop_stock, "STATE_FILE", str(tmp_path / "atelier-stock.json"))
    monkeypatch.setattr(workshop_loans, "STATE_FILE", str(tmp_path / "atelier-prets.json"))
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/workshop/stock", headers=H).status_code == 404  # pas activée
    client.post("/api/workbench/atelier/install", json={}, headers=H)
    machine = client.post("/api/workshop/machines", json={"name": "Laser"}, headers=H).json()
    category = client.post("/api/workshop/stock/categories", json={"name": "Lentilles"}, headers=H).json()
    body = {
        "name": "Lentille 2 pouces",
        "category": category["id"],
        "quantity": 1,
        "threshold": 1,
        "machines": [machine["id"]],
    }
    item = client.post("/api/workshop/stock/items", json=body, headers=H).json()
    assert (
        client.post(f"/api/workshop/stock/items/{item['id']}/adjust", json={"delta": 2}, headers=H).json()["quantity"]
        == 3
    )
    assert client.post("/api/workshop/stock/items", json={"name": ""}, headers=H).status_code == 400
    assert client.patch(f"/api/workshop/stock/items/{item['id']}", json={"category": "x"}, headers=H).status_code == 404
    assert (
        client.get(f"/api/workshop/machines/{machine['id']}/consumables", headers=H).json()["items"][0]["name"]
        == "Lentille 2 pouces"
    )
    loan = client.post("/api/workshop/loans", json={"thing": "Pied à coulisse", "who": "Paul"}, headers=H).json()
    assert client.post(f"/api/workshop/loans/{loan['id']}/returned", headers=H).status_code == 200
    assert client.get("/api/workshop/loans", headers=H).json()["returned"][0]["who"] == "Paul"
    svg = client.get(f"/api/workshop/qr.svg?item={item['id']}", headers=H)
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg")
    assert client.get("/api/workshop/qr.svg?machine=inconnue", headers=H).status_code == 404
    assert client.get("/api/workshop/qr.svg", headers=H).status_code == 400
    place = client.post("/api/workshop/stock/places", json={"name": "Armoire laser"}, headers=H).json()
    client.patch(f"/api/workshop/stock/items/{item['id']}", json={"place": place["id"]}, headers=H)
    inside = client.get(f"/api/workshop/stock/places/{place['id']}", headers=H).json()
    assert [entry["asset"] for entry in inside["items"]] == ["000-001"]
    assert client.get(f"/api/workshop/qr.svg?place={place['id']}", headers=H).status_code == 200
    assert client.put("/api/workshop/stock/attachments-root", json={"path": "/Atelier"}, headers=H).status_code == 200
    assert client.get("/api/workshop/stock/stats", headers=H).json()["count"] == 1
    csv_file = client.get("/api/workshop/stock/export.csv", headers=H)
    assert csv_file.headers["content-type"].startswith("text/csv") and "Lentille 2 pouces" in csv_file.text
    copy = client.post(f"/api/workshop/stock/items/{item['id']}/duplicate", headers=H).json()
    assert copy["name"] == "Lentille 2 pouces (copie)"
    imported = client.post("/api/workshop/stock/import", json={"text": "Nom;Quantité\nMiroir;2"}, headers=H).json()
    assert imported == {"added": 1, "skipped": []}
    assert client.post("/api/workshop/stock/import", json={"text": 3}, headers=H).status_code == 400


def test_video_library_api(client, tmp_path, monkeypatch):
    from services import disk_browser, files_source, video_library

    media = tmp_path / "media"
    (media / "Films").mkdir(parents=True)
    (media / "Films" / "Ignition (2010).mkv").write_bytes(b"x")
    monkeypatch.setattr(video_library, "STATE_FILE", str(tmp_path / "videotheque.json"))
    monkeypatch.setattr(video_library, "PROGRESS_FILE", str(tmp_path / "videotheque-progression.json"))
    monkeypatch.setattr(disk_browser, "roots", lambda: {"Films et séries": str(media)})
    monkeypatch.setattr(files_source, "known_disks", lambda: {})
    monkeypatch.setattr(video_library, "enrich", lambda limit=6: 0)  # pas de Wikipédia pendant les tests
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/videos", headers=H).status_code == 404  # pas activée
    client.post("/api/workbench/videotheque/install", json={}, headers=H)
    body = {"folders": [{"path": "/Films et séries/Films", "kind": "movies"}]}
    assert client.put("/api/videos/folders", json=body, headers=H).status_code == 200
    assert client.post("/api/videos/scan", headers=H).json() == {"videos": 1}
    movie = client.get("/api/videos", headers=H).json()["movies"][0]
    assert movie["name"] == "Ignition" and movie["year"] == 2010
    assert (
        client.post(
            f"/api/videos/{movie['id']}/progress", json={"position": 600, "duration": 8880}, headers=H
        ).status_code
        == 200
    )
    assert client.get(f"/api/videos/movie/{movie['id']}", headers=H).json()["position"] == 600
    assert client.post(f"/api/videos/{movie['id']}/progress", json={"position": "x"}, headers=H).status_code == 400
    assert client.get("/api/videos/poster?key=inconnue", headers=H).status_code == 404
    lists = {"list": "later", "key": movie["id"], "on": True}
    assert client.post("/api/videos/list", json=lists, headers=H).status_code == 200
    assert [video["id"] for video in client.get("/api/videos", headers=H).json()["later"]] == [movie["id"]]
    assert client.get(f"/api/videos/movie/{movie['id']}", headers=H).json()["later"] is True
    assert client.post("/api/videos/list", json={**lists, "list": "autre"}, headers=H).status_code == 400
    assert (
        client.put("/api/videos/folders", json={"folders": [{"path": "/etc", "kind": "movies"}]}, headers=H).status_code
        == 400
    )


def test_tool_access_by_rank_and_account(client, tmp_path, monkeypatch):
    """« Accès » : un outil fermé aux admins disparaît de leur Établi et ses données leur sont refusées."""
    from security import tool_access

    monkeypatch.setattr(tool_access, "DATA_DIR", str(tmp_path))
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    client.post("/api/workbench/atelier/install", json={}, headers=H)
    if not accounts.find("lecteur"):
        accounts.create("lecteur", "Lecteur", "admin", None, "test", "super", set())
        accounts.change_own_password("lecteur", "Un-mot-de-passe-solide-44")
    closed = {"everyone": False, "ranks": ["super"], "accounts": []}
    assert client.put("/api/workbench/atelier/access", json=closed, headers=H).status_code == 200
    assert client.put("/api/workbench/atelier/access", json={**closed, "ranks": ["roi"]}, headers=H).status_code == 400
    assert client.put("/api/workbench/atelier/access", json={**closed, "accounts": ["x"]}, headers=H).status_code == 400
    assert client.get("/api/workbench/access", headers=H).json()["rules"]["atelier"]["ranks"] == ["super"]
    assert client.get("/api/workshop", headers=H).status_code == 200  # le compte du serveur garde l'accès

    log_in_as(client, "lecteur", "Un-mot-de-passe-solide-44")
    assert client.get("/api/workshop", headers=H).status_code == 403
    catalog = client.get("/api/workbench/catalog", headers=H).json()["tools"]
    assert "atelier" not in [tool["id"] for tool in catalog]
    assert client.get("/api/workbench/access", headers=H).status_code == 403  # réglage : super admin
    assert client.put("/api/workbench/atelier/access", json={"everyone": True}, headers=H).status_code == 403

    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    opened = {**closed, "accounts": ["lecteur"]}
    assert client.put("/api/workbench/atelier/access", json=opened, headers=H).status_code == 200
    log_in_as(client, "lecteur", "Un-mot-de-passe-solide-44")
    assert client.get("/api/workshop", headers=H).status_code == 200
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.put("/api/workbench/atelier/access", json={"everyone": True}, headers=H).json() == {"rule": None}


def test_shopping_api(client, tmp_path, monkeypatch):
    from services import shopping

    monkeypatch.setattr(shopping, "STATE_FILE", str(tmp_path / "courses.json"))
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/shopping", headers=H).status_code == 404  # pas activée
    client.post("/api/workbench/courses/install", json={}, headers=H)
    lines = client.post("/api/shopping/items", json={"name": "pain, beurre"}, headers=H).json()
    assert [line["name"] for line in lines] == ["pain", "beurre"]
    line = lines[0]["id"]
    assert client.patch(f"/api/shopping/items/{line}", json={"checked": True}, headers=H).json()["checked"] is True
    assert client.post("/api/shopping/clear", headers=H).json() == {"cleared": 1}
    assert client.post("/api/shopping/favorites", json={"name": "Café", "on": True}, headers=H).status_code == 200
    data = client.get("/api/shopping", headers=H).json()
    assert data["recent"] == ["pain"] and data["favorites"] == ["Café"]
    assert client.post("/api/shopping/items", json={"name": ""}, headers=H).status_code == 400
    assert client.delete("/api/shopping/items/inconnu", headers=H).status_code == 404


def test_chores_api(client, tmp_path, monkeypatch):
    from services import chores

    monkeypatch.setattr(chores, "STATE_FILE", str(tmp_path / "taches.json"))
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/chores", headers=H).status_code == 404  # pas activées
    client.post("/api/workbench/taches/install", json={}, headers=H)
    task = client.post("/api/chores", json={"name": "Arroser", "every_days": 3}, headers=H).json()
    done = client.post(f"/api/chores/{task['id']}/done", headers=H).json()
    assert done["history"][-1]["by"] == "serveur-demo"
    data = client.get("/api/chores", headers=H).json()
    assert data["me"] == "serveur-demo" and "serveur-demo" in data["people"]
    assert data["tasks"][0]["last"]["name"] == "serveur-demo"
    assert client.post(f"/api/chores/{task['id']}/undo", headers=H).status_code == 200
    assert client.patch(f"/api/chores/{task['id']}", json={"every_days": 0}, headers=H).status_code == 400
    assert client.delete(f"/api/chores/{task['id']}", headers=H).status_code == 200
    assert client.post("/api/chores/starter", headers=H).status_code == 200


def test_tool_logs_and_config_api(client):
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert "Démarrage terminé" in client.get("/api/tools/jellyfin/logs?lines=50", headers=H).json()["text"]
    assert "••••••" in client.get("/api/tools/jellyfin/config", headers=H).json()["text"]
    assert client.get("/api/tools/inconnu/logs", headers=H).status_code == 404


def test_papers_api(client, tmp_path, monkeypatch):
    from services import disk_browser, papers

    mine = tmp_path / "mes-dossiers"
    mine.mkdir()
    monkeypatch.setenv("DOSSIERS_DISQUE", f"Mes dossiers={mine}")
    monkeypatch.setattr(papers.files_source, "known_disks", lambda: {})
    monkeypatch.setattr(disk_browser, "TRASH_NAME", str(tmp_path / "corbeille"))
    for name, value in (("STATE_FILE", "papiers.json"), ("TEXT_DIR", "textes"), ("THUMB_DIR", "apercus")):
        monkeypatch.setattr(papers, name, str(tmp_path / value))
    monkeypatch.setattr(papers, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(papers, "_queue", lambda document_id: None)  # la lecture est essayée dans test_papers.py
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/papers", headers=H).status_code == 404  # pas activés
    client.post("/api/workbench/papiers/install", json={}, headers=H)
    answer = client.put("/api/papers/root", json={"path": "/Mes dossiers/Papiers"}, headers=H)
    assert answer.status_code == 200, answer.text
    files = [
        ("files", ("facture.pdf", b"%PDF-1.4 essai", "application/pdf")),
        ("files", ("x.exe", b"MZ", "application/octet-stream")),
    ]
    sent = client.post("/api/papers/upload", files=files, headers=H).json()
    assert len(sent["added"]) == 1 and "PDF, JPEG" in sent["refused"][0]
    doc = sent["added"][0]
    response = client.get(f"/api/papers/{doc}/file", headers=H)
    assert response.content == b"%PDF-1.4 essai"
    # montré dans la visionneuse de Jabba seulement (cadre de la même adresse), jamais par un autre site
    assert response.headers["content-security-policy"] == "frame-ancestors 'self'"
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    tag = client.post("/api/papers/lists/tags", json={"name": "Maison", "color": "green"}, headers=H).json()
    edited = client.patch(f"/api/papers/{doc}", json={"title": "Facture", "tags": [tag["id"]]}, headers=H).json()
    assert edited["inbox"] is False and edited["tags"] == [tag["id"]]
    assert client.get("/api/papers?q=facture", headers=H).json()["documents"][0]["id"] == doc
    assert client.post("/api/papers/lists/inconnu", json={"name": "x"}, headers=H).status_code == 400
    field = client.post("/api/papers/lists/fields", json={"name": "Montant", "kind": "money"}, headers=H).json()
    rule = {"name": "R", "when": {"source": "mail"}, "then": {"tags": [tag["id"]]}}
    assert client.post("/api/papers/lists/rules", json=rule, headers=H).status_code == 200
    edited = client.patch(f"/api/papers/{doc}", json={"fields": {field["id"]: "12,5"}}, headers=H).json()
    assert edited["fields"] == {field["id"]: "12,5"} and len(client.get("/api/papers", headers=H).json()["rules"]) == 1
    assert client.post("/api/papers/merge", json={"ids": [doc]}, headers=H).status_code == 400
    for route in ("/api/papers/folders", "/api/papers/separator", "/api/papers/export"):  # pas pris pour un id
        assert client.get(route, headers=H).status_code == 200, route
    made = client.post("/api/papers/folders", json={"parent": "", "name": "Admin"}, headers=H).json()
    assert made == {"folder": "Admin"} and "Admin" in client.get("/api/papers/folders", headers=H).json()["folders"]
    assert client.post("/api/papers/folder", json={"ids": [doc], "folder": "../x"}, headers=H).status_code == 400
    assert client.post(f"/api/papers/{doc}/split", json={"ranges": "1-9"}, headers=H).status_code == 400
    assert client.delete(f"/api/papers/{doc}", headers=H).status_code == 200
    assert client.get(f"/api/papers/{doc}", headers=H).status_code == 404


def test_page_watch_api(client, tmp_path, monkeypatch):
    from services import page_watch

    monkeypatch.setattr(page_watch, "STATE_FILE", str(tmp_path / "veille.json"))
    monkeypatch.setattr(page_watch, "TEXT_DIR", str(tmp_path / "textes"))
    monkeypatch.setattr(page_watch.web_fetch, "fetch", lambda url: "<main><p>Bonjour</p></main>")
    log_in_as(client, "serveur-demo", "demo-mot-de-passe")
    assert client.get("/api/page-watch", headers=H).status_code == 404  # pas activée
    client.post("/api/workbench/veille/install", json={}, headers=H)
    page = client.post("/api/page-watch", json={"url": "https://exemple.org/", "selector": "main"}, headers=H).json()
    assert page["checked"] and page["error"] == "" and page["name"] == "exemple.org"
    assert client.post("/api/page-watch", json={"url": "file:///etc/passwd"}, headers=H).status_code == 400
    assert client.patch(f"/api/page-watch/{page['id']}", json={"paused": True}, headers=H).json()["paused"]
    assert client.post(f"/api/page-watch/{page['id']}/check", headers=H).status_code == 200
    assert [p["id"] for p in client.get("/api/page-watch", headers=H).json()["pages"]] == [page["id"]]
    assert client.delete(f"/api/page-watch/{page['id']}", headers=H).status_code == 200
    assert client.delete(f"/api/page-watch/{page['id']}", headers=H).status_code == 404
