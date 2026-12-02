#!/bin/sh
# Installe un outil à toi (ce que Dockge permettait) : $0 son dossier (nouveau), $1 le compose.yaml,
# $2 le .env (ou vide). Vérifié par « docker compose config » avant tout lancement ; refusé, rien ne reste.
[ -e "$0" ] && { echo "Un outil porte déjà ce nom."; exit 2; }
mkdir -p "$0" && cd "$0" || exit 1
printf '%s\n' "$1" > compose.yaml
if [ -n "$2" ]; then
  (umask 077 && printf '%s\n' "$2" > .env)
fi
if ! errors=$(docker compose config -q 2>&1); then
  cd / && rm -rf "$0"
  echo "Refusé, rien n'a été installé : $errors"
  exit 2
fi
if ! docker compose up -d 2>&1; then
  docker compose down 2>/dev/null
  cd / && rm -rf "$0"
  echo "L'outil n'a pas pu démarrer : rien n'est resté installé."
  exit 3
fi
echo "OK"
