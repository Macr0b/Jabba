"""Outils en option de l'Établi (Vaultwarden, Immich, Time Machine) : installation fixée côté serveur."""

import os
import subprocess

import pytest

from host import actions, catalog
from services import optional_tools, tool_credentials


def _play(tmp_path, commande, entry=""):
    """Joue le script d'installation dans un dossier à part ; docker et tailscale notent ce qu'on leur demande."""
    tools = tmp_path / "outils"
    tools.mkdir(exist_ok=True)
    log = tmp_path / "journal"
    for outil in ("docker", "tailscale"):
        (tools / outil).write_text(f'#!/bin/sh\necho "{outil} $*" >> {log}\n')
        (tools / outil).chmod(0o755)
    dossier = tmp_path / "pile"
    args = [str(dossier), *commande[4:]]
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}
    output = subprocess.run(["sh", "-c", commande[2], *args], input=entry, capture_output=True, text=True, env=env)
    return output, dossier, log


def test_immich_secret_drawn_and_kept(tmp_path):
    commande, delai = actions.build("install_optional_tool", {"tool": "immich"})
    assert commande[3] == "/opt/stacks/immich" and delai == 1800
    commande[6] = ""  # pas de préparation sur la machine de test (/srv/data)
    output, dossier, log = _play(tmp_path, commande)
    assert output.returncode == 0, output.stderr
    settings = (dossier / ".env").read_text()
    assert "DB_PASSWORD=" in settings and catalog.SECRET_MARK not in settings
    secret = settings.split("DB_PASSWORD=")[1].split()[0]
    assert len(secret) == 48
    assert oct((dossier / ".env").stat().st_mode)[-3:] == "600"
    assert (dossier / "compose.yaml").read_text() == catalog.IMMICH_COMPOSE
    lines = [
        line_ for line_ in log.read_text().splitlines() if not line_.startswith(("tailscale status", "tailscale ip"))
    ]
    assert lines == ["docker compose up -d", "tailscale serve --bg --https=2283 http://127.0.0.1:2283"]
    _play(tmp_path, commande)  # réinstallé : le secret (et donc la base) est gardé
    assert (dossier / ".env").read_text() == settings


def test_time_machine_password_through_standard_input(tmp_path):
    word = "Une-phrase:de+passe=a@b%c!d?e*f,g"
    commande, _ = actions.build("install_optional_tool", {"tool": "time-machine"})
    assert word not in " ".join(commande)
    commande[6] = ""
    assert actions.host_input("install_optional_tool", {"tool": "time-machine"}, word) == word
    output, dossier, log = _play(tmp_path, commande, word)
    assert output.returncode == 0, output.stderr
    assert f"PASSWORD='{word}'\n" in (dossier / ".env").read_text()  # recopié tel quel, sans interprétation
    assert "tailscale serve" not in log.read_text()  # pas de page web : pas d'adresse https


@pytest.mark.parametrize(
    "word",
    ["court", "apostrophe'xxxxxxxxxxxxx", "a\nPASSWORD=xxxxxxxxxxxxxxx", "tab\txxxxxxxxxxxxxxxxx", "x" * 129, None],
)
def test_password_refused(word):
    with pytest.raises(actions.ActionError):
        actions.host_input("install_optional_tool", {"tool": "time-machine"}, word)


def test_only_catalog_tools():
    for nom in ("dockge", "jabba-app", "../x", "", None):
        with pytest.raises(actions.ActionError):
            actions.build("install_optional_tool", {"tool": nom})
    commande, _ = actions.build("remove_optional_tool", {"tool": "vaultwarden"})
    assert commande[3:] == ["/opt/stacks/vaultwarden", "8222", ""]
    assert "rm " not in commande[2]  # retirer ne supprime jamais les données


def test_ports_limited_to_the_server():
    """Les pages web des outils ne sont joignables que par Tailscale (https), jamais directement depuis le réseau."""
    assert '"127.0.0.1:8222:80"' in catalog.VAULTWARDEN_COMPOSE
    assert '"127.0.0.1:2283:2283"' in catalog.IMMICH_COMPOSE


def test_catalog_and_memory(monkeypatch):
    monkeypatch.setattr(optional_tools.measurements, "memory", lambda: {"total": 8 * 1024**3, "used": 5 * 1024**3})
    budget = optional_tools.memory_budget(
        {"nextcloud": {"memory": 600 * 1024**2}, "jellyfin": {"memory": 400 * 1024**2}}
    )
    assert budget == {"total": 8 * 1024**3, "used": 5 * 1024**3, "tools": 1000 * 1024**2, "free": 3 * 1024**3}
    listing = {outil["id"]: outil for outil in optional_tools.catalog({"vaultwarden"})}
    assert listing["vaultwarden"]["installed"] and not listing["immich"]["installed"]
    assert listing["immich"]["memory"] == 3 * 1024**3 and "password" not in listing["time-machine"]


def test_install_as_a_long_task(monkeypatch, tmp_path):
    monkeypatch.setattr(tool_credentials, "CREDENTIALS_FILE", str(tmp_path / "identifiants.json"))
    monkeypatch.setattr(tool_credentials.config, "DEMO", False)
    started = []
    monkeypatch.setattr(
        optional_tools.background_tasks, "start_task", lambda *a, **k: started.append(a) or {"id": "t1"}
    )
    assert optional_tools.install("vaultwarden", "rob") == {"id": "t1"}
    assert started[0][1:] == ("install_optional_tool", {"tool": "vaultwarden"}, "rob", "vaultwarden", "")
    assert tool_credentials.read("vaultwarden") is None  # son compte se crée dans Vaultwarden lui-même
    # Time Machine : rien à taper, Jabba tire un mot de passe au sort et le reprend s'il est rallumé.
    optional_tools.install("time-machine", "rob")
    word = started[1][-1]
    assert len(word) == 24 and actions.host_input("install_optional_tool", {"tool": "time-machine"}, word) == word
    optional_tools.install("time-machine", "rob")
    assert started[2][-1] == word
    assert tool_credentials.read("time-machine") == {
        "username": "timemachine",
        "password": word,
        "created_by_jabba": True,
    }
    assert (tmp_path / "identifiants.json").stat().st_mode & 0o077 == 0  # lisible par l'appli seule
    with pytest.raises(actions.ActionError):
        optional_tools.install("inconnu", "rob")


def test_new_catalog_tools():
    for outil in ("adguard-home", "immich"):
        commande, _ = actions.build("install_optional_tool", {"tool": outil})
        assert commande[3] == f"/opt/stacks/{outil}"
    assert (
        '"127.0.0.1:3000:3000/tcp"' in catalog.ADGUARD_COMPOSE and '"${IP_LOCALE}:53:53/tcp"' in catalog.ADGUARD_COMPOSE
    )
    ports = [outil["port_local"] for outil in catalog.OPTIONAL_TOOLS.values() if outil["port_local"]]
    assert len(ports) == len(set(ports)) and not {8090, 5001, 9000, 8443} & set(ports)  # aucun port déjà pris
    assert catalog.OPTIONAL_TOOLS["nextcloud"]["port_local"] == 8081  # les ports de l'ancienne installation
    assert catalog.OPTIONAL_TOOLS["jellyfin"]["port_local"] == 8096  # (guide), gardés tels quels


def test_tools_jabba_does_itself_are_no_longer_offered():
    """Homebox (Mémoire d'atelier), Paperless (Papiers), changedetection (Veille des pages), comme ntfy avant
    eux : plus au catalogue ; encore installés quelque part, leur carte propose de les désinstaller."""
    from services import tools

    for retired in ("ntfy", "homebox", "paperless", "changedetection"):
        assert retired not in catalog.OPTIONAL_TOOLS and retired in tools.RETIRED
    commande, _ = actions.build("remove_leftover_tool", {"tool": "changedetection"})
    assert commande[-3:-1] == ["/opt/stacks/changedetection", "5005"]


@pytest.mark.parametrize(
    "word",
    ["Avec des espaces et é accents", "dollar$HOME-et-\\-barre", 'guillemet"xxxxxxxxxxxxx', "#dièse&et<chevrons>"],
)
def test_password_accepts_anything_but_an_apostrophe(word):
    assert actions.host_input("install_optional_tool", {"tool": "time-machine"}, word) == word


def test_password_quoted_in_the_env_file(tmp_path):
    """Écrit entre apostrophes : Docker Compose ne lit ni $ ni # ni espace comme du code."""
    word = "dollar$HOME #pas-un-commentaire"
    commande, _ = actions.build("install_optional_tool", {"tool": "time-machine"})
    commande[6] = ""
    output, dossier, _ = _play(tmp_path, commande, word)
    assert output.returncode == 0, output.stderr
    assert f"PASSWORD='{word}'\n" in (dossier / ".env").read_text()


def test_adguard_listens_on_the_server_addresses(tmp_path):
    """Pas sur 0.0.0.0:53 (pris par le résolveur de Debian) : l'adresse de la maison et celle de Tailscale."""
    assert '"53:53' not in catalog.ADGUARD_COMPOSE and '"${IP_LOCALE}:53:53/udp"' in catalog.ADGUARD_COMPOSE
    assert '"${IP_TAILSCALE}:53:53/udp"' in catalog.ADGUARD_COMPOSE
    assert "ip_nonlocal_bind=1" in catalog.OPTIONAL_TOOLS["adguard-home"]["prepare"]
    commande, _ = actions.build("install_optional_tool", {"tool": "adguard-home"})
    commande[6] = ""  # pas de préparation (sysctl) pendant le test
    tools = tmp_path / "outils"
    tools.mkdir()
    (tools / "ip").write_text("#!/bin/sh\necho '1.1.1.1 via 192.168.1.254 dev enp1s0 src 192.168.1.50 uid 1000'\n")
    (tools / "tailscale").write_text('#!/bin/sh\n[ "$1" = ip ] && echo 100.64.0.7\nexit 0\n')
    (tools / "docker").write_text("#!/bin/sh\nexit 0\n")
    for outil in tools.iterdir():
        outil.chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}
    output = subprocess.run(
        ["sh", "-c", commande[2], str(tmp_path / "pile"), *commande[4:]],
        input="",
        text=True,
        capture_output=True,
        env=env,
        timeout=10,
    )
    assert output.returncode == 0, output.stderr
    assert (tmp_path / "pile" / ".env").read_text().split() == ["IP_LOCALE=192.168.1.50", "IP_TAILSCALE=100.64.0.7"]


def test_adguard_without_tailscale_or_route(tmp_path):
    """Adresses introuvables : deux adresses locales différentes, jamais 0.0.0.0 ni deux fois la même."""
    commande, _ = actions.build("install_optional_tool", {"tool": "adguard-home"})
    commande[6] = ""
    tools = tmp_path / "outils"
    tools.mkdir()
    for nom in ("ip", "tailscale", "docker"):
        (tools / nom).write_text("#!/bin/sh\nexit 0\n")
        (tools / nom).chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}
    output = subprocess.run(
        ["sh", "-c", commande[2], str(tmp_path / "pile"), *commande[4:]],
        input="",
        text=True,
        capture_output=True,
        env=env,
        timeout=10,
    )
    assert output.returncode == 0, output.stderr
    assert (tmp_path / "pile" / ".env").read_text().split() == ["IP_LOCALE=127.0.0.1", "IP_TAILSCALE=127.0.0.2"]


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(tool_credentials, "CREDENTIALS_FILE", str(tmp_path / "identifiants.json"))
    monkeypatch.setattr(tool_credentials.config, "DEMO", False)
    return tmp_path / "identifiants.json"


def test_logins_noted_by_you(vault):
    """Pour un outil où tu as créé ton compte : noté une fois, relu, modifié, oublié."""
    assert tool_credentials.read("immich") is None
    tool_credentials.save("immich", "  rob  ", "phrase avec espaces et accents é€ '\"")
    assert tool_credentials.read("immich") == {
        "username": "rob",
        "password": "phrase avec espaces et accents é€ '\"",
        "created_by_jabba": False,
    }
    assert vault.stat().st_mode & 0o077 == 0  # lisible par l'appli seule
    tool_credentials.save("immich", "rob", "autre")
    assert tool_credentials.read("immich")["password"] == "autre"
    tool_credentials.save("vaultwarden", "rob", "dock")
    tool_credentials.forget("immich")
    assert tool_credentials.read("immich") is None
    assert tool_credentials.read("vaultwarden")["password"] == "dock"  # les autres restent


def test_account_created_by_jabba_untouchable(vault):
    mot_de_passe = tool_credentials.password_for("adguard-home")
    for action in (
        lambda: tool_credentials.save("adguard-home", "admin", "x"),
        lambda: tool_credentials.forget("adguard-home"),
    ):
        with pytest.raises(ValueError, match="créé par Jabba"):
            action()
    assert tool_credentials.read("adguard-home") == {
        "username": "admin",
        "password": mot_de_passe,
        "created_by_jabba": True,
    }


@pytest.mark.parametrize(
    "outil, identifiant, mot_de_passe",
    [
        ("jabba-app", "rob", "x"),  # pas un outil où l'on se connecte
        ("adresses", "rob", "x"),
        ("../etc", "rob", "x"),
        ("immich", "", "x"),
        ("immich", "   ", "x"),
        ("immich", None, "x"),
        ("immich", "a" * 201, "x"),
        ("immich", "rob\n", "x\nsuite"),
        ("immich", "rob", ""),
        ("immich", "rob", None),
        ("immich", "rob", 1234),
        ("immich", "rob", "x" * 501),
        ("immich", "rob", "avec\x00nul"),
    ],
)
def test_logins_refused(vault, outil, identifiant, mot_de_passe):
    with pytest.raises(ValueError):
        tool_credentials.save(outil, identifiant, mot_de_passe)
    assert tool_credentials.read(outil) is None


def test_a_noted_account_never_becomes_a_drawn_password(vault):
    """Fichier abîmé ou ancien : une entrée qui n'est pas du bon type est ignorée, jamais renvoyée de travers."""
    vault.write_text('{"adguard-home": {"identifiant": "x", "mot_de_passe": "y"}, "homebox": "chaine"}')
    assert tool_credentials.read("homebox") is None
    assert tool_credentials.read("adguard-home") is None
    assert isinstance(tool_credentials.password_for("adguard-home"), str)


@pytest.mark.parametrize(
    "name", ["nextcloud", "jabba-app", "acces-domaine", "vaultwarden", "adresse-ntfy", "../etc", "", "A"]
)
def test_leftover_removal_never_touches_a_known_tool(name):
    with pytest.raises(actions.ActionError):
        actions.build("remove_leftover_tool", {"tool": name})


def test_leftover_tool_removed_entirely(monkeypatch):
    """ntfy, resté d'une ancienne version : « Désinstaller » retire tout, en tâche longue."""
    commande, _ = actions.build("remove_leftover_tool", {"tool": "ntfy"})
    assert commande[-3:] == ["/opt/stacks/ntfy", "", ""] and "docker compose down -v" in commande[2]
    commande, _ = actions.build("remove_leftover_tool", {"tool": "homebox"})
    assert commande[-3:] == ["/opt/stacks/homebox", "7745", ""]  # son port Tailscale est fermé aussi
    commande, _ = actions.build("remove_leftover_tool", {"tool": "paperless"})  # ses dossiers, s'ils sont vides
    assert commande[-3:-1] == ["/opt/stacks/paperless", "8000"] and "Paperless-a-classer" in commande[-1]
    assert 'rmdir "$folder"' in commande[2] and "rm -rf /srv" not in commande[2]
    started = []
    monkeypatch.setattr(
        optional_tools.background_tasks, "start_task", lambda *a, **k: started.append(a) or {"id": "t1"}
    )
    assert optional_tools.remove_leftover("ntfy", "rob") == {"id": "t1"}
    assert started[0][1:] == ("remove_leftover_tool", {"tool": "ntfy"}, "rob", "ntfy")
    started.clear()
    with pytest.raises(actions.ActionError):
        optional_tools.remove_leftover("nextcloud", "rob")


def test_leftover_flag_on_the_card():
    from services import tools

    ntfy = tools._tool("ntfy", {"folder": "/opt/stacks/ntfy", "containers": []})
    nextcloud = tools._tool("nextcloud", {"folder": "/opt/stacks/nextcloud", "containers": []})
    elsewhere = tools._tool("essai", {"folder": "/home/rob/essai", "containers": []})
    assert ntfy["leftover"] and not nextcloud["leftover"] and not elsewhere["leftover"]
    homebox = tools._tool("homebox", {"folder": "/opt/stacks/homebox", "containers": []})
    assert homebox["leftover"] and homebox["name"] == "Homebox" and "Atelier" in homebox["role"]


def test_menu_follows_the_arranged_order(monkeypatch):
    """Le menu suit l'ordre rangé (menu ou Accueil, c'est le même) ; les favoris puis l'ordre de Jabba ensuite."""
    for tool_id in optional_tools.BUILT_IN:
        monkeypatch.setitem(optional_tools.BUILT_IN[tool_id], "active", lambda: True)
    ids = lambda tools: [tool["id"] for tool in tools]  # noqa: E731
    default = ids(optional_tools.menu_tools([]))
    assert default == list(optional_tools.BUILT_IN)
    assert ids(optional_tools.menu_tools(["photos"]))[0] == "photos"
    arranged = ids(optional_tools.menu_tools(["photos"], ["veille", "immich", "papiers"]))
    assert arranged[:3] == ["veille", "papiers", "photos"]  # un identifiant inconnu (immich) ne gêne pas
    assert sorted(arranged) == sorted(default)
    # chaque outil a son groupe du menu (Médias et papiers, ou Maison et atelier)
    groups = {tool["id"]: tool["group"] for tool in optional_tools.menu_tools([])}
    assert groups == {
        "atelier": "home",
        "courses": "home",
        "taches": "home",
        "veille": "home",
        "papiers": "media",
        "photos": "media",
        "videotheque": "media",
    }
