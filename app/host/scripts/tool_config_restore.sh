#!/bin/sh
# Revenir à la configuration d'avant (la dernière copie de .jabba-copies/) : $0 le dossier de l'outil.
cd "$0" || exit 1
# shellcheck disable=SC2010,SC2012  # noms simples, faits par nous
last=$(ls -1t .jabba-copies 2>/dev/null | grep -v '\.env$' | head -n 1)
[ -n "$last" ] || { echo "Aucune copie à remettre."; exit 2; }
stamp=${last%%.*}
file=${last#*.}
cp -p ".jabba-copies/$last" "$file"
[ -f ".jabba-copies/$stamp.env" ] && cp -p ".jabba-copies/$stamp.env" .env
rm -f ".jabba-copies/$last" ".jabba-copies/$stamp.env"
docker compose up -d --remove-orphans 2>&1 && echo "OK"
