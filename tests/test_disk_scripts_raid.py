"""Poser un disque neuf dans un miroir (host/scripts/raid_prepare.sh + raid_add.sh), sur de vrais disques en boucle.

Les essais ne demandent pas de miroir au noyau (il n'en a pas toujours) : mdadm est remplacé par un faux qui décrit le miroir et note l'ajout.
Tout le reste est réel : lsblk, wipefs, sgdisk, les tables de partitions, les données. Ce qui compte :
  - le disque sain n'est jamais modifié, pas d'un octet ;
  - le disque neuf reçoit la même table de partitions, avec ses propres identifiants ;
  - un disque refusé (plus petit, monté, disque du système) n'est pas touché, pas d'un octet.

Sommaire :
  mirror                 : un miroir dont le disque sain porte des fichiers
  add_disk(…)            : lance le geste « ajouter un disque » tel que le serveur le compose
  partition_table(disk)  : les partitions (début, fin, type) et l'identifiant du disque, lus par sgdisk
  test_*                 : les règles
"""

import os
import re

import pytest
from disk_sandbox import digest, needs_loop_disks, read_files

from host.action_common import script

pytestmark = needs_loop_disks
FILES = {"plan.txt": b"le plan de la station\n" * 300, "photo.raw": os.urandom(200_000)}


@pytest.fixture
def mirror(sandbox):
    """Le disque sain du miroir : une table GPT, une partition avec des fichiers ; mdadm le dit « active sync »."""
    healthy = sandbox.disk("sain", 200, [0])
    sandbox.format(healthy + "p1", FILES)
    detail = 'case "$*" in "--detail --scan") echo "ARRAY /dev/md0 metadata=1.2 UUID=1:2:3:4" ;;\n'
    detail += f'"--detail /dev/md0") echo "   0     259    1    0      active sync   {healthy}p1" ;; esac'
    sandbox.fake("mdadm", detail)
    return healthy


def add_disk(sandbox, new, before=""):
    """Comme host/actions_raid.py : raid_prepare.sh suivi de raid_add.sh, pour le miroir /dev/md0."""
    text = script("raid_prepare") + script("raid_add")
    return sandbox.run(["sh", "-c", text, "raid_add", "/dev/md0", new], before=before)


def partition_table(disk):
    import subprocess

    printed = subprocess.run(["sgdisk", "-p", disk], capture_output=True, text=True).stdout
    guid = re.search(r"Disk identifier \(GUID\): (\S+)", printed)
    rows = re.findall(r"^\s+\d+\s+(\d+)\s+(\d+)\s+\S+\s+\S+\s+(\S+)", printed, re.M)
    return rows, guid.group(1) if guid else None


def test_a_new_disk_gets_the_same_partitions_and_the_healthy_one_stays_intact(sandbox, mirror):
    before = digest(mirror)
    new = sandbox.disk("neuf", 260)
    answer = add_disk(sandbox, new)
    assert answer.returncode == 0, answer.stderr
    assert answer.stdout.strip().endswith(f"{new}p1")
    assert digest(mirror) == before  # le disque sain : pas un octet de changé
    healthy_rows, healthy_guid = partition_table(mirror)
    new_rows, new_guid = partition_table(new)
    assert new_rows == healthy_rows and new_guid != healthy_guid  # même découpage, identifiants à lui
    assert f"mdadm --manage /dev/md0 --add {new}p1" in sandbox.calls()
    assert "ARRAY /dev/md0" in sandbox.path("/etc/mdadm/mdadm.conf").read_text()  # se réassemble au démarrage
    assert read_files(mirror + "p1", str(sandbox.root / "lecture")) == FILES


def _refused(sandbox, mirror, new, before="", reason=""):
    """Le geste est refusé, avec sa raison, et aucun des deux disques n'a changé."""
    untouched = digest(new), digest(mirror)
    answer = add_disk(sandbox, new, before)
    assert answer.returncode != 0
    assert reason in answer.stderr, answer.stderr
    assert (digest(new), digest(mirror)) == untouched
    assert not [call for call in sandbox.calls() if "--add" in call]


def test_a_smaller_disk_is_refused_untouched(sandbox, mirror):
    small = sandbox.disk("petit", 120, [0])
    sandbox.format(small + "p1", {"a-garder.txt": b"rien ne doit bouger"})
    _refused(sandbox, mirror, small, reason="plus petit")


def test_a_mounted_disk_is_refused_untouched(sandbox, mirror):
    used = sandbox.disk("utilise", 260, [0])
    sandbox.format(used + "p1", {"en-cours.txt": b"on s'en sert"})
    (sandbox.root / "iso_srv" / "disque").mkdir()  # en lecture seule : le montage lui-même n'écrit rien
    _refused(sandbox, mirror, used, before=f"mount -o ro,noload {used}p1 /srv/disque", reason="utilisé")


def test_the_system_disk_is_refused_untouched(sandbox, mirror):
    system = sandbox.disk("systeme", 260, [0])
    sandbox.format(system + "p1", {"systeme.txt": b"le systeme"})
    real = "/usr/bin/findmnt"
    sandbox.fake("findmnt", f'if [ "${{!#}}" = / ]; then echo {system}p1; else exec {real} "$@"; fi')
    _refused(sandbox, mirror, system, reason="disque du système")
