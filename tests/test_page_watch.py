"""Veille des pages : le texte d'une page (et d'un morceau), ce qui change, les alertes, « en ligne ou pas »."""

import pytest

from services import page_text, page_watch, web_fetch

PAGE = """<html><head><title>x</title><style>p{}</style><script>var a = 1</script></head><body>
<nav>Menu</nav><main><h1>Établi à vendre</h1><p class="prix">Prix : <b>120 €</b></p><div hidden>caché</div>
<ul><li>Pieds en chêne<li>Visites : 12</ul></main><footer>Mis à jour le 1er décembre</footer></body></html>"""


def test_visible_text_and_a_piece_of_the_page():
    assert page_text.lines(PAGE) == [
        "Menu", "Établi à vendre", "Prix : 120 €", "Pieds en chêne", "Visites : 12", "Mis à jour le 1er décembre",
    ]  # fmt: skip
    assert page_text.lines(PAGE, ".prix") == ["Prix : 120 €"]
    assert page_text.lines(PAGE, "main li, h1") == ["Pieds en chêne", "Visites : 12", "Établi à vendre"]
    assert page_text.lines("<div class='a b'><p id=x>Oui</p></div>", "div.b #x") == ["Oui"]
    with pytest.raises(ValueError, match="rien ne correspond"):
        page_text.lines(PAGE, ".rien")
    for wrong in ("div > p", "a[href]", "p:first-child", "*"):
        with pytest.raises(ValueError):
            page_text.check_selector(wrong)
    with pytest.raises(ValueError, match="imbriquée"):  # une page piège : refusée, pas un plantage
        page_text.lines("<div>" * 3000 + "fond")
    assert page_text.lines("<div>" * 200 + "fond") == ["fond"]


def test_diff_in_page_order():
    assert page_watch.diff(["a", "b", "c"], ["a", "B", "c", "d"]) == (["B", "d"], ["b"])
    assert page_watch.diff(["a"], ["a"]) == ([], [])


@pytest.fixture
def watch(tmp_path, monkeypatch):
    monkeypatch.setattr(page_watch, "STATE_FILE", str(tmp_path / "veille.json"))
    monkeypatch.setattr(page_watch, "TEXT_DIR", str(tmp_path / "textes"))
    monkeypatch.setattr(page_watch.config, "DEMO", False)
    sent = []
    monkeypatch.setattr(page_watch.notifications, "send", lambda *args, **kwargs: sent.append(args))
    page_watch.set_enabled(True)
    return sent


def test_changes_are_found_filtered_and_announced(watch, monkeypatch):
    html = {"now": PAGE}
    monkeypatch.setattr(page_watch.web_fetch, "fetch", lambda url: html["now"])
    page = page_watch.add({"url": "https://annonces.example/etabli", "ignore": "visites, mis à jour"}, "rob")
    assert page["name"] == "annonces.example" and page["every"] == 60
    page_watch.check(page["id"])  # la première lecture : la page de référence, pas d'alerte
    html["now"] = PAGE.replace("Visites : 12", "Visites : 13").replace("1er décembre", "2 décembre")
    assert page_watch.check(page["id"])["changes"] == [] and watch == []  # seulement des lignes ignorées
    html["now"] = PAGE.replace("120 €", "95 €")
    seen = page_watch.check(page["id"])
    assert seen["changes"][0]["added"] == ["Prix : 95 €"] and seen["changes"][0]["removed"] == ["Prix : 120 €"]
    assert watch == [("pages", "annonces.example a changé", "Prix : 95 €", f"/#/veille?page={page['id']}")]
    page_watch.update(page["id"], {"keywords": "vendu"})  # seulement si « vendu » apparaît
    html["now"] = PAGE.replace("120 €", "90 €")
    assert page_watch.check(page["id"])["changes"][0]["alert"] is False and len(watch) == 1
    html["now"] = PAGE.replace("120 €", "Vendu")
    assert page_watch.check(page["id"])["changes"][0]["alert"] is True and len(watch) == 2


def test_a_page_that_cannot_be_read_says_why(watch, monkeypatch):
    def refused(url):
        raise ValueError("adresse refusée (pas une page publique)")

    monkeypatch.setattr(page_watch.web_fetch, "fetch", refused)
    page = page_watch.add({"url": "https://box.example/", "name": "La box"})
    assert page_watch.check(page["id"])["error"].startswith("adresse refusée") and watch == []


def test_online_down_after_two_failures_then_back(watch, monkeypatch):
    answers = iter(
        [
            {"ok": True, "status": 200, "ms": 120, "error": ""},
            {"ok": False, "status": 502, "ms": 80, "error": "répond 502"},
            {"ok": False, "status": None, "ms": None, "error": "ne répond pas"},
            {"ok": False, "status": None, "ms": None, "error": "ne répond pas"},
            {"ok": True, "status": 200, "ms": 140, "error": ""},
        ]
    )
    monkeypatch.setattr(page_watch.web_fetch, "probe", lambda url: next(answers))
    page = page_watch.add({"url": "https://monsite.example", "name": "Mon site", "mode": "online"})
    assert page["every"] == 5
    states = [page_watch._run_check(page["id"], now=1000 + 300 * n)["up"] for n in range(5)]
    assert states == [True, True, False, False, True]  # un seul échec : pas encore « tombé »
    assert [args[1] for args in watch] == ["Mon site ne répond plus", "Mon site répond de nouveau"]
    assert watch[1][2] == "Coupure d'environ 10 min."
    history = page_watch._read()["pages"][0]["history"]
    assert [point[1] for point in history] == [120, None, None, None, 140]


def test_checks_follow_each_pages_rhythm(watch, monkeypatch):
    monkeypatch.setattr(page_watch.web_fetch, "fetch", lambda url: PAGE)
    monkeypatch.setattr(page_watch.web_fetch, "probe", lambda url: {"ok": True, "status": 200, "ms": 9, "error": ""})
    hourly = page_watch.add({"url": "https://a.example", "every": 60})
    fast = page_watch.add({"url": "https://b.example", "mode": "online", "every": 5})
    paused = page_watch.add({"url": "https://c.example", "paused": True})
    assert sorted(page_watch.watch(now=10_000)) == sorted([hourly["id"], fast["id"]])
    assert page_watch.watch(now=10_000 + 6 * 60) == [fast["id"]]
    assert paused["id"] not in page_watch.watch(now=10_000 + 3600)


@pytest.mark.parametrize(
    "fields",
    [
        {"url": "ftp://x.example"},
        {"url": "pas une adresse"},
        {"url": "https://x.example", "mode": "autre"},
        {"url": "https://x.example", "every": 2},
        {"url": "https://x.example", "selector": "div > p"},
    ],
)
def test_refused_settings(watch, fields):
    with pytest.raises(ValueError):
        page_watch.add(fields)


def test_probe_never_reaches_the_house(monkeypatch):
    monkeypatch.setattr(
        web_fetch.socket, "getaddrinfo", lambda host, port: [(None, None, None, None, ("192.168.1.1", port))]
    )
    assert web_fetch.probe("https://box.example") == {
        "ok": False, "status": None, "ms": None, "error": "adresse refusée (pas une page publique)",
    }  # fmt: skip


def test_connection_goes_to_the_checked_address(monkeypatch):
    """Pas de deuxième résolution du nom : on se connecte à l'adresse vérifiée, avec le vrai nom pour le
    certificat (un site ne peut pas changer d'adresse entre-temps pour viser la maison)."""
    import contextlib

    monkeypatch.setattr(
        web_fetch.socket, "getaddrinfo", lambda host, port: [(None, None, None, None, ("93.184.216.34", port))]
    )
    calls = []

    class Answer:
        status_code, is_redirect, encoding, headers = 200, False, "utf-8", {}

        def iter_bytes(self):
            yield b"<p>ok</p>"

    @contextlib.contextmanager
    def stream(method, url, **options):
        calls.append((url, options["headers"]["Host"], options["extensions"]))
        yield Answer()

    monkeypatch.setattr(web_fetch.httpx, "stream", stream)
    assert web_fetch.fetch("https://boutique.example:8443/page?x=1") == "<p>ok</p>"
    assert calls == [
        ("https://93.184.216.34:8443/page?x=1", "boutique.example:8443", {"sni_hostname": "boutique.example"})
    ]
    assert not web_fetch.public("https://moi:secret@boutique.example/")  # pas d'identifiants dans l'adresse


def test_versions_are_kept_and_shown(watch, monkeypatch):
    html = {"now": "<p>Prix : 120 €</p>"}
    monkeypatch.setattr(page_watch.web_fetch, "fetch", lambda url: html["now"])
    page = page_watch.add({"url": "https://a.example"})
    first = page_watch.check(page["id"])["first_at"]
    html["now"] = "<p>Prix : 95 €</p>"
    change = page_watch.check(page["id"])["changes"][0]
    assert page_watch.version(page["id"], first) == ["Prix : 120 €"]
    assert page_watch.version(page["id"], change["at"]) == ["Prix : 95 €"]
    with pytest.raises(KeyError):
        page_watch.version(page["id"], 12345)  # pas une heure de changement : jamais un fichier au hasard
    monkeypatch.setattr(page_watch, "MAX_CHANGES", 1)
    for price in ("90", "80"):
        html["now"] = f"<p>Prix : {price} €</p>"
        page_watch.check(page["id"])
    kept = sorted(name for name in __import__("os").listdir(page_watch.TEXT_DIR) if name.startswith(page["id"] + "."))
    assert len(kept) == 3  # le dernier lu, la première lecture et le seul changement gardé
    page_watch.delete(page["id"])
    assert not __import__("os").listdir(page_watch.TEXT_DIR)


def test_export_and_import(watch):
    page_watch.add({"url": "https://a.example", "selector": ".prix", "keywords": "promo"})
    exported = page_watch.export()
    assert exported["pages"][0]["selector"] == ".prix" and "changes" not in exported["pages"][0]
    assert page_watch.import_pages(exported)["skipped"] == 1  # déjà là
    text = "https://b.example/notice\npas une adresse\nhttps://a.example\nftp://c.example\n"
    answer = page_watch.import_pages(text, "rob")
    assert answer == {"added": 2, "skipped": 0, "refused": []}  # a.example sans morceau : une autre veille
    with pytest.raises(ValueError):
        page_watch.import_pages(42)
    answer = page_watch.import_pages({"pages": [{"url": "https://d.example", "every": 3}]})
    assert answer["added"] == 0 and "Tous les combien" in answer["refused"][0]
