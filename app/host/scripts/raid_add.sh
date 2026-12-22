#!/bin/sh
# Ajouter un disque neuf à un miroir (services/raid.py) : celui qui remplace un disque en panne. Il est préparé
# comme un membre sain (raid_prepare.sh, placé avant ce texte), puis sa partition rejoint le miroir : le noyau
# recopie tout dessus, en fond (« reconstruction »). $1 : le miroir (/dev/mdX) ; $2 : le disque neuf (/dev/sdX).
set -u
array="$1"
new="$2"
healthy="$(healthy_disk "$array")" || fail "Aucun disque sain dans ce miroir."
part="$(prepare_disk "$new" "$healthy")" || exit 1
mdadm --manage "$array" --add "$part" || fail "Le miroir refuse ce disque."
save_conf
echo "$part"
