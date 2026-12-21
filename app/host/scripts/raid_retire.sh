#!/bin/sh
# Retirer d'un miroir un disque qui faiblit, avant de le remplacer (services/raid.py) : il est déclaré en panne
# puis enlevé ; le miroir continue sur l'autre disque. $1 : le miroir (/dev/mdX) ; $2 : la partition membre.
# Refusé si c'est le dernier disque sain : on ne vide jamais un miroir.
set -u
array="$1"
part="$2"
healthy="$(mdadm --detail "$array" | grep -c 'active sync')"
if mdadm --detail "$array" | grep 'active sync' | grep -q "$part\$" && [ "$healthy" -le 1 ]; then
  echo "C'est le dernier disque sain du miroir : il reste." >&2
  exit 1
fi
mdadm --manage "$array" --fail "$part" >/dev/null 2>&1
mdadm --manage "$array" --remove "$part" || exit 1
