#!/bin/sh
# L'état d'un disque USB sans le réveiller (services/disk_sleep.py) : « standby », « active » ou « unknown ».
# « hdparm -C » (vérifier le mode d'alimentation) puis « smartctl -n standby » : ni l'un ni l'autre ne relance
# un disque arrêté.
disk="$1"
case "$(hdparm -C "$disk" 2>/dev/null)" in
  *standby* | *sleeping*) echo standby; exit 0 ;;
  *"active/idle"* | *idle*) echo active; exit 0 ;;
esac
if command -v smartctl >/dev/null 2>&1; then
  smartctl -n standby -i "$disk" >/dev/null 2>&1
  case $? in
    2) echo standby; exit 0 ;;
    0) echo active; exit 0 ;;
  esac
fi
echo unknown
