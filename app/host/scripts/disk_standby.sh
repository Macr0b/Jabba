#!/bin/sh
# Arrêter un disque USB (services/disk_sleep.py), comme hd-idle : d'abord l'ordre ATA (hdparm -y), puis, si
# le boîtier l'ignore, l'ordre SCSI « arrête-toi » (sg_start ou sdparm), que beaucoup de boîtiers USB
# comprennent mieux. Après chaque ordre, on vérifie (« hdparm -C », sinon « smartctl -n standby » : demander
# s'il dort ne le réveille pas), car certains boîtiers disent « d'accord » et laissent tourner le disque.
# Écrit : « hdparm standby » ou « scsi standby » (vérifié), « scsi unverified » (ordre accepté, mais le
# boîtier ne sait pas dire s'il dort), ou « none » (refusé, ou le disque tourne encore).
disk="$1"

# L'état du disque sans le réveiller : standby, active, ou unknown.
power() {
  case "$(hdparm -C "$disk" 2>/dev/null)" in
    *standby* | *sleeping*) echo standby; return ;;
    *"active/idle"* | *idle*) echo active; return ;;
  esac
  if command -v smartctl >/dev/null 2>&1; then
    smartctl -n standby -i "$disk" >/dev/null 2>&1
    case $? in
      2) echo standby; return ;;
      0) echo active; return ;;
    esac
  fi
  echo unknown
}

hdparm -y "$disk" >/dev/null 2>&1
sleep 3
[ "$(power)" = standby ] && { echo "hdparm standby"; exit 0; }
stopped=""
if command -v sg_start >/dev/null 2>&1 && sg_start --stop "$disk" >/dev/null 2>&1; then
  stopped=1
elif command -v sdparm >/dev/null 2>&1 && sdparm --command=stop "$disk" >/dev/null 2>&1; then
  stopped=1
fi
[ -n "$stopped" ] || { echo "none"; exit 0; }
sleep 5
case "$(power)" in
  standby) echo "scsi standby" ;;
  active) echo "none" ;;
  *) echo "scsi unverified" ;;
esac
