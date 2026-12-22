#!/bin/bash
# Installation automatique d'un serveur Jabba.
#
# À lancer sur un Debian 13 tout juste installé, depuis le compte créé à
# l'installation (celui qui deviendra le compte du serveur) :
#
#   curl -fsSL https://github.com/Macr0b/Jabba/raw/main/installer.sh -o installer.sh && sudo bash installer.sh
#
# Il fait tout le socle de la méthode Jabba, puis installe l'appli :
#   boîte noire, mises à jour automatiques, réseau qui se rétablit tout seul,
#   capot et écran (portable), batterie ou onduleur, disque de données, Tailscale, Docker,
#   SSH par clé seulement, appli Jabba.
# On peut le relancer sans risque : ce qui est déjà fait est laissé tel quel.
# Tout ce qu'il fait est noté dans /var/log/jabba-installation.log.

set -uo pipefail

DEPOT="Macr0b/Jabba"
JOURNAL=/var/log/jabba-installation.log
ETAPES=12
n=0

# ------------------------------------------------------------ affichage
gras=$'\e[1m'; vert=$'\e[32m'; jaune=$'\e[33m'; rouge=$'\e[31m'; gris=$'\e[90m'; fin=$'\e[0m'
etape() { n=$((n + 1)); echo; echo "${gras}[$n/$ETAPES] $*${fin}"; echo "== [$n/$ETAPES] $*" >> "$JOURNAL"; }
ok()    { echo "  ${vert}✓${fin} $*"; echo "   ok : $*" >> "$JOURNAL"; }
info()  { echo "  ${gris}$*${fin}"; }
note()  { echo "  ${jaune}!${fin} $*"; echo "   note : $*" >> "$JOURNAL"; A_FAIRE+=("$*"); }
echec() { echo; echo "  ${rouge}✗ $*${fin}"; echo "   ÉCHEC : $*" >> "$JOURNAL";
          echo "  Le détail est dans $JOURNAL. Corrige, puis relance : sudo bash installer.sh"; exit 1; }
lancer() { "$@" >> "$JOURNAL" 2>&1; }   # une commande, sa sortie va au journal
A_FAIRE=()

# ------------------------------------------------------------ vérifications
[ "$(id -u)" = 0 ] || { echo "Lance-le avec sudo : sudo bash installer.sh"; exit 1; }
MOI="${SUDO_USER:-}"
if [ -z "$MOI" ] || [ "$MOI" = root ]; then
  echo "Lance-le depuis ton compte (pas depuis root) : sudo bash installer.sh"; exit 1
fi
MAISON=$(getent passwd "$MOI" | cut -d: -f6)
# shellcheck source=/dev/null
. /etc/os-release
[ "${ID:-}" = debian ] || { echo "Ce script est prévu pour Debian."; exit 1; }
[ "${VERSION_ID:-}" = 13 ] || echo "${jaune}Attention : prévu pour Debian 13, tu as Debian ${VERSION_ID:-?}.${fin}"
SERVEUR=$(hostname)
: > "$JOURNAL"; chmod 600 "$JOURNAL"
echo "Installation Jabba du $(date '+%F %T'), serveur $SERVEUR, compte $MOI" >> "$JOURNAL"

echo "${gras}Installation de Jabba sur « $SERVEUR »${fin}"
echo "Compte du serveur : ${gras}$MOI${fin} (c'est aussi le super admin de l'appli)."
echo "Compte 15 à 30 minutes. Trois moments te demanderont quelque chose : le disque de données, la connexion à Tailscale, puis une clé Tailscale."

ping -c 1 -W 3 deb.debian.org >/dev/null 2>&1 || echec "Pas d'accès à Internet. Vérifie le câble réseau, puis relance."

# ------------------------------------------------------------ 1. outils de base
etape "Outils de base et mises à jour"
export DEBIAN_FRONTEND=noninteractive
lancer apt-get update || echec "apt-get update a échoué."
lancer apt-get full-upgrade -y || echec "La mise à jour du système a échoué."
lancer apt-get install -y curl git htop nano jq unattended-upgrades apt-listchanges avahi-daemon ca-certificates parted gdisk mdadm restic \
  || echec "Installation des outils de base impossible."
ok "Système à jour, outils installés"

# ------------------------------------------------------------ 2. boîte noire
etape "Boîte noire (tout ce qui arrive au serveur est noté)"
mkdir -p /etc/systemd/journald.conf.d /var/log/journal /var/log/boite-noire
printf '[Journal]\nStorage=persistent\nSystemMaxUse=500M\n' > /etc/systemd/journald.conf.d/boite-noire.conf
lancer systemctl restart systemd-journald
lancer apt-get install -y etckeeper || echec "Installation d'etckeeper impossible."
cat > /usr/local/sbin/sonde-reseau <<'EOF'
#!/bin/sh
# Une ligne par minute : carte, liaison, adresse, box, Internet, noms.
mesure() {
  r=$(ping -n -q -c 5 -i 0.2 -W 1 "$1" 2>/dev/null)
  perte=$(echo "$r" | grep -o '[0-9.]*% packet loss' | cut -d% -f1)
  moy=$(echo "$r" | awk -F/ '/^rtt/{print $5}')
  echo "${perte:-100}% perdus ${moy:--} ms"
}
box=$(ip -4 route show default | awk '{print $3; exit}')
for carte in $(ls /sys/class/net | grep -E '^(en|wl|eth)'); do
  etat=$(cat /sys/class/net/$carte/operstate 2>/dev/null)
  vitesse=$(cat /sys/class/net/$carte/speed 2>/dev/null)
  adresse=$(ip -4 -br addr show dev "$carte" 2>/dev/null | awk '{print $3}')
  echo "$(date '+%F %T') | $carte | $etat ${vitesse:-?} | ${adresse:-sans adresse}"
done
if [ -n "$box" ]; then
  echo "$(date '+%F %T') | box $box : $(mesure "$box") | Internet : $(mesure 1.1.1.1) | noms : $(getent hosts deb.debian.org >/dev/null && echo ok || echo KO)"
else
  echo "$(date '+%F %T') | aucune route vers la box"
fi
EOF
chmod 755 /usr/local/sbin/sonde-reseau
cat > /etc/systemd/system/sonde-reseau.service <<'EOF'
[Unit]
Description=Boîte noire : sonde réseau

[Service]
Type=oneshot
ExecStart=/bin/sh -c '/usr/local/sbin/sonde-reseau >> /var/log/boite-noire/reseau.log'
EOF
cat > /etc/systemd/system/sonde-reseau.timer <<'EOF'
[Unit]
Description=Boîte noire : sonde réseau chaque minute

[Timer]
OnBootSec=20s
OnUnitActiveSec=1min
AccuracySec=5s

[Install]
WantedBy=timers.target
EOF
cat > /etc/logrotate.d/boite-noire <<'EOF'
/var/log/boite-noire/*.log {
  weekly
  rotate 8
  compress
  missingok
  notifempty
}
EOF
cat > /usr/local/sbin/boite-noire <<'EOF'
#!/bin/sh
echo "== Démarrages (le dernier en bas)"
journalctl --list-boots --no-pager | tail -5
echo; echo "== Arrêts et redémarrages demandés"
journalctl -q --no-pager -n 5 -g 'reboot|poweroff|shutdown|System is (rebooting|powering)' -u systemd-logind 2>/dev/null | tail -5
echo; echo "== Réseau (dernières mesures)"
tail -n 12 /var/log/boite-noire/reseau.log 2>/dev/null
echo; echo "== Connexions"
journalctl -q --no-pager -n 200 -u ssh -u systemd-logind | grep -E 'Accepted|New session' | tail -5
echo; echo "== Commandes sudo"
journalctl -q --no-pager -n 500 _COMM=sudo | grep COMMAND | tail -8 | sed 's/.*sudo\[[0-9]*\]: *//'
echo; echo "== Réglages modifiés (/etc)"
git -C /etc log --date=format:'%F %R' --pretty='%ad  %s' -8 2>/dev/null
echo; echo "== Logiciels installés ou mis à jour"
grep -hE ' (install|upgrade) ' /var/log/dpkg.log 2>/dev/null | tail -8 | awk '{print $1, $2, $3, $4}'
EOF
chmod 755 /usr/local/sbin/boite-noire
lancer systemctl daemon-reload
lancer systemctl enable --now sonde-reseau.timer
usermod -aG adm,systemd-journal "$MOI"
ok "Journal conservé, réglages historisés, sonde réseau chaque minute (commande : sudo boite-noire)"

# ------------------------------------------------------------ 3. réseau
etape "Réseau qui se rétablit tout seul"
printf '[Match]\nName=en*\n\n[Network]\nDHCP=yes\n' > /etc/systemd/network/lan.network
sed -i -E 's/^(allow-hotplug|auto|iface) (en|eth)/#&/' /etc/network/interfaces 2>/dev/null || true
lancer systemctl enable systemd-networkd
lancer apt-get install -y systemd-resolved || echec "Installation de systemd-resolved impossible."
ok "Toute carte réseau filaire est prise en charge, et l'adresse est redemandée au retour du câble (actif au redémarrage)"

# ------------------------------------------------------------ 4. mises à jour automatiques
etape "Mises à jour automatiques"
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
cat > /etc/apt/apt.conf.d/52auto-serveur <<'EOF'
Unattended-Upgrade::Origins-Pattern {
  "origin=Debian,codename=${distro_codename}-updates";
  "origin=Tailscale";
  "origin=Docker";
};
// Le redémarrage après une mise à jour : jabba-redemarrage-auto.timer, seulement si on l'a choisi.
Unattended-Upgrade::Automatic-Reboot "false";
Unattended-Upgrade::Remove-Unused-Dependencies "true";
EOF
ok "Correctifs de sécurité installés chaque nuit"
# Certaines mises à jour demandent un redémarrage. Deux façons de faire, au choix :
#  - automatique, à 4 h : pratique, si la machine redémarre toujours sans souci ;
#  - à la main : Jabba prévient, et on redémarre quand on est devant (machine capricieuse au démarrage).
# La réponse est gardée (/etc/jabba/redemarrage) ; elle se change ensuite dans Jabba (Système).
mkdir -p /etc/jabba
if [ ! -f /etc/jabba/redemarrage ]; then
  echo "  Quand une mise à jour demande un redémarrage :"
  echo "   1) le serveur redémarre seul, à 4 h du matin"
  echo "   2) Jabba te prévient, et tu redémarres toi-même quand tu es devant (conseillé si la machine a déjà bloqué au démarrage)"
  read -rp "  Ton choix (1 ou 2) : " choix_redem </dev/tty
  case "$choix_redem" in 1) echo auto > /etc/jabba/redemarrage ;; *) echo manuel > /etc/jabba/redemarrage ;; esac
fi
if [ "$(cat /etc/jabba/redemarrage)" = auto ]; then
  ok "Redémarrage automatique à 4 h quand une mise à jour le demande"
else
  ok "Redémarrage à la main : Jabba te prévient quand une mise à jour le demande"
fi

# ------------------------------------------------------------ 5. portable : capot, écran, batterie ; onduleur
etape "Réglages de la machine"
if ls /proc/acpi/button/lid/* >/dev/null 2>&1 || [ -d /sys/class/power_supply/BAT0 ] || [ -d /sys/class/power_supply/BAT1 ]; then
  mkdir -p /etc/systemd/logind.conf.d
  printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nHandleLidSwitchDocked=ignore\n' > /etc/systemd/logind.conf.d/capot.conf
  ok "Portable : le serveur continue de tourner capot fermé"
fi
if ! grep -q consoleblank /etc/default/grub; then
  sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT="\(.*\)"/GRUB_CMDLINE_LINUX_DEFAULT="\1 consoleblank=60"/' /etc/default/grub
  lancer update-grub
fi
ok "L'écran s'éteint seul après 1 minute"
# Disques à plateaux : ils s'arrêtent après 20 minutes sans servir (moins de courant, moins d'usure).
# Le premier accès suivant prend 3 à 5 secondes, le temps qu'ils redémarrent.
lancer apt-get install -y hdparm sdparm
printf '%s\n' '# Jabba : un disque à plateaux s'"'"'arrête après 20 minutes sans servir.' \
  '# Disques internes seulement : certains boîtiers USB se figent en recevant ces commandes.' \
  'ACTION=="add|change", SUBSYSTEM=="block", KERNEL=="sd[a-z]", ENV{ID_BUS}=="ata", ATTR{queue/rotational}=="1", RUN+="/usr/bin/timeout 5 /usr/sbin/hdparm -B 127 -S 240 /dev/%k"' \
  > /etc/udev/rules.d/69-jabba-disques.rules
lancer udevadm control --reload
lancer udevadm trigger --subsystem-match=block --action=change
ok "Disque interne à plateaux : arrêt après 20 minutes sans servir (jamais les disques USB)"
# « sudo redemarrer » : redémarrage noté au journal (le bouton de Jabba et le redémarrage de 4 h passent par lui).
cat > /usr/local/sbin/redemarrer <<'FIN'
#!/bin/sh
logger -t redemarrer "Redémarrage du serveur"
exec systemctl reboot
FIN
chmod 755 /usr/local/sbin/redemarrer
# Redémarrage de 4 h : seulement si une mise à jour l'attend ET si on l'a choisi (/etc/jabba/redemarrage = auto).
cat > /etc/systemd/system/jabba-redemarrage-auto.service <<'FIN'
[Unit]
Description=Jabba : redémarrage après une mise à jour qui l'exige (si choisi)
ConditionPathExists=/run/reboot-required

[Service]
Type=oneshot
ExecCondition=/bin/sh -c 'grep -qx auto /etc/jabba/redemarrage'
ExecStart=/usr/local/sbin/redemarrer
FIN
cat > /etc/systemd/system/jabba-redemarrage-auto.timer <<'FIN'
[Unit]
Description=Jabba : redémarrage de 4 h si une mise à jour l'exige (si choisi)

[Timer]
OnCalendar=*-*-* 04:00
RandomizedDelaySec=5min

[Install]
WantedBy=timers.target
FIN
lancer systemctl daemon-reload
lancer systemctl enable --now jabba-redemarrage-auto.timer

# Chien de garde : la puce de surveillance redémarre la machine si le système se fige.
mkdir -p /etc/systemd/system.conf.d
printf '[Manager]\nRuntimeWatchdogSec=2min\nRebootWatchdogSec=10min\n' > /etc/systemd/system.conf.d/chien-de-garde.conf
lancer systemctl daemon-reexec
if ls /dev/watchdog0 >/dev/null 2>&1; then
  ok "Chien de garde : si le système se fige, la machine redémarre seule (2 minutes)"
else
  note "Pas de puce de surveillance (watchdog) détectée : le chien de garde est réglé mais ne fera rien ici."
fi
# Erreur grave du noyau : redémarrage au bout de 10 s, au lieu de rester figé sur l'écran d'erreur.
printf 'kernel.panic = 10\nkernel.panic_on_oops = 1\n' > /etc/sysctl.d/90-jabba-redemarrage.conf
lancer sysctl --system
ok "Erreur grave du système : redémarrage automatique après 10 secondes"
# Un disque de données absent ou lent ne bloque jamais le démarrage (Tailscale et SSH restent joignables).
awk '$2 == "/srv/data" && $1 !~ /^#/ {
  if ($4 !~ /(^|,)nofail(,|$)/) $4 = $4 ",nofail"
  if ($4 !~ /x-systemd\.device-timeout/) $4 = $4 ",x-systemd.device-timeout=30s"
} { print }' /etc/fstab > /etc/fstab.jabba-nouveau
if ! cmp -s /etc/fstab /etc/fstab.jabba-nouveau; then
  cp /etc/fstab /etc/fstab.jabba-bak && mv /etc/fstab.jabba-nouveau /etc/fstab && lancer systemctl daemon-reload
else
  rm -f /etc/fstab.jabba-nouveau
fi
ok "Un disque absent ne bloque jamais le démarrage"

CONSERVATION=""
for f in /sys/bus/platform/drivers/ideapad_acpi/*/conservation_mode; do [ -e "$f" ] && CONSERVATION="$f" && break; done
if [ -n "$CONSERVATION" ]; then
  echo 1 > "$CONSERVATION" 2>/dev/null || true
  echo "w $CONSERVATION - - - - 1" > /etc/tmpfiles.d/batterie.conf
  ok "Batterie protégée (charge limitée pour durer)"
fi

# Onduleur branché en USB (APC, Eaton, CyberPower…) : NUT le lit, Jabba prévient d'une coupure et éteint
# proprement ; l'onduleur coupe ensuite sa prise et la rallume au retour du courant (le serveur se rallume
# avec « After Power Loss → Power On » dans le BIOS). Sans onduleur, NUT attend sans rien faire.
lancer apt-get install -y nut-server nut-client || note "NUT (onduleur) non installé : relance le script plus tard."
if [ -d /etc/nut ]; then
  echo "MODE=standalone" > /etc/nut/nut.conf
  printf '%s\n' '# Jabba : l'"'"'onduleur branché en USB, quel qu'"'"'il soit.' 'maxretry = 3' '' '[onduleur]' \
    '  driver = usbhid-ups' '  port = auto' '  desc = "Onduleur du serveur"' > /etc/nut/ups.conf
  printf 'LISTEN 127.0.0.1 3493\n' > /etc/nut/upsd.conf
  if ! grep -q '^\[jabba\]' /etc/nut/upsd.users 2>/dev/null; then
    NUT_MDP=$(tr -dc 'a-zA-Z0-9' < /dev/urandom | head -c 24)
    printf '[jabba]\n  password = %s\n  upsmon primary\n' "$NUT_MDP" > /etc/nut/upsd.users
    printf '%s\n' "MONITOR onduleur@localhost 1 jabba $NUT_MDP primary" 'MINSUPPLIES 1' \
      'SHUTDOWNCMD "/sbin/shutdown -h +0"' 'POWERDOWNFLAG /etc/killpower' 'FINALDELAY 5' > /etc/nut/upsmon.conf
    unset NUT_MDP
  fi
  chown root:nut /etc/nut/*.conf /etc/nut/upsd.users && chmod 640 /etc/nut/*.conf /etc/nut/upsd.users
  # Un onduleur branché plus tard est pris en compte sans rien faire : le pilote réessaie chaque minute.
  mkdir -p /etc/systemd/system/nut-driver@.service.d
  printf '[Unit]\nStartLimitIntervalSec=0\n\n[Service]\nRestart=always\nRestartSec=60\n' \
    > /etc/systemd/system/nut-driver@.service.d/jabba.conf
  lancer systemctl daemon-reload
  lancer systemctl enable nut.target nut-driver.target nut-server nut-monitor
  lancer systemctl restart nut-driver-enumerator nut-server nut-monitor
  if upsc onduleur@localhost ups.status >/dev/null 2>&1; then
    ok "Onduleur reconnu : Jabba préviendra d'une coupure et éteindra proprement le serveur"
  else
    ok "Onduleur : pas encore branché ; branché en USB, il sera reconnu tout seul"
  fi
fi

# ------------------------------------------------------------ 6. disque de données
# Les données vont sur un disque à part (ou, avec deux disques identiques, sur un miroir : chaque fichier est
# écrit sur les deux, le serveur continue si l'un lâche). Un miroir déjà là (réinstallation, déménagement) est
# réassemblé et gardé tel quel. Rien n'est jamais effacé sans « EFFACER » tapé en toutes lettres.
etape "Disque de données"
mkdir -p /srv/data /srv/disques

monter_donnees() {   # $1 : la partition (ou le miroir) en ext4 à monter sur /srv/data à chaque démarrage
  UUID=$(blkid -s UUID -o value "$1")
  grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /srv/data ext4 defaults,nofail,x-systemd.device-timeout=30s 0 2" >> /etc/fstab
  lancer systemctl daemon-reload
  mount /srv/data || echec "Montage de /srv/data impossible."
  ok "$1 monté sur /srv/data, à chaque démarrage"
}

garder_miroir_config() {   # le miroir se réassemble seul au démarrage, sous le même nom
  mdadm --detail --scan > /etc/mdadm/mdadm.conf.jabba && mv /etc/mdadm/mdadm.conf.jabba /etc/mdadm/mdadm.conf
  lancer update-initramfs -u
}

creer_miroir() {   # $1 $2 : deux disques identiques ; tout leur contenu est effacé
  for d in "$1" "$2"; do
    lancer wipefs -a "$d"
    # 1 Go laissé libre au bout : un disque de remplacement « de même taille » est parfois un peu plus petit
    lancer parted "$d" --script mklabel gpt mkpart miroir 1MiB -1GiB set 1 raid on || echec "Partitionnement de $d impossible."
  done
  sleep 2
  P1=$(lsblk -lnpo NAME,TYPE "$1" | awk '$2=="part"{print $1; exit}')
  P2=$(lsblk -lnpo NAME,TYPE "$2" | awk '$2=="part"{print $1; exit}')
  lancer mdadm --create /dev/md0 --level=1 --raid-devices=2 --metadata=1.2 --bitmap=internal --run "$P1" "$P2" \
    || echec "Création du miroir impossible."
  # Tout initialisé tout de suite : sinon le système finirait de préparer le disque pendant des heures, en fond,
  # et les disques ne pourraient pas s'endormir.
  lancer mkfs.ext4 -F -L data -E lazy_itable_init=0,lazy_journal_init=0 /dev/md0 || echec "Formatage impossible."
  garder_miroir_config
  ok "Miroir créé ($1 + $2). Il se recopie une première fois en fond (quelques heures) : rien à faire."
}

trouver_chiffre() {   # le disque de données chiffré par Jabba : un miroir, ou une partition d'un disque interne
  lsblk -lnpo NAME,TYPE,FSTYPE | awk '$3=="crypto_LUKS" && ($2=="part" || $2 ~ /^raid/) {print $1, $2}' \
    | while read -r dev type; do
      if [ "$type" = part ]; then
        parent=$(lsblk -no PKNAME "$dev" | head -1)
        [ "$parent" = "$SYSTEME" ] && continue   # le système chiffré par l'installeur de Debian : pas à nous
        [ "$(lsblk -dno TRAN "/dev/$parent" | xargs)" = usb ] && continue   # un disque branché : pas les données
      fi
      echo "$dev"
      break
    done
}

garder_chiffre() {   # $1 : le disque chiffré gardé ; il s'ouvre avec la phrase, depuis Jabba, après chaque démarrage
  UUID=$(blkid -s UUID -o value "$1")
  grep -q '^jabba-data ' /etc/crypttab 2>/dev/null || echo "jabba-data UUID=$UUID none luks,noauto" >> /etc/crypttab
  grep -q '^/dev/mapper/jabba-data ' /etc/fstab || echo "/dev/mapper/jabba-data /srv/data ext4 defaults,nofail,noauto 0 2" >> /etc/fstab
  lancer systemctl daemon-reload
  chattr +i /srv/data   # le dossier vide sous le montage : rien ne s'y écrit tant que le disque est fermé
  ok "Disque chiffré gardé ($1) : il s'ouvre avec ta phrase, depuis l'Accueil de Jabba, après chaque démarrage"
  read -rp "  Le déverrouiller maintenant (conseillé si tu reprends un déménagement rangé dessus) ? (o/n) " ouvrir </dev/tty
  [ "${ouvrir:-o}" = o ] || return 0
  # La phrase va de ton clavier à cryptsetup, sans être écrite nulle part ; trois essais.
  if [ -e /dev/mapper/jabba-data ] || cryptsetup open --type luks2 --tries 3 "/dev/disk/by-uuid/$UUID" jabba-data </dev/tty; then
    mount /srv/data && ok "Disque chiffré ouvert sur /srv/data" && return 0
  fi
  note "Disque resté fermé : tu le déverrouilleras depuis l'Accueil de Jabba, avec ta phrase."
}

if findmnt -n /srv/data >/dev/null; then
  ok "Déjà monté : $(findmnt -n -o SOURCE /srv/data) sur /srv/data"
else
  lancer mdadm --assemble --scan   # un miroir déjà là (réinstallation, déménagement) : réassemblé, jamais effacé
  MIROIR=$(lsblk -lnpo NAME,TYPE,FSTYPE | awk '$2 ~ /^raid/ && $3=="ext4" {print $1; exit}')
  SYSTEME=$(lsblk -no PKNAME "$(findmnt -n -o SOURCE /)" | head -1)
  # Les disques internes libres : ni le système, ni l'USB, ni un disque déjà dans un miroir.
  mapfile -t DISQUES < <(lsblk -dnpo NAME,TYPE,TRAN | awk '$2=="disk" && $3!="usb"{print $1}' | grep -v "/dev/$SYSTEME$" \
    | while read -r d; do lsblk -no FSTYPE "$d" | grep -q linux_raid_member || echo "$d"; done)
  CHIFFRE=""
  [ -z "$MIROIR" ] && CHIFFRE=$(trouver_chiffre)
  if [ -n "$CHIFFRE" ]; then
    read -rp "  Un disque de données chiffré est déjà là ($CHIFFRE, $(lsblk -dno SIZE "$CHIFFRE" | xargs)). Le garder tel quel, sans rien effacer ? (o/n) " garder </dev/tty
    if [ "${garder:-o}" = o ]; then
      case "$CHIFFRE" in /dev/md*) garder_miroir_config ;; esac
      garder_chiffre "$CHIFFRE"
      MIROIR=$CHIFFRE   # rien d'autre à proposer : ses disques ne sont jamais proposés seuls
      DISQUES=()
    else
      CHIFFRE=""
    fi
  fi
  if [ -n "$MIROIR" ] && [ -z "$CHIFFRE" ]; then
    read -rp "  Un miroir de disques est déjà là ($MIROIR, $(lsblk -dno SIZE "$MIROIR" | xargs)). Le garder tel quel, sans rien effacer ? (o/n) " garder </dev/tty
    if [ "${garder:-o}" = o ]; then
      garder_miroir_config
      monter_donnees "$MIROIR"
      DISQUES=()
    fi
  fi
  if [ -z "$MIROIR" ] && [ ${#DISQUES[@]} -eq 0 ]; then
    note "Pas de deuxième disque interne : les données iront sur le disque système (/srv/data)."
  elif [ ${#DISQUES[@]} -gt 0 ]; then
    echo "  Disques disponibles (le disque du système, $SYSTEME, n'est pas proposé) :"
    i=1
    for d in "${DISQUES[@]}"; do
      echo "    $i) $d — $(lsblk -dno SIZE,MODEL "$d" | xargs) — contient : $(lsblk -no FSTYPE,LABEL "$d" | xargs | sed 's/^$/rien/')"
      i=$((i + 1))
    done
    PAIRE=$(for d in "${DISQUES[@]}"; do echo "$(lsblk -bdno SIZE "$d") $d"; done | sort -n | awk 'prev && $1==prev {print p, $2; exit} {prev=$1; p=$2}')
    [ -n "$PAIRE" ] && echo "    m) ${gras}les deux disques identiques en miroir${fin} ($PAIRE) — conseillé : si l'un lâche, rien n'est perdu"
    echo "    0) aucun (les données restent sur le disque système)"
    read -rp "  Ton choix : " choix </dev/tty
    if [ "$choix" = m ] && [ -n "$PAIRE" ]; then
      read -r D1 D2 <<< "$PAIRE"
      echo "  ${rouge}Tout le contenu de $D1 et de $D2 va être effacé.${fin}"
      read -rp "  Pour confirmer, tape EFFACER : " conf </dev/tty
      [ "$conf" = EFFACER ] || echec "Disques non confirmés. Rien n'a été effacé."
      creer_miroir "$D1" "$D2"
      monter_donnees /dev/md0
    elif [[ "$choix" =~ ^[1-9][0-9]*$ ]] && [ "$choix" -le ${#DISQUES[@]} ]; then
      D=${DISQUES[$((choix - 1))]}
      PART=$(lsblk -lnpo NAME,FSTYPE "$D" | awk '$2=="ext4"{print $1; exit}')
      if [ -n "$PART" ]; then
        read -rp "  $PART contient déjà des données (ext4). Le garder tel quel, sans rien effacer ? (o/n) " garder </dev/tty
      fi
      if [ -z "$PART" ] || [ "${garder:-n}" != o ]; then
        echo "  ${rouge}Tout le contenu de $D ($(lsblk -dno SIZE,MODEL "$D" | xargs)) va être effacé.${fin}"
        read -rp "  Pour confirmer, tape EFFACER : " conf </dev/tty
        [ "$conf" = EFFACER ] || echec "Disque non confirmé. Rien n'a été effacé."
        lancer parted "$D" --script mklabel gpt mkpart data ext4 0% 100% || echec "Partitionnement impossible."
        sleep 2
        PART=$(lsblk -lnpo NAME,TYPE "$D" | awk '$2=="part"{print $1; exit}')
        lancer mkfs.ext4 -F -L data "$PART" || echec "Formatage impossible."
        ok "$D préparé"
      fi
      monter_donnees "$PART"
    else
      note "Aucun disque choisi : les données restent sur le disque système."
    fi
  fi
fi
if grep -q '^jabba-data ' /etc/crypttab 2>/dev/null && ! findmnt -n /srv/data >/dev/null; then
  note "Disque de données fermé : ses dossiers sont déjà dessus, il suffira de le déverrouiller."
else
  mkdir -p /srv/data/media /srv/data/downloads /srv/data/dossiers
  chown "$MOI:$MOI" /srv/data /srv/data/media /srv/data/downloads /srv/data/dossiers
  ok "Dossiers de données prêts (/srv/data), disques externes dans /srv/disques"
fi

# Déménagement d'un ancien serveur Jabba (Système → Déménager, sur l'ancien) : sur le disque de données
# mis dans ce nouvel ordinateur, ou sur un disque USB branché. Comptes, outils, réglages et fichiers
# reviennent tels quels ; Jabba refait ensuite les adresses à part des outils (services/server_move.py).
REPRISE=""
if [ ! -f /var/lib/jabba/reprise-faite ]; then
  if [ -f /srv/data/.demenagement-jabba/manifeste.json ]; then
    REPRISE=/srv/data/.demenagement-jabba
  else
    mkdir -p /mnt/jabba-reprise
    while read -r PART_R FS_R MP_R; do
      if [ -n "${MP_R:-}" ]; then
        [ -f "$MP_R/.demenagement-jabba/manifeste.json" ] && { REPRISE="$MP_R/.demenagement-jabba"; break; }
        continue
      fi
      case "$FS_R" in ext4|exfat|ntfs|ntfs3|xfs|btrfs) ;; *) continue ;; esac
      mount -o ro "$PART_R" /mnt/jabba-reprise 2>/dev/null || continue
      [ -f /mnt/jabba-reprise/.demenagement-jabba/manifeste.json ] && { REPRISE=/mnt/jabba-reprise/.demenagement-jabba; break; }
      umount /mnt/jabba-reprise
    done < <(lsblk -lnpo NAME,FSTYPE,MOUNTPOINT | awk 'NF >= 2')
  fi
fi
if [ -n "$REPRISE" ]; then
  ANCIEN=$(jq -r '.server // .serveur' "$REPRISE/manifeste.json")
  ANCIEN_COMPTE=$(jq -r '.account // .compte' "$REPRISE/manifeste.json")
  QUAND=$(date -d "@$(jq -r '.date' "$REPRISE/manifeste.json")" '+%d/%m/%Y à %H:%M')
  echo "  Déménagement trouvé : le serveur « $ANCIEN », copié le $QUAND."
  read -rp "  Reprendre ses comptes, ses outils et ses fichiers ici ? (o/n) " reprendre </dev/tty
  if [ "${reprendre:-n}" = o ]; then
    [ "$ANCIEN" = "$SERVEUR" ] || note "L'ancien serveur s'appelait $ANCIEN, celui-ci $SERVEUR : l'adresse de Jabba change."
    [ "$ANCIEN_COMPTE" = "$MOI" ] || note "Le compte de l'ancien serveur était $ANCIEN_COMPTE, celui-ci est $MOI : refais l'installation de Debian avec le même compte."
    info "Remise en place des outils et de leurs données : quelques minutes."
    tar -C /opt --numeric-owner --xattrs --acls -xpf "$REPRISE/outils.tar" 2>>"$JOURNAL" || echec "Les outils de l'ancien serveur n'ont pas pu être remis en place."
    if [ "$(jq -r 'if has("files") then .files else .fichiers end' "$REPRISE/manifeste.json")" = true ]; then
      info "Remise en place des fichiers : selon leur taille, de quelques minutes à quelques heures."
      tar -C /srv --numeric-owner --xattrs --acls -xpf "$REPRISE/fichiers.tar" 2>>"$JOURNAL" || echec "Les fichiers de l'ancien serveur n'ont pas pu être remis en place."
    fi
    # Les adresses à part des outils sont refaites par Jabba sur ce serveur (même noms dans Tailscale).
    rm -f /opt/stacks/jabba-app/donnees/adresses-outils.json
    [ -s "$REPRISE/crontab" ] && crontab "$REPRISE/crontab"
    mkdir -p /var/lib/jabba
    cp "$REPRISE/outils-arretes" /var/lib/jabba/reprise-outils 2>/dev/null || : > /var/lib/jabba/reprise-outils
    cp "$REPRISE/tailscale-serve.json" /var/lib/jabba/reprise-serve.json 2>/dev/null || true
    date +%s > /var/lib/jabba/reprise-faite
    ok "Ancien serveur « $ANCIEN » repris : comptes, outils, réglages et fichiers"
  fi
  mountpoint -q /mnt/jabba-reprise && umount /mnt/jabba-reprise
fi

# ------------------------------------------------------------ 7. Tailscale
etape "Tailscale (l'accès au serveur de partout)"
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | lancer sh || echec "Installation de Tailscale impossible."
fi
if ! tailscale status >/dev/null 2>&1; then
  echo "  Un lien va s'afficher : ouvre-le sur ton ordinateur ou ton téléphone et connecte-toi à ton compte Tailscale."
  tailscale up </dev/tty || echec "Connexion à Tailscale non faite."
fi
TS_LOGIN=$(tailscale status --json | jq -r '.User[(.Self.UserID|tostring)].LoginName // empty')
TS_NOM=$(tailscale status --json | jq -r '.Self.DNSName' | sed 's/\.$//')
[ -n "$TS_LOGIN" ] || echec "Compte Tailscale introuvable."
ok "Connecté : $TS_NOM (compte $TS_LOGIN)"
# Clé d'accès à l'API Tailscale, donnée une fois : le serveur n'expire plus, et Jabba donne une adresse
# à part à chaque outil activé (immich.tailxxxx.ts.net…), pour que le trousseau ne mélange pas les
# mots de passe. Gardée par l'appli jusqu'à son expiration (services/tool_addresses.py). Facultative.
CLE_API_FICHIER=/opt/stacks/jabba-app/donnees/tailscale-api.json
CLE_API=""
if [ ! -s "$CLE_API_FICHIER" ] || ! grep -q tskey-api "$CLE_API_FICHIER"; then
  echo "  Une clé Tailscale pour que le serveur n'expire pas et que chaque outil ait son adresse."
  echo "  Sur ton ordinateur : login.tailscale.com/admin/settings/keys → Generate access token…"
  echo "  (description : Jabba) → Generate access token → Copy."
  read -rsp "  Colle-la puis Entrée (Entrée seule pour passer) : " CLE_API </dev/tty
  echo
  if [ -n "$CLE_API" ] && { ! [[ "$CLE_API" =~ ^tskey-api-[A-Za-z0-9-]{10,200}$ ]] ||
    ! printf 'Authorization: Bearer %s\n' "$CLE_API" |
      curl -fsS -o /dev/null -H @- https://api.tailscale.com/api/v2/tailnet/-/devices; }; then
    note "Clé Tailscale refusée : tu pourras la coller plus tard dans Jabba (Établi → Adresses des outils)."
    CLE_API=""
  fi
fi
if [ -n "$(tailscale status --json | jq -r '.Self.KeyExpiry // empty')" ]; then
  ID_SERVEUR=$(tailscale status --json | jq -r '.Self.ID')
  # La clé passe par l'entrée standard (-H @-), jamais dans la liste des processus.
  if [ -n "$CLE_API" ] && printf 'Authorization: Bearer %s\nContent-Type: application/json\n' "$CLE_API" |
    curl -fsS -o /dev/null -X POST -H @- -d '{"keyExpiryDisabled":true}' \
      "https://api.tailscale.com/api/v2/device/$ID_SERVEUR/key"; then
    ok "Clé Tailscale du serveur sans date d'expiration"
  else
    note "Dans la console Tailscale (login.tailscale.com/admin/machines) : sur la ligne $SERVEUR, … → Disable key expiry. Sinon le serveur se déconnecte dans quelques mois."
  fi
else
  ok "Clé Tailscale sans date d'expiration"
fi

# ------------------------------------------------------------ 8. Docker
etape "Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | lancer sh || echec "Installation de Docker impossible."
fi
# Le groupe docker équivaut à root sans mot de passe : le compte du serveur n'en fait pas
# partie (« sudo docker … » redemande le mot de passe, comme toute action d'admin).
if id -nG "$MOI" | tr ' ' '\n' | grep -qx docker; then
  gpasswd -d "$MOI" docker >/dev/null && note "$MOI retiré du groupe docker : utilise « sudo docker … » (effet à la prochaine connexion)."
fi
docker compose version >/dev/null 2>&1 || echec "Docker Compose absent."
ok "Docker $(docker --version | awk '{print $3}' | tr -d ,) installé"

# ------------------------------------------------------------ 9. SSH par clé seulement
etape "SSH par clé seulement"
if [ -s "$MAISON/.ssh/authorized_keys" ]; then
  printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/securite.conf
  if sshd -t 2>>"$JOURNAL"; then
    lancer systemctl reload ssh
    ok "Connexion SSH par clé seulement ($(grep -c . "$MAISON/.ssh/authorized_keys") clé(s) autorisée(s))"
  else
    rm -f /etc/ssh/sshd_config.d/securite.conf
    note "Réglage SSH refusé : laissé tel quel."
  fi
else
  note "Aucune clé SSH sur le compte $MOI : connexion par mot de passe laissée ouverte. Ajoute ta clé (ssh-copy-id), puis relance le script."
fi

# ------------------------------------------------------------ 10. Dossier des outils
etape "Dossier des outils"
mkdir -p /opt/stacks
chown "$MOI:$MOI" /opt/stacks
# (Dockge n'est plus installé : journaux et configuration de chaque outil sont dans l'Établi de Jabba.)
# Outils repris d'un ancien serveur : relancés, avec leurs adresses https d'avant (port du serveur).
if [ -f /var/lib/jabba/reprise-outils ]; then
  while read -r d; do
    case "$d" in /opt/stacks/*) ;; *) continue ;; esac
    [ -f "$d/compose.yaml" ] || [ -f "$d/docker-compose.yml" ] || continue
    if (cd "$d" && lancer docker compose up -d); then
      ok "Repris : $(basename "$d")"
    else
      note "$(basename "$d") n'a pas redémarré : ouvre-le dans l'Établi."
    fi
  done < /var/lib/jabba/reprise-outils
  if [ -s /var/lib/jabba/reprise-serve.json ]; then
    jq -r '(.Web // {}) | to_entries[] | "\(.key | split(":") | last) \(.value.Handlers["/"].Proxy // "")"' \
      /var/lib/jabba/reprise-serve.json | while read -r PORT_R CIBLE_R; do
      case "$PORT_R" in 5001|9000) continue ;; esac
      [[ "$PORT_R" =~ ^[0-9]+$ ]] && [[ "$CIBLE_R" =~ ^http://127\.0\.0\.1:[0-9]+$ ]] && lancer tailscale serve --bg --https="$PORT_R" "$CIBLE_R"
    done
  fi
  rm -f /var/lib/jabba/reprise-outils /var/lib/jabba/reprise-serve.json
fi

# ------------------------------------------------------------ 11. l'appli Jabba
etape "Appli Jabba"
APP=/opt/stacks/jabba-app
if [ ! -d "$APP/.git" ]; then
  runuser -u "$MOI" -- git clone --quiet "https://github.com/$DEPOT.git" "$APP" || echec "Téléchargement de l'appli impossible."
fi
cd "$APP" || echec "Dossier $APP introuvable."
runuser -u "$MOI" -- git fetch --quiet --tags
TAG=$(runuser -u "$MOI" -- git describe --tags --abbrev=0 "$(runuser -u "$MOI" -- git rev-list --tags --max-count=1)")
runuser -u "$MOI" -- git -c advice.detachedHead=false checkout --quiet "$TAG" || echec "Version $TAG introuvable."
if [ ! -f .env ]; then
  cat > .env <<EOF
# Réglages de l'appli Jabba sur ce serveur (créés par le script d'installation).
TS_USERS=$TS_LOGIN
ADMIN_USER=$MOI
JABBA_DEPOT=$DEPOT
SEUIL_BATTERIE=15
EOF
  chown "$MOI:$MOI" .env; chmod 600 .env
fi
# La clé Tailscale donnée à l'étape 7, pour l'appli (lisible par elle seule).
if [ -n "$CLE_API" ]; then
  mkdir -p donnees
  (umask 077 && printf '{"key": "%s"}\n' "$CLE_API" > "$CLE_API_FICHIER")
  unset CLE_API
fi
# Compte du serveur : la porte du Wi-Fi (page invités) tourne avec lui, pas en root.
grep -q '^JABBA_UID=' .env || printf 'JABBA_UID=%s\nJABBA_GID=%s\n' "$(id -u "$MOI")" "$(id -g "$MOI")" >> .env
# Carte graphique : donnée au lecteur vidéo de l'appli s'il y en a une (compose.yaml, JABBA_GPU).
[ -e /dev/dri/renderD128 ] && ! grep -q '^JABBA_GPU=' .env && echo 'JABBA_GPU=/dev/dri/renderD128' >> .env
# Lancée par systemd : la construction va au bout même si ce script s'arrête en route
# (par exemple s'il tourne dans le terminal de l'appli, qui redémarre à ce moment-là).
info "Construction de l'appli : 3 à 10 minutes."
systemd-run --wait --collect --quiet --unit="jabba-installation-$(date +%s)" -p WorkingDirectory="$APP" \
  docker compose up -d --build >> "$JOURNAL" 2>&1 || echec "Construction de l'appli impossible (détails : journalctl -u 'jabba-installation-*')."
if lancer tailscale serve --bg --https=9000 http://127.0.0.1:8090; then
  ok "Jabba $TAG installé : https://$TS_NOM:9000"
else
  note "Jabba tourne, mais l'adresse HTTPS n'a pas pu être créée : active « HTTPS Certificates » dans la console Tailscale (DNS), puis lance : sudo tailscale serve --bg --https=9000 http://127.0.0.1:8090"
fi

# ------------------------------------------------------------ 12. fin
etape "Vérification"
sleep 5
if docker ps --format '{{.Names}}' | grep -q jabba-app; then
  ok "L'appli tourne"
else
  note "L'appli ne tourne pas : docker logs jabba-app"
fi
findmnt -n /srv/data >/dev/null && ok "Données : $(df -h --output=avail /srv/data | tail -1 | xargs) libres sur /srv/data"
etckeeper commit "Installation Jabba" >/dev/null 2>&1 || true

echo
echo "${gras}${vert}C'est installé.${fin}"
echo
echo "  ${gras}Appli Jabba${fin} : https://$TS_NOM:9000"
echo "  Identifiant : ${gras}$SERVEUR${fin} · mot de passe : celui du compte $MOI"
echo "  Commande utile : sudo boite-noire (ce qui s'est passé sur le serveur)"
if [ ${#A_FAIRE[@]} -gt 0 ]; then
  echo
  echo "  ${gras}À faire de ton côté :${fin}"
  for a in "${A_FAIRE[@]}"; do echo "   • $a"; done
fi
echo
read -rp "Le serveur doit redémarrer pour finir (réseau, écran). Redémarrer maintenant ? (o/n) " r </dev/tty
if [ "$r" = o ]; then
  echo "Redémarrage… reconnecte-toi dans 2 minutes."
  systemctl reboot
else
  echo "Pense à redémarrer : sudo reboot"
fi
