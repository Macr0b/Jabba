#!/bin/sh
# Pendant qu'un disque dort (services/disk_wake_watch.py) : fatrace écoute en continu les accès au seul disque
# monté en $2. Le premier programme qui y touche est celui qui le réveille, même pour une lecture très courte.
# $1 : start, read ou stop ; $2 : le dossier de montage ; $3 : le disque (sdb), qui nomme l'écoute.
#  start : lance l'écoute en service à part (jabba-veille-sdb : 2 jours et 300 accès au plus). Code 3 : fatrace
#          n'est pas encore installé.
#  read  : les accès notés (« heure programme(pid): R /chemin »), puis « #PID pid conteneur » pour les
#          programmes encore là ; l'écoute s'arrête.
#  stop  : l'arrête.
# Aucun fichier n'est lu : fatrace ne voit que les noms des fichiers touchés et les programmes.
mode="$1"
mount="$2"
disk="$3"
unit="jabba-veille-$disk"
log="/run/jabba-veille-$disk.log"

stop_watch() {
  systemctl stop "$unit" >/dev/null 2>&1
  rm -f "$log"
}

case "$mode" in
start)
  command -v fatrace >/dev/null 2>&1 || exit 3
  stop_watch
  # stdbuf : chaque accès est écrit tout de suite (sinon il attendrait dans la mémoire du tube)
  # shellcheck disable=SC2016 # $1 est celui du petit script lancé par systemd-run, pas celui-ci
  systemd-run --unit="$unit" --collect --property=RuntimeMaxSec=2d --working-directory="$mount" \
    sh -c 'stdbuf -oL fatrace -c -t 2>/dev/null | head -n 300 >"$1"' veille "$log" >/dev/null 2>&1 || exit 2
  ;;
read)
  if [ -f "$log" ]; then
    cat "$log"
    for pid in $(sed -n 's/^[0-9:.]* [^(]*(\([0-9]*\)):.*/\1/p' "$log" | sort -u | head -n 50); do
      container="$(grep -o 'docker[-/][0-9a-f]\{12\}' "/proc/$pid/cgroup" 2>/dev/null | head -n 1 | sed 's/^docker.//')"
      if [ -n "$container" ] && command -v docker >/dev/null 2>&1; then
        container="$(docker inspect --format '{{.Name}}' "$container" 2>/dev/null | sed 's#^/##')"
      fi
      echo "#PID $pid ${container:--}"
    done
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
