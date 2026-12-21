#!/bin/sh
# Les voyants des baies d'un NAS de la série DX/DXP (services/bay_leds.py), sans pilote à part : le petit contrôleur des voyants
# répond à l'adresse 0x3a du bus « SMBus I801 adapter » (protocole publié par le projet libre
# miskcoo/ugreen_leds_controller, licence MIT). Un ordre = un bloc de 12 octets écrit au registre du voyant :
# 00 a0 01 00 00, la commande, 4 paramètres, puis la somme des 10 premiers octets sur 2 octets. Le contrôleur dit
# au registre 0x80 si l'ordre est pris (1). Voyants : 0 marche, 1 réseau, 2 à 9 les baies 1 à 8.
# Commandes : 1 luminosité, 2 couleur, 3 allumé/éteint, 4 clignote, 5 respire.
#
# $1 : probe (le modèle, le bus, et l'état lisible du voyant de marche : rien n'est changé)
#      ports (pour chaque disque sdX, son port SATA : « sdb 2 »)
#      set BUS VOYANT COMMANDE P1 P2 P3 P4
set -u
adapter() {
  for entry in /sys/class/i2c-dev/*; do
    case "$(cat "$entry/device/name" 2>/dev/null)" in
      "SMBus I801 adapter"*) echo "${entry##*/}" | sed 's/i2c-//'; return 0 ;;
    esac
  done
  return 1
}
case "$1" in
  probe)
    echo "model=$(cat /sys/class/dmi/id/product_name 2>/dev/null)"
    modprobe i2c-dev 2>/dev/null
    bus="$(adapter)" || { echo "bus="; exit 0; }
    echo "bus=$bus"
    command -v i2ctransfer >/dev/null 2>&1 || { echo "tools=0"; exit 0; }
    echo "tools=1"
    echo "status=$(i2ctransfer -y "$bus" w1@0x3a 0x81 r11 2>/dev/null)"
    ;;
  ports)
    for disk in /sys/block/sd*; do
      [ -e "$disk" ] || continue
      port="$(readlink -f "$disk" | grep -o 'ata[0-9]*' | head -n 1 | tr -dc '0-9')"
      echo "${disk##*/} ${port:-0}"
    done
    ;;
  set)
    bus="$2" led="$3" cmd="$4"
    sum=$((0xa1 + cmd + $5 + $6 + $7 + $8))
    tries=0
    while [ "$tries" -lt 5 ]; do
      i2cset -y "$bus" 0x3a "$led" 0x00 0xa0 0x01 0x00 0x00 "$cmd" "$5" "$6" "$7" "$8" $((sum >> 8)) $((sum & 255)) i \
        2>/dev/null
      sleep 0.03
      [ "$(i2cget -y "$bus" 0x3a 0x80 2>/dev/null)" = 0x01 ] && exit 0
      tries=$((tries + 1))
    done
    exit 1
    ;;
esac
