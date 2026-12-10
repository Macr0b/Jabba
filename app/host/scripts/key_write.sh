#!/bin/sh
# Copier sur une clé (services/photos_key.py) : la clé, ajoutée en lecture seule, n'est ouverte en écriture
# que le temps de la copie. $1 son dossier (/srv/disques/…), $2 « rw » ou « ro ». /etc/fstab n'est pas touché.
set -e
mountpoint -q "$1" || { echo "La clé n'est pas montée." >&2; exit 4; }
[ "$2" = ro ] && sync
mount -o remount,"$2" "$1"
