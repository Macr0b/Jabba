"""Le déménagement du serveur (host/scripts/server_move.sh, move_cancel.sh), sur une vraie clé en boucle.

La clé est montée en lecture seule, comme Jabba ajoute les disques externes, avec des fichiers à elle. Ce qui compte :
  - la copie va dans <clé>/.demenagement-jabba, les fichiers de la clé et ceux du serveur ne bougent pas, et la clé
    revient en lecture seule ;
  - une clé trop petite : rien n'est arrêté, rien n'est écrit ;
  - un arrêt en route : les outils arrêtés repartent, la copie inachevée est effacée ;
  - changer d'avis efface la copie, seulement elle, et ne relance que des outils de /opt/stacks.

Sommaire :
  key                    : la clé en boucle (format ext4, en lecture seule), avec un fichier à elle
  move(…)                : lance la copie telle que le serveur la compose, la clé montée sur /srv/disques/cle
  test_*                 : les règles
"""

import json

import pytest
from disk_sandbox import needs_loop_disks, read_files

from host import actions
from services import server_move

pytestmark = needs_loop_disks
MOUNT = "/srv/disques/cle"
LOOK = f"findmnt -n -o OPTIONS {MOUNT} > /run/options; ls -A {MOUNT} > /run/reste"


def _key(sandbox, mb, files):
    disk = sandbox.disk("cle", mb)
    sandbox.format(disk, files)
    return disk


@pytest.fixture
def key(sandbox):
    return _key(sandbox, 120, {"mes-photos.txt": b"a garder"})


def _server(sandbox):
    """Ce que le serveur a à copier : un outil dans /opt/stacks, des fichiers dans /srv/data ; deux outils tournent."""
    sandbox.path("/opt/stacks/nextcloud").mkdir()
    (sandbox.path("/opt/stacks/nextcloud") / "compose.yaml").write_text("services: {}\n")
    (sandbox.path("/srv/data") / "papiers.pdf").write_bytes(b"un papier" * 1000)
    running = 'printf "/opt/stacks/nextcloud\\n/opt/stacks/jabba-app\\n"'
    sandbox.fake("docker", f'[ "$1" = ps ] && {running}; true')
    sandbox.fake("crontab", "")


def move(sandbox, disk, with_files=True):
    text = server_move.move_script(MOUNT, with_files, "/run")
    before = f"mkdir -p {MOUNT}\nmount -o ro {disk} {MOUNT}\n"
    answer = sandbox.run(["bash", "-c", text], before=before, after=LOOK)
    return answer, json.loads(sandbox.path("/run/demenagement-etat.json").read_text())


def _stack_calls(sandbox, verb):
    return [call for call in sandbox.calls() if call.startswith("docker compose") and call.endswith(verb)]


def test_the_copy_goes_next_to_the_files_of_the_key(sandbox, key):
    _server(sandbox)
    answer, result = move(sandbox, key)
    assert result["code"] == 0, answer.stderr
    assert sandbox.path("/run/reste").read_text().split() == [".demenagement-jabba", "lost+found", "mes-photos.txt"]
    assert sandbox.path("/run/options").read_text().startswith("ro,")  # rendue en lecture seule
    assert _stack_calls(sandbox, "stop") == ["docker compose --project-directory /opt/stacks/nextcloud stop"]
    assert read_files(key, str(sandbox.root / "lecture")) == {"mes-photos.txt": b"a garder"}
    assert (sandbox.path("/srv/data") / "papiers.pdf").read_bytes() == b"un papier" * 1000


def test_a_key_too_small_stops_nothing_and_writes_nothing(sandbox):
    disk = _key(sandbox, 20, {"mes-photos.txt": b"a garder"})
    _server(sandbox)
    (sandbox.path("/srv/data") / "film.mkv").write_bytes(b"\0" * 30 * 1024 * 1024)
    _, result = move(sandbox, disk)
    assert result["code"] == 12 and result["needed"] > result["free"]
    assert sandbox.path("/run/reste").read_text().split() == ["lost+found", "mes-photos.txt"]
    assert sandbox.path("/run/options").read_text().startswith("ro,")
    assert not _stack_calls(sandbox, "stop")


def test_a_failure_on_the_way_restarts_the_tools_and_erases_the_unfinished_copy(sandbox, key):
    _server(sandbox)
    sandbox.fake("tar", "exit 2")  # la copie des outils échoue
    _, result = move(sandbox, key)
    assert result["code"] == 14 and result["step"] == "tools"
    assert _stack_calls(sandbox, "start") == ["docker compose --project-directory /opt/stacks/nextcloud start"]
    assert sandbox.path("/run/reste").read_text().split() == ["lost+found", "mes-photos.txt"]
    assert sandbox.path("/run/options").read_text().startswith("ro,")


def test_cancelling_a_move_erases_only_the_copy(sandbox):
    files = {
        "mes-photos.txt": b"a garder",
        ".demenagement-jabba/outils-arretes": b"/opt/stacks/nextcloud\n/etc/ailleurs\n",
        ".demenagement-jabba/outils.tar": b"copie",
        ".demenagement-jabba.tmp/morceau": b"copie en cours",
    }
    disk = _key(sandbox, 80, files)
    command, _ = actions.build("cancel_server_move", {"disk": MOUNT})
    answer = sandbox.run(command, before=f"mkdir -p {MOUNT}\nmount -o ro {disk} {MOUNT}\n", after=LOOK)
    assert answer.returncode == 0, answer.stderr
    assert sandbox.path("/run/reste").read_text().split() == ["lost+found", "mes-photos.txt"]
    assert sandbox.path("/run/options").read_text().startswith("ro,")
    assert _stack_calls(sandbox, "start") == ["docker compose --project-directory /opt/stacks/nextcloud start"]
    assert read_files(disk, str(sandbox.root / "lecture")) == {"mes-photos.txt": b"a garder"}
