#!/bin/sh
# Après le passage en RAID 6 (services/raid_grow.py) : le disque de données prend la place en plus. En clair, le
# système de fichiers s'agrandit tout de suite, monté. Chiffré et ouvert, le chiffrement s'agrandit d'abord ; s'il
# redemande la phrase (elle n'est gardée nulle part), ou si le disque est fermé, la place arrive au prochain
# déverrouillage (data_unlock.sh agrandit à l'ouverture). Écrit « grown » ou « later ».
# $1 : le miroir (/dev/mdX).
set -u
array="$1"
source="$(findmnt -n -o SOURCE /srv/data 2>/dev/null)"
if [ "$source" = "$array" ]; then
  resize2fs "$array" >/dev/null 2>&1 || exit 1
  echo grown
  exit 0
fi
if [ "$source" = /dev/mapper/jabba-data ] && cryptsetup status jabba-data 2>/dev/null | grep -q "device: *$array\$"; then
  if cryptsetup resize jabba-data </dev/null >/dev/null 2>&1 && resize2fs /dev/mapper/jabba-data >/dev/null 2>&1; then
    echo grown
    exit 0
  fi
fi
echo later
