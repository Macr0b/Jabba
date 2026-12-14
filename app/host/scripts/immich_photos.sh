#!/bin/sh
# Immich en vitrine (services/photos_showcase.py) : le lien « photos » du dossier d'Immich pointe sur le
# dossier Photos de Jabba, et le conteneur ne voit que lui, en lecture seule (/jabba/photos) : rien d'autre
# du disque de données (Papiers, Nextcloud des comptes…). $0 le dossier d'Immich, $1 le dossier Photos (sous
# /srv/data). Le chemin est relu ici (liens suivis) ; Immich redémarre seulement si le lien change.
set -e
cd "$0"
target=$(realpath -e "$1")
case "$target" in
  /srv/data/?*) ;;
  *) echo "Dossier refusé : $1" >&2; exit 2 ;;
esac
[ -d "$target" ] || { echo "Pas un dossier : $1" >&2; exit 2; }
current=""
[ -L photos ] && current=$(readlink photos)
[ "$current" = "$target" ] && exit 0
if [ -d photos ] && [ ! -L photos ]; then rmdir photos; fi
ln -sfn "$target" photos
docker compose up -d --force-recreate immich-server
