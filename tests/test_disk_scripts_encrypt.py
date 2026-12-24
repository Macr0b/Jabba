"""Chiffrer le disque de données sur place (host/scripts/data_encrypt.sh), sur un vrai disque en boucle plein de
fichiers.

Les essais ne demandent pas le chiffrement au noyau (il ne l'a pas toujours) : cryptsetup est remplacé par un faux qui note ce qu'on lui demande
(et la taille du système de fichiers à ce moment-là) ; « ouvrir » montre la partition telle quelle, comme le ferait
le disque déchiffré. Tout le reste est réel : démontage, vérification, réduction puis agrandissement du système de
fichiers, /etc/fstab et /etc/crypttab (des copies). Ce qui compte :
  - avant de chiffrer, le système de fichiers laisse libres les 32 Mo de la fin, où va l'en-tête ;
  - à la fin, les fichiers sont tous là, intacts, et le disque reprend toute sa place ;
  - quand ça s'arrête avant de chiffrer (disque occupé, erreurs, phrase absente) : rien n'a changé, le disque est
    remonté et les outils repartent ;
  - une reprise après coupure ne réduit pas une seconde fois.

Sommaire :
  data                   : le disque de données monté sur /srv/data, déclaré dans /etc/fstab
  encrypt(…)             : lance le chiffrement tel que le serveur le compose, avec la phrase posée dans /run
  state(sandbox)         : l'étape écrite par le script (/run/jabba-chiffrement.etat)
  test_*                 : les règles
"""

import os
import subprocess

import pytest
from disk_sandbox import fs_bytes, needs_loop_disks, read_files, size_bytes

from host.action_common import script

pytestmark = needs_loop_disks
FILES = {"facture.pdf": os.urandom(300_000), "notes.txt": "les données à garder\n".encode() * 500}
HEADER = 32 * 1024 * 1024
FSTAB_LINE = "UUID={uuid} /srv/data ext4 defaults,nofail 0 2"


@pytest.fixture
def data(sandbox):
    """La partition du disque de données, avec des fichiers ; cryptsetup et docker remplacés par des faux."""
    disk = sandbox.disk("donnees", 300, [0])
    part = disk + "p1"
    sandbox.format(part, FILES)
    uuid = subprocess.run(["blkid", "-s", "UUID", "-o", "value", part], capture_output=True, text=True).stdout.strip()
    fstab = sandbox.path("/etc/fstab")
    fstab.write_text(fstab.read_text() + FSTAB_LINE.format(uuid=uuid) + "\n")
    sizes = sandbox.root / "taille-au-chiffrement"
    cryptsetup = f"""case "$1" in
  isLuks) [ -e {sandbox.root}/deja-luks ] ;;
  reencrypt) dumpe2fs -h "${{!#}}" 2>/dev/null | awk -F: '/^Block (count|size)/ {{print $2}}' > {sizes} ;;
  open) ln -s "${{@: -2:1}}" "/dev/mapper/${{!#}}" ;;
esac"""
    sandbox.fake("cryptsetup", cryptsetup)
    sandbox.fake("docker", '[ "$1" = ps ] && printf "outil1\\noutil2\\n"; true')
    sandbox.fake("chattr", "")
    return part


def encrypt(sandbox, part, key=True, mounted=True, before=""):
    """Comme host/actions_disks.py : « DEV=… » puis le script ; la phrase dans /run, le disque monté."""
    setup = f"mount {part} /srv/data\n" if mounted else ""
    setup += "printf 'une-phrase-solide' > /run/jabba-cle-donnees\n" if key else ""
    after = "findmnt -n -o SOURCE /srv/data > /run/monte-apres || true"
    return sandbox.run(["bash", "-c", f"DEV={part}\n" + script("data_encrypt")], before=setup + before, after=after)


def state(sandbox):
    lines = sandbox.path("/run/jabba-chiffrement.etat").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines)


def _reencrypt_calls(sandbox):
    return [call for call in sandbox.calls() if call.startswith("cryptsetup reencrypt")]


def test_files_survive_and_the_header_space_is_freed_first(sandbox, data):
    original_fstab = sandbox.path("/etc/fstab").read_text()
    answer = encrypt(sandbox, data)
    assert answer.returncode == 0, answer.stderr
    assert state(sandbox)["step"] == "done"
    block_count, block_size = (int(value) for value in (sandbox.root / "taille-au-chiffrement").read_text().split())
    assert block_count * block_size <= size_bytes(data) - HEADER  # la fin du disque était libre pour l'en-tête
    assert _reencrypt_calls(sandbox) == [
        "cryptsetup reencrypt --encrypt --type luks2 --reduce-device-size 32M --batch-mode --key-file "
        f"/run/jabba-cle-donnees --progress-frequency 5 {data}"
    ]
    assert read_files(data, str(sandbox.root / "lecture")) == FILES
    assert fs_bytes(data) > size_bytes(data) - HEADER  # agrandi : il reprend toute la place
    assert subprocess.run(["e2fsck", "-f", "-n", data], capture_output=True).returncode == 0
    assert not sandbox.path("/run/jabba-cle-donnees").exists()  # la phrase effacée
    assert sandbox.path("/etc/fstab.jabba-avant-chiffrement").read_text() == original_fstab
    assert "/dev/mapper/jabba-data /srv/data ext4 defaults,nofail,noauto 0 2" in sandbox.path("/etc/fstab").read_text()
    assert "\njabba-data UUID=" in "\n" + sandbox.path("/etc/crypttab").read_text()  # ajouté aux lignes d'avant
    assert "docker stop outil1 outil2" in sandbox.calls() and "docker start outil1 outil2" in sandbox.calls()
    # rouvert et remonté (ici, le faux disque déchiffré renvoie vers la partition elle-même)
    assert sandbox.path("/run/monte-apres").read_text().strip() == data
    assert os.readlink(sandbox.root / "iso_dev_mapper" / "jabba-data") == data


def _nothing_changed(sandbox, data, size, reason):
    """Arrêté avant de chiffrer : la raison, le disque remonté, sa taille et ses fichiers intacts, les outils relancés."""
    assert state(sandbox)["step"] == "failed" and reason in state(sandbox)["error"]
    assert not _reencrypt_calls(sandbox)
    assert sandbox.path("/run/monte-apres").read_text().strip() == data
    assert fs_bytes(data) == size
    assert read_files(data, str(sandbox.root / "lecture")) == FILES
    assert "docker start outil1 outil2" in sandbox.calls()
    assert not sandbox.path("/run/jabba-cle-donnees").exists()
    assert not sandbox.path("/etc/crypttab").exists() or "jabba-data" not in sandbox.path("/etc/crypttab").read_text()


def test_a_busy_disk_changes_nothing(sandbox, data):
    size = fs_bytes(data)
    busy = "(cd /srv/data && exec sleep 15 </dev/null >/dev/null 2>&1) &\necho $! > /run/occupe.pid\n"
    answer = encrypt(sandbox, data, before=busy)
    os.kill(int(sandbox.path("/run/occupe.pid").read_text()), 9)
    assert answer.returncode == 1
    _nothing_changed(sandbox, data, size, "encore utilisé")


def test_a_disk_with_errors_changes_nothing(sandbox, data):
    size = fs_bytes(data)
    sandbox.fake("e2fsck", "exit 4")  # des erreurs qu'il n'a pas su réparer
    assert encrypt(sandbox, data).returncode == 1
    _nothing_changed(sandbox, data, size, "erreurs")


def test_without_the_phrase_nothing_is_stopped(sandbox, data):
    assert encrypt(sandbox, data, key=False).returncode == 1
    assert state(sandbox) == {"step": "failed", "error": "Phrase absente."}
    assert not [
        call for call in sandbox.calls() if call.startswith(("docker ps", "docker stop", "cryptsetup reencrypt"))
    ]
    assert sandbox.path("/run/monte-apres").read_text().strip() == data


def test_a_resume_does_not_shrink_again(sandbox, data):
    (sandbox.root / "deja-luks").write_text("")
    size = fs_bytes(data)
    answer = encrypt(sandbox, data, mounted=False)  # après une coupure : la partition est déjà à moitié chiffrée
    assert answer.returncode == 0, answer.stderr
    assert _reencrypt_calls(sandbox) == [
        f"cryptsetup reencrypt --resume-only --key-file /run/jabba-cle-donnees --progress-frequency 5 {data}"
    ]
    block_count, block_size = (int(value) for value in (sandbox.root / "taille-au-chiffrement").read_text().split())
    assert block_count * block_size == size  # pas de seconde réduction
    assert state(sandbox)["step"] == "done"
    assert read_files(data, str(sandbox.root / "lecture")) == FILES
