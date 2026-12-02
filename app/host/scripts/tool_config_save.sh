#!/bin/sh
# Enregistre la configuration d'un outil, avec filet : $0 son dossier, $1 le nouveau fichier compose,
# $2 le nouveau .env (une valeur « •••••• » garde l'ancienne), $3 « 1 » si le .env est envoyé,
# $4 le programme qui vérifie le compose tel que Docker le comprendra (host/compose_check.py).
# 1. copie de l'état actuel dans .jabba-copies/ (les 10 dernières) ;
# 2. vérification par « docker compose config », puis du résultat (droits, dossiers) : refusé, rien ne change ;
# 3. relance de l'outil ; s'il ne repart pas, l'ancienne configuration est remise et relancée.
cd "$0" || exit 1
file=""
for candidate in compose.yaml compose.yml docker-compose.yaml docker-compose.yml; do
  [ -f "$candidate" ] && file="$candidate" && break
done
[ -n "$file" ] || { echo "Pas de fichier compose dans $0."; exit 1; }
stamp=$(date +%Y%m%d-%H%M%S)
mkdir -p .jabba-copies
cp -p "$file" ".jabba-copies/$stamp.$file"
[ -f .env ] && cp -p .env ".jabba-copies/$stamp.env"
# shellcheck disable=SC2012  # noms simples, faits par nous
ls -1t .jabba-copies | tail -n +21 | while read -r old; do rm -f ".jabba-copies/$old"; done
printf '%s\n' "$1" > ".jabba-new.$file"
if [ "$3" = 1 ]; then
  printf '%s\n' "$2" | awk -F= 'NR == FNR { old[$1] = $0; next } index($0, "=••••••") && ($1 in old) { print old[$1]; next } { print }' .env - > .jabba-new.env 2>/dev/null \
    || printf '%s\n' "$2" > .jabba-new.env
else
  cp -p .env .jabba-new.env 2>/dev/null || : > .jabba-new.env
fi
if ! errors=$(docker compose -f ".jabba-new.$file" --env-file .jabba-new.env config -q 2>&1); then
  rm -f ".jabba-new.$file" .jabba-new.env
  echo "Refusé, rien n'a changé : $errors"
  exit 2
fi
if ! verdict=$(docker compose -f ".jabba-new.$file" --env-file .jabba-new.env config --format json 2>/dev/null | python3 -c "$4" "$0"); then
  rm -f ".jabba-new.$file" .jabba-new.env
  [ -n "$verdict" ] || verdict="Refusé : le fichier n'a pas pu être vérifié."
  echo "$verdict Rien n'a changé."
  exit 2
fi
chmod --reference="$file" ".jabba-new.$file" 2>/dev/null
mv ".jabba-new.$file" "$file"
[ -f .env ] && chmod --reference=.env .jabba-new.env 2>/dev/null
mv .jabba-new.env .env
if docker compose up -d --remove-orphans 2>&1; then
  sleep 15
  if [ -z "$(docker compose ps --status restarting -q 2>/dev/null)" ]; then
    echo "OK"
    exit 0
  fi
fi
echo "L'outil ne repart pas avec cette configuration : l'ancienne est remise."
cp -p ".jabba-copies/$stamp.$file" "$file"
[ -f ".jabba-copies/$stamp.env" ] && cp -p ".jabba-copies/$stamp.env" .env
docker compose up -d --remove-orphans 2>&1
exit 3
