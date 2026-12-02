#!/bin/sh
# Les journaux d'un outil (tous ses conteneurs) : $0 son dossier, $1 combien de lignes par conteneur.
cd "$0" || exit 1
docker compose logs --no-color --timestamps --tail "$1" 2>&1 | tail -c 500000
