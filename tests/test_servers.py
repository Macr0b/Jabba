"""Mes serveurs (services/servers.py, routes/servers.py) : une liste de raccourcis vers d'autres serveurs Jabba,
des adresses vérifiées, la couleur de chacun, la recherche sur le réseau Tailscale, et /api/hello qui ne dit que le
nom et la couleur."""

import json

import pytest

from services import servers


@pytest.fixture(autouse=True)
def fichier(tmp_path, monkeypatch):
    monkeypatch.setattr(servers, "FILE", str(tmp_path / "serveurs.json"))
    monkeypatch.setattr(servers.activity_log, "record", lambda *a, **k: None)


def test_addresses_are_cleaned_and_checked():
    assert servers.clean_url("serveur-fablab.exemple.ts.net/") == "https://serveur-fablab.exemple.ts.net"
    assert servers.clean_url("http://Serveur.Exemple.ts.net") == "https://serveur.exemple.ts.net"
    for bad in ("", "javascript:alert(1)", "https://serveur/chemin", "serveur", "https://a b.ts.net"):
        with pytest.raises(ValueError):
            servers.clean_url(bad)


def test_add_list_remove_and_color():
    servers.add("serveur-fablab.exemple.ts.net", "", "bleu", "admin")
    listing = servers.listing("serveur-test")
    assert listing["own"] == {"name": "serveur-test", "color": "vert"}
    assert listing["servers"] == [
        {"name": "serveur-fablab", "url": "https://serveur-fablab.exemple.ts.net", "color": "bleu"}
    ]
    with pytest.raises(ValueError):
        servers.add("https://serveur-fablab.exemple.ts.net", "Fablab", "bleu", "admin")  # déjà là
    servers.set_color("orange", "admin")
    assert servers.listing("serveur-test")["own"]["color"] == "orange"
    with pytest.raises(ValueError):
        servers.set_color("fluo", "admin")
    assert servers.remove("https://serveur-fablab.exemple.ts.net", "admin") == []


def test_no_more_than_ten():
    for index in range(servers.LIMIT):
        servers.add(f"serveur-{index}.exemple.ts.net", "", "gris", "admin")
    with pytest.raises(ValueError):
        servers.add("serveur-11.exemple.ts.net", "", "gris", "admin")


def test_peers_are_online_linux_devices(monkeypatch):
    status = {
        "Peer": {
            "a": {
                "DNSName": "serveur-fablab.exemple.ts.net.",
                "HostName": "serveur-fablab",
                "Online": True,
                "OS": "linux",
            },
            "b": {"DNSName": "telephone.exemple.ts.net.", "HostName": "telephone", "Online": True, "OS": "iOS"},
            "c": {"DNSName": "vieux.exemple.ts.net.", "HostName": "vieux", "Online": False, "OS": "linux"},
        }
    }
    monkeypatch.setattr(servers.config, "DEMO", False)
    monkeypatch.setattr(servers.commands, "run_action", lambda name, **a: (0, json.dumps(status), ""))
    assert servers.peers() == [{"name": "serveur-fablab", "url": "https://serveur-fablab.exemple.ts.net"}]


def test_hello_says_only_name_and_color(monkeypatch):
    from routes import servers as route
    from security import guard

    monkeypatch.setattr(route, "_own_name", lambda: "serveur-test")
    answer = route.hello()
    assert answer.headers["access-control-allow-origin"] == "*"
    assert json.loads(answer.body) == {"jabba": True, "name": "serveur-test", "color": "vert"}
    assert guard.is_public("/api/hello") and not guard.is_public("/api/hello/plus")
    assert "connect-src 'self' https://*.ts.net;" in guard.PAGE_POLICY
