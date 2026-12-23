#!/bin/sh
# Mettre à jour un outil, avec retour en arrière (bouton « Mettre à jour » de l'Établi, ou tout seul aux heures de
# travail : services/tool_auto_update.py). L'ancienne version de chaque image est notée avant le téléchargement et
# n'est effacée qu'une fois la nouvelle bien repartie : chaque conteneur tourne (et se dit en bonne santé s'il a un
# test), deux fois de suite à 20 s d'écart. Sinon, chaque image reprend son ancienne version et l'outil redémarre
# avec. Limite : un outil qui a déjà converti sa base de données à la nouvelle version peut refuser l'ancienne ;
# le code 3 le dit, et la sauvegarde reste le recours.
# Écrit une ligne : « unchanged » (rien de neuf), « updated », ou « rolled_back » (l'ancienne version tourne).
# Code 3 si l'outil ne repart ni avec la nouvelle version ni avec l'ancienne.
# $1 : le dossier de l'outil.
set -u
cd "$1" || exit 1
before="$(mktemp)"
trap 'rm -f "$before"' EXIT
for ref in $(docker compose config --images 2>/dev/null); do
  echo "$ref $(docker image inspect -f '{{.Id}}' "$ref" 2>/dev/null)" >>"$before"
done
if ! docker compose pull -q; then
  echo "Téléchargement impossible : l'outil n'a pas changé." >&2
  exit 1
fi
changed=0
while read -r ref id; do
  [ "$(docker image inspect -f '{{.Id}}' "$ref" 2>/dev/null)" = "$id" ] || changed=1
done <"$before"
if [ "$changed" = 0 ]; then
  echo unchanged
  exit 0
fi

# Vrai quand tous les conteneurs de l'outil tournent (ou ont fini sans erreur), deux fois de suite ; $1 : secondes au plus.
running_well() {
  end=$(($(date +%s) + $1))
  stable=0
  while [ "$(date +%s)" -lt "$end" ]; do
    states="$(docker compose ps -a --format '{{.State}}|{{.Health}}|{{.ExitCode}}')"
    if [ -n "$states" ] && ! echo "$states" | grep -qvE '^(running\|(healthy)?\|[0-9]+|exited\|[a-z]*\|0)$'; then
      stable=$((stable + 1))
      [ "$stable" -ge 2 ] && return 0
    else
      stable=0
    fi
    sleep 20
  done
  return 1
}

docker compose up -d >/dev/null 2>&1
if running_well 900; then
  docker image prune -f >/dev/null
  echo updated
  exit 0
fi
while read -r ref id; do
  case "$ref" in *@sha256:*) continue ;; esac # une image épinglée n'a pas changé
  [ -n "$id" ] && docker tag "$id" "$ref"
done <"$before"
docker compose up -d >/dev/null 2>&1
if running_well 300; then
  echo rolled_back
  exit 0
fi
echo "L'outil ne repart ni avec la nouvelle version ni avec l'ancienne." >&2
exit 3
