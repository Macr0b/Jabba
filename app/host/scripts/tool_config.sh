#!/bin/sh
# La configuration d'un outil, à lire (jamais à modifier d'ici) : $0 son dossier.
# Le fichier compose tel quel ; le .env avec la valeur des secrets cachée (mot de passe, clé, jeton…).
cd "$0" || exit 1
for file in compose.yaml compose.yml docker-compose.yaml docker-compose.yml; do
  if [ -f "$file" ]; then
    printf '=== %s ===\n' "$file"
    head -c 200000 "$file"
    printf '\n'
    break
  fi
done
if [ -f .env ]; then
  printf '=== .env ===\n'
  sed -E 's/^([A-Za-z0-9_]*(PASS|SECRET|KEY|TOKEN|PEPPER|SALT|AUTH)[A-Za-z0-9_]*)=.*/\1=••••••/I' .env | head -c 50000
fi
