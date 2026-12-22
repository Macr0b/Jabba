#!/bin/sh
# Retirer d'un miroir un disque qui faiblit, avant de le remplacer (services/raid.py) : il est déclaré en panne
# puis enlevé ; le miroir continue sur les autres disques. $1 : le miroir (/dev/mdX) ; $2 : la partition membre.
# Refusé si le miroir ne supporterait pas ce retrait : il garde toujours de quoi lire les données (un disque sur
# deux en miroir, deux sur quatre en RAID 6).
set -u
array="$1"
part="$2"
details="$(mdadm --detail "$array")"
healthy="$(echo "$details" | grep -c 'active sync')"
devices="$(echo "$details" | awk -F': *' '/Raid Devices/ {print $2}')"
tolerated=1
echo "$details" | grep -q 'Raid Level : raid6' && tolerated=2
if echo "$details" | grep 'active sync' | grep -q "$part\$" && [ $((healthy - 1)) -lt $((devices - tolerated)) ]; then
  echo "Sans ce disque, les données ne seraient plus lisibles : il reste." >&2
  exit 1
fi
mdadm --manage "$array" --fail "$part" >/dev/null 2>&1
mdadm --manage "$array" --remove "$part" || exit 1
