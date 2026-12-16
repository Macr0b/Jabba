#!/bin/sh
# Qui se sert de ce disque (services/disk_trace.py) : fatrace écoute $2 secondes les accès au seul disque monté
# en $1 (-c : le disque du dossier courant), puis chaque programme vu reçoit son conteneur (lu dans /proc).
# Sortie : les lignes de fatrace (« programme(pid): R /chemin », 5000 au plus), puis « #PID pid conteneur ».
# Rien n'est lu dans les fichiers eux-mêmes. Code 3 : fatrace n'est pas encore installé.
# Disque que fatrace refuse (exFAT) : les demandes notées par le noyau, à la place (voir plus bas).
command -v fatrace >/dev/null 2>&1 || exit 3
cd "$1" || exit 2
out=$(mktemp)
errors=$(mktemp)
timeout $(($2 + 10)) fatrace -c -s "$2" >"$out" 2>"$errors"
if grep -q 'not supported' "$errors"; then
  # Un disque que fatrace ne sait pas écouter (exFAT) : le noyau note les demandes envoyées au disque, avec le
  # programme qui les fait (sans le dossier). Lignes « … block_rq_issue: … [programme] », lues par Jabba.
  source="$(findmnt -no SOURCE --target "$1")"
  disk="$(lsblk -no PKNAME "$source" 2>/dev/null | head -n 1)"
  [ -n "$disk" ] || disk="$(basename "$source")"
  instance="/sys/kernel/tracing/instances/jabba-ecoute-$disk"
  if [ -r "/sys/block/$disk/dev" ] && mkdir "$instance" 2>/dev/null; then
    numbers="$(cat "/sys/block/$disk/dev")"
    echo "dev == $(((${numbers%:*} << 20) | ${numbers#*:}))" >"$instance/events/block/block_rq_issue/filter"
    echo 1 >"$instance/events/block/block_rq_issue/enable"
    sleep "$2"
    echo 0 >"$instance/events/block/block_rq_issue/enable"
    grep 'block_rq_issue' "$instance/trace" >"$out"
    rmdir "$instance"
  fi
fi
rm -f "$errors"
head -n 5000 "$out"
pids="$({
  sed -n 's/^[^(]*(\([0-9]*\)):.*/\1/p' "$out"
  sed -n 's/^ *.*-\([0-9][0-9]*\) *\[.*block_rq_issue.*/\1/p' "$out"
} | sort -u | head -n 50)"
for pid in $pids; do
  container="$(grep -o 'docker[-/][0-9a-f]\{12\}' "/proc/$pid/cgroup" 2>/dev/null | head -n 1 | sed 's/^docker.//')"
  if [ -n "$container" ] && command -v docker >/dev/null 2>&1; then
    container="$(docker inspect --format '{{.Name}}' "$container" 2>/dev/null | sed 's#^/##')"
  fi
  echo "#PID $pid ${container:--}"
done
rm -f "$out"
exit 0
