#!/bin/bash
# Exercice de restauration : un fichier de la copie $1 (chemin $2) relu et déchiffré par restic, réduit à
# son empreinte (sha256) : rien n'est écrit sur le disque. Échec si restic n'arrive pas au bout.
set -o pipefail
restic --no-lock dump "$1" "$2" | sha256sum | cut -c1-64
