#!/bin/sh
# L'état des miroirs (services/raid.py), sans réveiller les disques : tout vient du noyau (/sys, mdadm --detail
# interroge le noyau, pas les disques). Pour chaque miroir, un bloc « ARRAY=mdX » puis ses lignes « clé=valeur » :
# celles de « mdadm --detail --export » (niveau, membres et leur rôle), puis l'état de la vérification ou de la
# reconstruction (sync_action, sync_completed), le nombre d'écarts de la dernière vérification (mismatch_cnt) et
# les disques entiers qui portent chaque membre (MEMBER_DISK_<partition>=<disque>), la taille du miroir et celle de
# ces disques, en octets (SYS_size, MEMBER_SIZE_<partition>).
for sys in /sys/block/md*; do
  [ -d "$sys/md" ] || continue
  name="${sys##*/}"
  echo "ARRAY=$name"
  mdadm --detail --export "/dev/$name" 2>/dev/null
  for key in sync_action sync_completed degraded mismatch_cnt array_state; do
    [ -r "$sys/md/$key" ] && echo "SYS_$key=$(cat "$sys/md/$key")"
  done
  echo "SYS_size=$(($(cat "$sys/size") * 512))"
  for member in "$sys"/slaves/*; do
    [ -e "$member" ] || continue
    part="${member##*/}"
    disk="$(lsblk -n -d -o PKNAME "/dev/$part" 2>/dev/null)"
    echo "MEMBER_DISK_$part=${disk:-$part}"
    if [ -n "$disk" ]; then
      echo "MEMBER_SIZE_$part=$(lsblk -b -n -d -o SIZE "/dev/$disk" 2>/dev/null)"
    fi
  done
done
