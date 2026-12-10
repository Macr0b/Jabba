#!/bin/sh
# Le modèle des nouveaux comptes Nextcloud : un seul fichier, « Lis-moi.md », au lieu des fichiers d'exemple.
# $1 : le dossier du modèle (dans les données de Nextcloud), $2 : le texte du Lis-moi.
set -eu
mkdir -p "$1"
printf '%s\n' "$2" >"$1/Lis-moi.md"
chown -R 33:33 "$1"
chmod 750 "$1"
chmod 640 "$1/Lis-moi.md"
