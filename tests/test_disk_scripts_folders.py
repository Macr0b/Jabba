"""Les scripts qui effacent des lignes ou des dossiers, essayés pour de vrai dans le bac à sable : ils n'effacent que
ce qui est à eux, jamais à côté.

  - declare_disk.sh / forget_disk.sh : ajouter puis oublier un disque rend /etc/fstab tel qu'il était ; oublier un
    disque ne retire ni la ligne ni le commentaire d'un autre ; le disque est démonté, ses fichiers intacts ;
  - leftover_remove.sh : un outil retiré disparaît (dossier, adresse), ses dossiers de données seulement s'ils sont
    vides, les autres outils restent ; si l'outil ne s'arrête pas, rien n'est effacé.

Sommaire :
  build(name, args)      : la commande telle que le serveur la compose (host/actions.py)
  test_*                 : les règles
"""

from disk_sandbox import digest, needs_loop_disks

from host import actions

pytestmark = needs_loop_disks
OTHER_DISK = "# Ajouté par l'appli Jabba : Archives\nUUID=1111-2222 /srv/disques/archives exfat ro,nofail 0 0\n"


def build(name, args):
    command, _ = actions.build(name, args)
    return command


def _declare(sandbox, folder, name):
    args = {"folder": folder, "name": name, "uuid": "ABCD-1234", "format": "ext4"}
    return sandbox.run(build("declare_disk", args))


def test_declaring_then_forgetting_a_disk_gives_back_the_same_fstab(sandbox):
    fstab = sandbox.path("/etc/fstab")
    fstab.write_text(fstab.read_text().rstrip("\n") + "\n" + OTHER_DISK.rstrip("\n"))  # sans retour à la ligne final
    before = fstab.read_text()
    assert _declare(sandbox, "photos", "Photos").returncode == 0
    added = fstab.read_text()
    assert added.startswith(before + "\n# Ajouté par l'appli Jabba : Photos\n")
    assert " /srv/disques/photos " in added.splitlines()[-1]
    assert sandbox.path("/srv/disques/photos").is_dir()
    assert _declare(sandbox, "photos", "Photos").returncode == 3  # déjà déclaré : rien d'ajouté
    assert fstab.read_text() == added
    forget = build("forget_disk", {"path": "/srv/disques/photos", "name": "Photos"})
    assert sandbox.run(forget).returncode == 0
    assert fstab.read_text() == before + "\n"  # l'autre disque, sa ligne et son commentaire restent
    assert sandbox.path("/etc/fstab.jabba-bak").read_text() == added
    assert not sandbox.path("/srv/disques/photos").exists()


def test_forgetting_a_mounted_disk_unmounts_it_and_keeps_its_files(sandbox):
    disk = sandbox.disk("cle", 60)
    sandbox.format(disk, {"souvenir.jpg": b"\xff\xd8 une photo"})
    untouched = digest(disk)
    forget = build("forget_disk", {"path": "/srv/disques/cle", "name": "Cle"})
    mount = f"mkdir -p /srv/disques/cle\nmount -o ro,noload {disk} /srv/disques/cle\n"
    answer = sandbox.run(forget, before=mount, after="findmnt /srv/disques/cle > /run/monte || true")
    assert answer.returncode == 0, answer.stderr
    assert sandbox.path("/run/monte").read_text() == ""  # démonté
    assert digest(disk) == untouched


def _leftover(sandbox, compose_fails=False):
    """Paperless retiré du catalogue : son dossier, son adresse, ses dossiers de données ; un autre outil à côté."""
    for folder in ("/opt/stacks/paperless", "/opt/stacks/adresse-paperless", "/opt/stacks/immich"):
        sandbox.path(folder).mkdir(parents=True)
        (sandbox.path(folder) / "compose.yaml").write_text("services: {}\n")
    sandbox.path("/srv/data/downloads/Paperless-a-classer").mkdir(parents=True)
    sandbox.path("/srv/data/Paperless/Documents").mkdir(parents=True)
    (sandbox.path("/srv/data/Paperless/Documents") / "contrat.pdf").write_text("un papier de quelqu'un")
    if compose_fails:
        sandbox.fake("docker", '[ "$1 $2" = "compose down" ] && exit 1; true')
    return sandbox.run(build("remove_leftover_tool", {"tool": "paperless"}))


def test_a_retired_tool_goes_but_not_the_files_of_anyone(sandbox):
    assert _leftover(sandbox).returncode == 0
    assert not sandbox.path("/opt/stacks/paperless").exists()
    assert not sandbox.path("/opt/stacks/adresse-paperless").exists()
    assert sandbox.path("/opt/stacks/immich/compose.yaml").exists()  # l'outil d'à côté reste
    assert not sandbox.path("/srv/data/downloads/Paperless-a-classer").exists()  # vide : retiré
    assert (sandbox.path("/srv/data/Paperless/Documents") / "contrat.pdf").exists()  # un fichier : tout reste
    assert "tailscale serve --https=8000 off" in sandbox.calls()


def test_a_tool_that_does_not_stop_keeps_its_folder(sandbox):
    assert _leftover(sandbox, compose_fails=True).returncode == 1
    assert sandbox.path("/opt/stacks/paperless/compose.yaml").exists()
    assert sandbox.path("/srv/data/downloads/Paperless-a-classer").exists()
