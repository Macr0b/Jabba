#!/bin/sh
# La vérification mensuelle d'un miroir (services/raid.py), à la place des minuteurs de Debian (mdcheck_start et
# mdcheck_continue, coupés : ils tournent la nuit à une heure au hasard). Jabba la lance dans les heures de
# travail et la met en pause à la fin : elle reprend plus tard où elle s'était arrêtée (sync_min).
# $1 : le miroir (mdX) ; $2 : start (à partir de $3, en secteurs) | pause (affiche où elle en est) | timers (coupe
# les minuteurs de Debian).
set -u
md="/sys/block/$1/md"
case "$2" in
  start)
    echo "$3" >"$md/sync_min"
    echo check >"$md/sync_action"
    ;;
  pause)
    position="$(cut -d' ' -f1 "$md/sync_completed")"
    case "$position" in *[!0-9]* | "") position=0 ;; esac
    echo idle >"$md/sync_action"
    echo 0 >"$md/sync_min"
    echo "$position"
    ;;
  timers)
    systemctl disable --now mdcheck_start.timer mdcheck_continue.timer >/dev/null 2>&1
    systemctl mask mdcheck_start.timer mdcheck_continue.timer >/dev/null 2>&1
    echo ok
    ;;
esac
