#!/bin/sh
# Ce que partagent les gestes qui posent un disque neuf dans un miroir (raid_add.sh, raid_convert.sh) : ce texte est
# placé avant le leur (host/actions_raid.py). Un disque neuf reçoit la même table de partitions qu'un membre sain
# (sgdisk -R), avec de nouveaux identifiants (sgdisk -G). Refus si le disque sert déjà (monté, membre d'un miroir,
# disque du système) ou s'il est plus petit qu'un membre.
#
# Sommaire :
#   fail(texte)                 : le message pour Jabba, puis arrêt
#   healthy_disk(miroir)        : le disque entier d'un membre sain
#   prepare_disk(neuf, sain)    : partitionne le disque neuf comme le sain ; écrit sa partition
#   save_conf()                 : le miroir se réassemble seul au démarrage, sous le même nom
fail() {
  echo "$1" >&2
  exit 1
}

healthy_disk() {
  for member in $(mdadm --detail "$1" | awk '/active sync/ {print $NF}'); do
    echo "/dev/$(lsblk -n -d -o PKNAME "$member")"
    return 0
  done
  return 1
}

prepare_disk() {
  root_disk="$(lsblk -n -o PKNAME "$(findmnt -n -o SOURCE /)" 2>/dev/null | head -n 1)"
  [ "/dev/$root_disk" != "$1" ] || fail "$1 : c'est le disque du système."
  lsblk -n -o MOUNTPOINT "$1" | grep -q . && fail "$1 est utilisé (monté)."
  lsblk -n -o FSTYPE "$1" | grep -q linux_raid_member && fail "$1 fait déjà partie d'un miroir."
  [ "$(lsblk -b -n -d -o SIZE "$1")" -ge "$(lsblk -b -n -d -o SIZE "$2")" ] || fail "$1 est plus petit que les disques du miroir."
  wipefs -a "$1" >/dev/null || fail "$1 est illisible."
  sgdisk -R "$1" "$2" >/dev/null || fail "Partitionnement de $1 impossible."
  sgdisk -G "$1" >/dev/null || fail "Partitionnement de $1 impossible."
  partprobe "$1" 2>/dev/null
  udevadm settle
  part="$(lsblk -n -l -p -o NAME,TYPE "$1" | awk '$2 == "part" {print $1; exit}')"
  [ -n "$part" ] || fail "Partition de $1 introuvable."
  echo "$part"
}

save_conf() {
  mdadm --detail --scan >/etc/mdadm/mdadm.conf.jabba && mv /etc/mdadm/mdadm.conf.jabba /etc/mdadm/mdadm.conf
}
