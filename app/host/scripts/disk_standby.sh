#!/bin/sh
# Arrêter un disque USB (services/disk_sleep.py), comme hd-idle : d'abord l'ordre ATA (hdparm -y), puis, si
# le boîtier l'ignore, l'ordre SCSI « arrête-toi » (sg_start ou sdparm), que beaucoup de boîtiers USB
# comprennent mieux. Écrit la façon qui a marché (« hdparm standby », « scsi standby ») ou « none ».
# « hdparm -C » demande s'il dort sans le réveiller. Le prochain accès le relance tout seul.
disk="$1"
hdparm -y "$disk" >/dev/null 2>&1
sleep 3
case "$(hdparm -C "$disk" 2>/dev/null)" in
  *standby* | *sleeping*)
    echo "hdparm standby"
    exit 0
    ;;
esac
if command -v sg_start >/dev/null 2>&1 && sg_start --stop "$disk" >/dev/null 2>&1; then
  echo "scsi standby"
  exit 0
fi
if command -v sdparm >/dev/null 2>&1 && sdparm --command=stop "$disk" >/dev/null 2>&1; then
  echo "scsi standby"
  exit 0
fi
echo "none"
