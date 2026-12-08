#!/bin/sh
# Déverrouiller le disque de données chiffré (services/data_lock.py) : la phrase arrive sur l'entrée standard,
# va droit à cryptsetup et n'est écrite nulle part. Puis le disque est monté sur /srv/data et les outils
# qui tournaient sans lui sont relancés pour le voir. Codes : 0 ouvert, 3 phrase refusée, 4 montage raté.
uuid="$(awk '$1 == "jabba-data" { sub(/^UUID=/, "", $2); print $2 }' /etc/crypttab)"
[ -n "$uuid" ] || { echo "Le disque de données n'est pas chiffré."; exit 2; }
if findmnt -n /srv/data >/dev/null 2>&1; then
  echo "Déjà ouvert."
  exit 0
fi
if [ ! -e /dev/mapper/jabba-data ]; then
  cryptsetup open --type luks2 --key-file=- "/dev/disk/by-uuid/$uuid" jabba-data || exit 3
fi
mount /dev/mapper/jabba-data /srv/data || exit 4
resize2fs /dev/mapper/jabba-data >/dev/null 2>&1 # au cas où un chiffrement s'est arrêté juste avant
# Les outils démarrés pendant que le disque était fermé ne le voient pas : on les relance (pas Jabba).
for id in $(docker ps -q --filter status=running --filter status=restarting 2>/dev/null); do
  project="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$id" 2>/dev/null)"
  case "$project" in jabba*) continue ;; esac
  docker restart "$id" >/dev/null 2>&1 &
done
wait
echo "ouvert"
