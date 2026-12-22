#!/bin/sh
# Passer un miroir de deux disques en RAID 6 sur quatre disques, sur place, sans rien effacer (services/raid_grow.py).
# Les deux disques neufs sont préparés comme un membre sain (raid_prepare.sh, placé avant ce texte), ajoutés en
# secours, puis :
#   1. le miroir devient un RAID 5 de deux disques : même contenu, rien ne bouge (instantané) ;
#   2. RAID 6 sur quatre disques : le noyau redistribue les données en fond (des heures). Le serveur reste
#      utilisable ; une coupure en route, la transformation reprend au démarrage suivant.
# Pas de fichier de secours : le miroir a son en-tête au début des disques (format 1.2), le noyau déplace les
# données sur place. Un refus en route ramène au miroir de départ, intact.
# $1 : le miroir (/dev/mdX) ; $2 $3 : les deux disques neufs (/dev/sdX).
set -u
array="$1"
first="$2"
second="$3"
name="${array#/dev/}"
[ "$first" != "$second" ] || fail "Il faut deux disques différents."
details="$(mdadm --detail --export "$array")"
echo "$details" | grep -qx 'MD_LEVEL=raid1' || fail "Ce n'est pas un miroir."
echo "$details" | grep -qx 'MD_DEVICES=2' || fail "Le miroir doit avoir deux disques."
echo "$details" | grep -qx 'MD_METADATA=1.2' || fail "Ce miroir est d'un format ancien : il ne se transforme pas sur place."
[ "$(cat "/sys/block/$name/md/degraded")" = 0 ] || fail "Le miroir doit être entier : remplace d'abord le disque qui manque."
case "$(cat "/sys/block/$name/md/sync_action")" in
  idle) ;;
  check) echo idle >"/sys/block/$name/md/sync_action" ;; # la vérification du mois attendra
  *) fail "Le miroir travaille déjà (reconstruction en cours) : réessaie quand elle est finie." ;;
esac
healthy="$(healthy_disk "$array")" || fail "Aucun disque sain dans ce miroir."
part1="$(prepare_disk "$first" "$healthy")" || exit 1
part2="$(prepare_disk "$second" "$healthy")" || exit 1
mdadm --manage "$array" --add "$part1" "$part2" >/dev/null || fail "Le miroir refuse les disques neufs."
if ! mdadm --grow "$array" --level=5 >/dev/null; then
  save_conf
  fail "Transformation refusée : le miroir est intact, les disques neufs restent en secours."
fi
if ! mdadm --grow "$array" --level=6 --raid-devices=4 >/dev/null; then
  mdadm --grow "$array" --level=1 >/dev/null 2>&1 # retour au miroir de départ
  save_conf
  fail "Le passage en RAID 6 a été refusé : le miroir est intact, les disques neufs restent en secours."
fi
save_conf
update-initramfs -u >/dev/null 2>&1 # au démarrage, le RAID 6 est reconnu (et sa transformation reprend)
echo "$part1 $part2"
