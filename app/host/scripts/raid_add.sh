#!/bin/sh
# Ajouter un disque neuf à un miroir (services/raid.py) : celui qui remplace un disque en panne. Le disque neuf
# reçoit la même table de partitions qu'un membre sain (sgdisk -R), avec de nouveaux identifiants (sgdisk -G), puis
# sa partition rejoint le miroir : le noyau recopie tout dessus, en fond (« reconstruction »).
# $1 : le miroir (/dev/mdX) ; $2 : le disque neuf (/dev/sdX). Refus si le disque sert déjà (monté, membre d'un
# miroir, disque du système) ou s'il est plus petit qu'un membre.
set -u
array="$1"
new="$2"
fail() { echo "$1" >&2; exit 1; }
root_disk="$(lsblk -n -o PKNAME "$(findmnt -n -o SOURCE /)" 2>/dev/null | head -n 1)"
[ "/dev/$root_disk" != "$new" ] || fail "C'est le disque du système."
lsblk -n -o MOUNTPOINT "$new" | grep -q . && fail "Ce disque est utilisé (monté)."
lsblk -n -o FSTYPE "$new" | grep -q linux_raid_member && fail "Ce disque fait déjà partie d'un miroir."
healthy=""
for member in $(mdadm --detail "$array" | awk '/active sync/ {print $NF}'); do
  healthy="/dev/$(lsblk -n -d -o PKNAME "$member")"
  break
done
[ -n "$healthy" ] || fail "Aucun disque sain dans ce miroir."
[ "$(lsblk -b -n -d -o SIZE "$new")" -ge "$(lsblk -b -n -d -o SIZE "$healthy")" ] || fail "Le disque neuf est plus petit."
wipefs -a "$new" >/dev/null || fail "Disque illisible."
sgdisk -R "$new" "$healthy" >/dev/null || fail "Partitionnement impossible."
sgdisk -G "$new" >/dev/null || fail "Partitionnement impossible."
partprobe "$new" 2>/dev/null
udevadm settle
part="$(lsblk -n -p -o NAME,TYPE "$new" | awk '$2 == "part" {print $1; exit}')"
[ -n "$part" ] || fail "Partition introuvable."
mdadm --manage "$array" --add "$part" || fail "Le miroir refuse ce disque."
mdadm --detail --scan >/etc/mdadm/mdadm.conf.jabba && mv /etc/mdadm/mdadm.conf.jabba /etc/mdadm/mdadm.conf
echo "$part"
