"""Le script d'installation : Dockge hors du Wi-Fi (point 3), pas de groupe docker (point 2)."""

import os
import re
import subprocess

import yaml
from conftest import ROOT

from services import restart_policy

SCRIPT = open(os.path.join(ROOT, "installer.sh")).read()


def test_syntax():
    assert subprocess.run(["bash", "-n", os.path.join(ROOT, "installer.sh")]).returncode == 0


def test_dockge_no_longer_installed():
    """Journaux et configuration de chaque outil sont dans l'Établi : Dockge (qui pilotait tout Docker) n'est plus posé."""
    assert "louislam/dockge" not in SCRIPT and "--https=5001" not in SCRIPT
    assert "mkdir -p /opt/stacks" in SCRIPT


def test_server_account_outside_the_docker_group():
    assert not re.search(r"usermod\s+-aG\s+\S*docker", SCRIPT)
    assert 'gpasswd -d "$MOI" docker' in SCRIPT


def test_wifi_door_runs_as_the_server_account():
    assert "JABBA_UID=" in SCRIPT


def _block(chemin):
    return re.search(r"cat > " + re.escape(chemin) + r" <<'FIN'\n(.*?)\nFIN", SCRIPT, re.S).group(1)


def _execute(script, tmp_path, choice_content=None):
    """Lance un bout de shell avec de faux systemctl / logger / grep sur le fichier de choix."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "log"
    for nom in ("systemctl", "logger"):
        (bin_dir / nom).write_text(f'#!/bin/sh\necho "{nom} $*" >> {log}\n')
        os.chmod(bin_dir / nom, 0o755)
    choice = tmp_path / "redemarrage"
    if choice_content is not None:
        choice.write_text(choice_content)
    r = subprocess.run(
        ["sh", "-c", script.replace("/etc/jabba/redemarrage", str(choice))], env={"PATH": f"{bin_dir}:/usr/bin:/bin"}
    )
    return r.returncode, (log.read_text() if log.exists() else "")


def test_plain_reboot_logged(tmp_path):
    """Plus de kexec : il a figé le démarrage d'un serveur. « redemarrer » fait un redémarrage normal."""
    assert "kexec" not in SCRIPT
    _, log = _execute(_block("/usr/local/sbin/redemarrer"), tmp_path)
    assert log.splitlines() == ["logger -t redemarrer Redémarrage du serveur", "systemctl reboot"]
    assert restart_policy.RESTART_SCRIPT.strip() == _block("/usr/local/sbin/redemarrer").strip()


def test_4am_reboot_only_if_chosen(tmp_path):
    service = _block("/etc/systemd/system/jabba-redemarrage-auto.service")
    assert "ConditionPathExists=/run/reboot-required" in service
    condition = re.search(r"^ExecCondition=/bin/sh -c '(.*)'$", service, re.M).group(1)
    assert _execute(condition, tmp_path, "auto\n")[0] == 0
    for content in (
        "manuel\n",
        "",
        "automatique\n",
        None,
    ):  # tout autre contenu, ou pas de fichier : on ne redémarre pas
        assert _execute(condition, tmp_path, content)[0] != 0
    # Jabba réécrit exactement les mêmes unités quand on change d'avis dans Système.
    assert service.strip() == restart_policy.SERVICE.strip()
    assert _block("/etc/systemd/system/jabba-redemarrage-auto.timer").strip() == restart_policy.TIMER.strip()
    assert "OnCalendar=*-*-* 04:00" in restart_policy.TIMER


def test_reboot_question_at_install():
    assert 'Unattended-Upgrade::Automatic-Reboot "false"' in SCRIPT
    block = SCRIPT.split("if [ ! -f /etc/jabba/redemarrage ]; then")[1].split("\nfi\n")[0]
    assert "</dev/tty" in block  # demandé une seule fois, à la personne
    assert (
        "1) echo auto > /etc/jabba/redemarrage" in block and "*) echo manuel > /etc/jabba/redemarrage" in block
    )  # par défaut : à la main
    assert "RuntimeWatchdogSec=2min" in SCRIPT and "kernel.panic = 10" in SCRIPT
    assert "systemctl reboot" in SCRIPT.split("Redémarrer maintenant")[1]


def test_spin_down_internal_disks_only():
    rule = [line for line in SCRIPT.splitlines() if "hdparm -B 127" in line]
    assert len(rule) == 1
    assert 'ENV{ID_BUS}=="ata"' in rule[0]  # jamais les boîtiers USB
    assert "/usr/bin/timeout 5 /usr/sbin/hdparm" in rule[0]  # jamais plus de 5 s au démarrage


def test_data_disk_never_blocks_boot(tmp_path):
    import re as re_

    awk = re_.search(r"awk ('\$2 == \"/srv/data\".*?\{ print \}')", SCRIPT, re_.S).group(1)
    fstab = tmp_path / "fstab"
    fstab.write_text(
        "UUID=a /srv/data ext4 defaults 0 2\n# UUID=b /srv/data ext4 defaults 0 2\nUUID=c / ext4 defaults 0 1\n"
    )
    output = subprocess.run(["sh", "-c", f"awk {awk} {fstab}"], capture_output=True, text=True, check=True).stdout
    lines = output.splitlines()
    assert lines[0].split()[3] == "defaults,nofail,x-systemd.device-timeout=30s"
    assert lines[1] == "# UUID=b /srv/data ext4 defaults 0 2" and lines[2] == "UUID=c / ext4 defaults 0 1"
    twice = subprocess.run(
        ["sh", "-c", f"awk {awk} {fstab} > {fstab}.2 && awk {awk} {fstab}.2"], capture_output=True, text=True
    ).stdout
    assert twice == output  # relancer le script ne rajoute rien


def test_github_workflows_readable():
    """Un fichier de workflow mal écrit et GitHub ne lance plus rien (ni tests, ni release)."""
    dossier = os.path.join(ROOT, ".github", "workflows")
    for nom in os.listdir(dossier):
        w = yaml.safe_load(open(os.path.join(dossier, nom)))
        assert w.get("jobs"), nom
        assert w.get("name"), nom


def test_tailscale_key_at_install():
    """Une clé donnée une fois : le serveur n'expire plus, et l'appli la reçoit pour les adresses des outils."""
    script = SCRIPT
    assert 'read -rsp "  Colle-la puis Entrée (Entrée seule pour passer) : " CLE_API </dev/tty' in script  # masquée
    assert "^tskey-api-[A-Za-z0-9-]{10,200}$" in script
    assert "curl -fsS -o /dev/null -H @-" in script and 'Bearer $CLE_API" https' not in script  # jamais en argument
    assert '"keyExpiryDisabled":true' in script
    assert "(umask 077 && printf" in script and "unset CLE_API" in script


def test_ups_ready_before_it_is_plugged_in():
    block = SCRIPT.split("# Onduleur branché en USB")[1].split("# ----")[0]
    assert "nut-server nut-client" in block and "driver = usbhid-ups" in block and "port = auto" in block
    assert "LISTEN 127.0.0.1 3493" in block  # jamais joignable depuis le réseau
    assert "MONITOR onduleur@localhost 1 jabba" in block and "POWERDOWNFLAG /etc/killpower" in block
    assert "Restart=always" in block  # branché plus tard : reconnu sans rien faire
    assert "grep -q '^\\[jabba\\]' /etc/nut/upsd.users" in block  # relancé : le mot de passe ne change pas
    assert "chmod 640" in block and "unset NUT_MDP" in block


def test_the_installer_passes_shellcheck():
    result = subprocess.run(
        ["shellcheck", "-s", "bash", os.path.join(ROOT, "installer.sh")], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout


def test_mirror_offered_for_two_identical_disks_and_never_erased_by_surprise():
    """Disque de données : deux disques identiques → le miroir est proposé ; un miroir déjà là est réassemblé et
    gardé ; un disque déjà dans un miroir n'est jamais proposé seul ; rien n'est effacé sans « EFFACER »."""
    section = SCRIPT.split("6. disque de données")[1].split("mkdir -p /srv/data/media")[0]
    assert "mdadm --assemble --scan" in section.split("MIROIR=")[0]  # avant de regarder les disques
    assert "grep -q linux_raid_member" in section  # les disques d'un miroir ne sont pas proposés seuls
    assert "--level=1 --raid-devices=2" in section and "--bitmap=internal" in section
    assert "lazy_itable_init=0,lazy_journal_init=0" in section  # pas d'initialisation en fond pendant des heures
    assert "mkpart miroir 1MiB -1GiB" in section  # de la marge pour un disque de remplacement un peu plus petit
    assert "update-initramfs -u" in section and "mdadm --detail --scan" in section
    for erase in ('creer_miroir "$D1"', 'lancer parted "$D"'):
        before = section.split(erase)[0].rsplit("read -rp", 1)[1]
        assert "EFFACER" in before
    assert "mdadm" in SCRIPT.split("apt-get install -y curl", 1)[1].split("\n")[0]


def _function(name):
    return re.search(r"^" + name + r"\(\) \{.*?^\}", SCRIPT, re.S | re.M).group(0)


def _find_encrypted(tmp_path, disks):
    """trouver_chiffre face à de faux disques : {nom: (type, fstype, parent, transport)}."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    listing = "\n".join(f"{name} {kind} {fstype}" for name, (kind, fstype, _, _) in disks.items())
    parents = "\n".join(f'  "-no PKNAME {name}") echo {parent} ;;' for name, (_, _, parent, _) in disks.items())
    links = "\n".join(f'  "-dno TRAN {name}") echo {tran} ;;' for name, (_, _, _, tran) in disks.items())
    (bin_dir / "lsblk").write_text(
        f'#!/bin/bash\ncase "$*" in\n  "-lnpo NAME,TYPE,FSTYPE") echo "{listing}" ;;\n{parents}\n{links}\nesac\n'
    )
    os.chmod(bin_dir / "lsblk", 0o755)
    script = "SYSTEME=sda\n" + _function("trouver_chiffre") + "\ntrouver_chiffre\n"
    found = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, env={"PATH": f"{bin_dir}:/usr/bin:/bin"}
    )
    return found.stdout.strip()


def test_encrypted_data_disk_found_on_reinstall(tmp_path):
    """Réinstallation : le miroir chiffré (ou une partition chiffrée d'un disque interne) est retrouvé ; jamais
    le système chiffré par l'installeur de Debian, ni un disque USB."""
    system = {"/dev/sda3": ("part", "crypto_LUKS", "sda", "")}
    usb = {"/dev/sdd1": ("part", "crypto_LUKS", "sdd", ""), "/dev/sdd": ("disk", "", "", "usb")}
    mirror = {"/dev/md0": ("raid1", "crypto_LUKS", "", ""), "/dev/sdb1": ("part", "linux_raid_member", "sdb", "")}
    alone = {"/dev/sdc1": ("part", "crypto_LUKS", "sdc", ""), "/dev/sdc": ("disk", "", "", "sata")}
    assert _find_encrypted(tmp_path, system | usb | mirror) == "/dev/md0"
    assert _find_encrypted(tmp_path, system | usb | alone) == "/dev/sdc1"
    assert _find_encrypted(tmp_path, system | usb) == ""


def test_encrypted_data_disk_kept_locked_and_never_offered_for_erasing():
    """Gardé tel quel, déclaré comme Jabba le fait en le chiffrant (même ligne de crypttab, lue par le
    déverrouillage), fermé par défaut ; la phrase va au clavier de cryptsetup, jamais au journal."""
    keep = _function("garder_chiffre")
    encrypt = open(os.path.join(ROOT, "app/host/scripts/data_encrypt.sh")).read()
    assert 'echo "jabba-data UUID=$UUID none luks,noauto"' in keep
    assert 'echo "jabba-data UUID=$uuid none luks,noauto"' in encrypt
    assert "/dev/mapper/jabba-data /srv/data ext4 defaults,nofail,noauto 0 2" in keep
    assert "/dev/mapper/jabba-data /srv/data ext4 defaults,nofail,noauto 0 2" in encrypt
    assert keep.index("chattr +i /srv/data") < keep.index("cryptsetup open")
    assert "lancer cryptsetup" not in keep and "</dev/tty" in keep.split("cryptsetup open")[1].split("\n")[0]
    section = SCRIPT.split("6. disque de données")[1].split("mkdir -p /srv/data/media")[0]
    assert section.index("CHIFFRE=$(trouver_chiffre)") > section.index("mdadm --assemble --scan")
    kept = section.split('garder_chiffre "$CHIFFRE"')[1].split("fi\n")[0]
    assert "DISQUES=()" in kept  # ses disques ne sont plus proposés, donc jamais à effacer
    folders = SCRIPT.split("mkdir -p /srv/data/media")[0].rsplit("\nif ", 1)[1]
    assert "jabba-data" in folders and "findmnt -n /srv/data" in folders  # fermé : rien n'est écrit dessous
