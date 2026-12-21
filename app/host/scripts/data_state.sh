#!/bin/sh
# L'état du disque de données (services/data_lock.py) : chiffré ou non, ouvert ou verrouillé, et s'il peut
# être chiffré (une partition à lui ou un miroir, en ext4, pas sur le disque du système). Une ligne « clé=valeur » par
# information ; rien n'est lu sur le disque lui-même. Pendant un chiffrement : l'étape et l'avancement.
encrypted=0
grep -q '^jabba-data ' /etc/crypttab 2>/dev/null && encrypted=1
mounted=0
findmnt -n /srv/data >/dev/null 2>&1 && mounted=1
source="$(findmnt -n -o SOURCE /srv/data 2>/dev/null)"
fstype="$(findmnt -n -o FSTYPE /srv/data 2>/dev/null)"
root_disk="$(lsblk -n -o PKNAME "$(findmnt -n -o SOURCE /)" 2>/dev/null | head -n 1)"
data_disk=""
[ -n "$source" ] && data_disk="$(lsblk -n -o PKNAME "$source" 2>/dev/null | head -n 1)"
# Un miroir (/dev/mdX) n'a pas de disque parent : il compte comme un disque à part (jamais celui du système).
case "$source" in /dev/md*) [ -z "$data_disk" ] && data_disk="${source#/dev/}" ;; esac
separate=0
[ "$mounted" = 1 ] && [ "$(findmnt -n -o TARGET --target /srv/data)" = /srv/data ] && [ -n "$data_disk" ] && [ "$data_disk" != "$root_disk" ] && separate=1
echo "encrypted=$encrypted"
echo "mounted=$mounted"
echo "device=$source"
echo "fstype=$fstype"
echo "separate=$separate"
echo "size=$(lsblk -b -n -d -o SIZE "$source" 2>/dev/null | head -n 1)"
if [ -f /run/jabba-chiffrement.etat ]; then
  cat /run/jabba-chiffrement.etat
  progress="$(tr '\r' '\n' </run/jabba-chiffrement.journal 2>/dev/null | grep -o '[0-9.]*%' | tail -n 1)"
  echo "progress=$progress"
fi
