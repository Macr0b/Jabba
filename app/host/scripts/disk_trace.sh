#!/bin/sh
# Qui se sert de ce disque (services/disk_trace.py) : fatrace écoute $2 secondes les accès au seul disque monté
# en $1 (-c : le disque du dossier courant), puis chaque programme vu reçoit son conteneur (lu dans /proc).
# Sortie : les lignes de fatrace (« programme(pid): R /chemin », 5000 au plus), puis « #PID pid conteneur ».
# Rien n'est lu dans les fichiers eux-mêmes. Code 3 : fatrace n'est pas encore installé.
command -v fatrace >/dev/null 2>&1 || exit 3
cd "$1" || exit 2
out=$(mktemp)
timeout $(($2 + 10)) fatrace -c -s "$2" >"$out" 2>/dev/null
head -n 5000 "$out"
for pid in $(sed -n 's/^[^(]*(\([0-9]*\)):.*/\1/p' "$out" | sort -u | head -n 50); do
  container="$(grep -o 'docker[-/][0-9a-f]\{12\}' "/proc/$pid/cgroup" 2>/dev/null | head -n 1 | sed 's/^docker.//')"
  if [ -n "$container" ] && command -v docker >/dev/null 2>&1; then
    container="$(docker inspect --format '{{.Name}}' "$container" 2>/dev/null | sed 's#^/##')"
  fi
  echo "#PID $pid ${container:--}"
done
rm -f "$out"
exit 0
