#!/bin/sh
# Pendant qu'un disque dort (services/disk_wake_watch.py) : le noyau note chaque demande envoyée à ce disque
# (événement block_rq_issue de tracefs, dans une instance à part, filtrée sur ce disque), avec le programme qui
# la fait. Aucun programme ne tourne pendant la veille, rien à installer, et ça marche quel que soit le format
# du disque (exFAT compris, que fatrace ne sait pas écouter). Aucun fichier n'est lu.
# $1 : start, read ou stop ; $2 : le dossier de montage (vérifié par Jabba) ; $3 : le disque (sdc).
#  start : prépare l'instance et commence à noter. Code 3 : le noyau ne le permet pas (pas de tracefs).
#  read  : « #NOW secondes-depuis-le-démarrage secondes-epoch », les demandes notées (300 au plus), puis
#          « #PID pid conteneur » pour les programmes encore là ; l'écoute s'arrête.
#  stop  : l'arrête.
mode="$1"
disk="$3"
tracing=/sys/kernel/tracing
instance="$tracing/instances/jabba-veille-$disk"
event="$instance/events/block/block_rq_issue"

stop_watch() {
  if [ -d "$instance" ]; then
    echo 0 >"$event/enable" 2>/dev/null
    rmdir "$instance" 2>/dev/null
  fi
  rm -f "/run/jabba-veille-$disk.log" # laissé par les versions 0.24.1 et 0.24.2 (écoute par fatrace)
}

case "$mode" in
start)
  [ -d "$tracing/instances" ] && [ -r "/sys/block/$disk/dev" ] || exit 3
  stop_watch
  numbers="$(cat "/sys/block/$disk/dev")"
  # le numéro du disque tel que le noyau l'écrit dans ses événements : (majeur << 20) | mineur
  number=$(((${numbers%:*} << 20) | ${numbers#*:}))
  mkdir "$instance" || exit 3
  echo 64 >"$instance/buffer_size_kb"
  echo "dev == $number" >"$event/filter" || exit 3
  echo 1 >"$event/enable" || exit 3
  ;;
read)
  if [ -d "$instance" ]; then
    echo "#NOW $(cut -d' ' -f1 /proc/uptime) $(date +%s)"
    grep 'block_rq_issue' "$instance/trace" | head -n 300 >"/run/jabba-veille-$disk.tmp"
    cat "/run/jabba-veille-$disk.tmp"
    for pid in $(sed -n 's/^ *.*-\([0-9][0-9]*\) *\[.*/\1/p' "/run/jabba-veille-$disk.tmp" | sort -u | head -n 50); do
      container="$(grep -o 'docker[-/][0-9a-f]\{12\}' "/proc/$pid/cgroup" 2>/dev/null | head -n 1 | sed 's/^docker.//')"
      if [ -n "$container" ] && command -v docker >/dev/null 2>&1; then
        container="$(docker inspect --format '{{.Name}}' "$container" 2>/dev/null | sed 's#^/##')"
      fi
      echo "#PID $pid ${container:--}"
    done
    rm -f "/run/jabba-veille-$disk.tmp"
  fi
  stop_watch
  ;;
stop)
  stop_watch
  ;;
*)
  exit 2
  ;;
esac
exit 0
