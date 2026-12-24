"""Un bac à sable pour essayer pour de vrai les scripts qui touchent aux disques (tests/test_disk_scripts_*.py).

Les disques sont de vrais périphériques en boucle (un fichier vu comme un disque, avec ses partitions) : formatés,
montés, remplis de fichiers. Le script tourne dans son propre espace de montages (unshare -m) où /etc, /srv, /run,
/opt et /dev/mapper sont des copies jetables : il croit écrire dans /etc/fstab ou monter /srv/data, le vrai
système n'est jamais touché. Les commandes qu'on ne peut pas lancer ici (docker, systemctl…) sont remplacées par
de petits scripts qui notent leur appel dans calls.log.

Il faut être root et pouvoir créer des disques en boucle : sinon les essais sont sautés (ils tournent en root sur
GitHub, comme ici).

Sommaire :
  needs_loop_disks       : saute l'essai sans root ou sans disque en boucle
  Sandbox(tmp_path)      : le bac à sable (la fixture « sandbox » de tests/conftest.py en donne un neuf par essai)
    .disk(name, mb, partitions)  : un disque en boucle (GPT, une partition par taille en Mo, 0 = le reste)
    .format(device, files)       : ext4 et des fichiers dedans (« dossier/nom » crée le dossier)
    .fake(name, body)            : remplace une commande (le corps reçoit ses arguments)
    .run(command, before, after) : lance une commande dans le bac à sable ; renvoie le résultat
    .calls()                     : les appels notés par les fausses commandes
    .path(name)                  : où se trouve, hors du bac à sable, ce que le script voit sous /etc, /srv…
    .close()                     : libère les disques
  digest(device)         : l'empreinte de tout le contenu d'un disque
  read_files(device, folder) : {nom: contenu} des fichiers d'une partition ext4 (montée à part, en lecture seule)
  fs_bytes(device)       : la taille du système de fichiers ext4
  size_bytes(device)     : la taille du périphérique
"""

import hashlib
import os
import shutil
import subprocess

import pytest

ISOLATED = ("/etc", "/srv", "/run", "/opt", "/dev/mapper")
DEFAULT_FAKES = ("docker", "systemctl", "tailscale")


def _loop_disks_work():
    if os.geteuid() != 0 or not shutil.which("losetup") or not shutil.which("sgdisk"):
        return False
    found = subprocess.run(["losetup", "-f"], capture_output=True, text=True)
    return found.returncode == 0


needs_loop_disks = pytest.mark.skipif(not _loop_disks_work(), reason="root et disques en boucle nécessaires")


def _sh(*args, **options):
    return subprocess.run(args, check=True, capture_output=True, text=True, **options).stdout.strip()


def digest(device):
    with open(device, "rb") as disk:
        return hashlib.file_digest(disk, "sha256").hexdigest()


def size_bytes(device):
    return int(_sh("blockdev", "--getsize64", device))


def fs_bytes(device):
    header = _sh("dumpe2fs", "-h", device)
    values = dict(line.split(":", 1) for line in header.splitlines() if ":" in line)
    return int(values["Block count"]) * int(values["Block size"])


def read_files(device, folder):
    """Les fichiers d'une partition, lus depuis un montage à part en lecture seule (`folder` : un dossier vide)."""
    os.makedirs(folder, exist_ok=True)
    _sh("mount", "-o", "ro,noload", device, folder)
    try:
        found = {}
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                found[name] = open(path, "rb").read()
        return found
    finally:
        _sh("umount", folder)


class Sandbox:
    def __init__(self, tmp_path):
        self.root = tmp_path
        self.devices = []
        self.fakes = tmp_path / "fakes"
        self.fakes.mkdir()
        self.log = tmp_path / "calls.log"
        self.log.write_text("")
        for name in ISOLATED:
            copy = tmp_path / ("iso" + name.replace("/", "_"))
            copy.mkdir()
        shutil.copytree("/etc", tmp_path / "iso_etc", symlinks=True, dirs_exist_ok=True)
        (tmp_path / "iso_srv" / "data").mkdir()
        (tmp_path / "iso_opt" / "stacks").mkdir()
        for name in DEFAULT_FAKES:
            self.fake(name, "")

    def disk(self, name, mb, partitions=()):
        image = self.root / f"{name}.img"
        with open(image, "wb") as file:
            file.truncate(mb * 1024 * 1024)
        device = _sh("losetup", "-f", "--show", "-P", str(image))
        self.devices.append(device)
        for number, size in enumerate(partitions, start=1):
            end = f"+{size}M" if size else "0"
            _sh("sgdisk", f"-n{number}:0:{end}", f"-t{number}:8300", device)
        if partitions:
            _sh("partprobe", device)
            _sh("udevadm", "settle")
        return device

    def format(self, device, files=None):
        _sh("mkfs.ext4", "-q", "-F", device)
        if files:
            folder = self.root / "remplissage"
            folder.mkdir(exist_ok=True)
            _sh("mount", device, str(folder))
            for name, content in files.items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(content)
            _sh("umount", str(folder))

    def fake(self, name, body):
        path = self.fakes / name
        path.write_text(f'#!/bin/bash\necho "{name} $*" >> {self.log}\n{body}\n')
        path.chmod(0o755)

    def run(self, command, before="", after=""):
        """Lance `command` (liste) dans son espace de montages, entre `before` et `after` (du shell : monter
        /srv/data avant, regarder ce qui est monté après). Le code de sortie est celui de la commande."""
        # /dev/mapper manque quand le noyau n'a jamais ouvert de disque chiffré : un dossier vide suffit
        binds = "mkdir -p /dev/mapper\n" + "".join(
            f"mount --bind {self.root}/iso{name.replace('/', '_')} {name}\n" for name in ISOLATED
        )
        runner = self.root / "runner.sh"
        runner.write_text(
            f'set -e\nmount --make-rprivate /\n{binds}{before}\nset +e\n"$@"\ncode=$?\n{after}\nexit $code\n'
        )
        environment = {**os.environ, "PATH": f"{self.fakes}:{os.environ['PATH']}"}
        return subprocess.run(
            ["unshare", "-m", "bash", str(runner), *command],
            capture_output=True,
            text=True,
            env=environment,
            timeout=120,
        )

    def calls(self):
        return self.log.read_text().splitlines()

    def path(self, name):
        """Le chemin, hors du bac à sable, de ce que le script voit sous /etc, /srv, /run ou /opt."""
        top, rest = ("/" + name.strip("/")).split("/")[1], name.strip("/").split("/", 1)[1:]
        return self.root.joinpath(f"iso_{top}", *rest)

    def close(self):
        for device in self.devices:
            subprocess.run(["losetup", "-d", device], capture_output=True)
