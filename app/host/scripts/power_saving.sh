#!/bin/sh
# Économies d'énergie du serveur (services/power_saving.py), à chaque démarrage de Jabba puis chaque jour.
# Seulement des réglages sans risque connu ; jamais les ports USB (un disque ou un onduleur pourrait se
# déconnecter) ni l'économie du bus PCIe (certaines cartes réseau décrochent).
# - Linux garde plus longtemps en mémoire la liste des dossiers et fichiers : moins de lectures de disque ;
# - les écritures sont regroupées toutes les 15 s (au lieu de 5) : le disque est moins souvent réveillé ;
# - plus de chien de garde du noyau qui réveille le processeur chaque seconde ;
# - liaison SATA en économie quand le disque ne travaille pas, carte son endormie ;
# - processeur : préférence « équilibré, côté économie » (Intel et AMD récents) ;
# - Bluetooth coupé ; Wi-Fi coupé s'il n'est pas branché et que le serveur passe par le câble (rallumé
#   sinon : sans câble, il peut servir).
# /etc/jabba/sans-economies présent : rien n'est fait (pour revenir en arrière en cas de souci).
# Écrit ensuite ce qui est en place, un mot par réglage, pour l'appli.
if [ -e /etc/jabba/sans-economies ]; then
  echo "desactive"
  exit 0
fi
done=""
printf '%s\n' '# Jabba : moins de réveils du disque et du processeur (services/power_saving.py).' \
  'vm.vfs_cache_pressure = 50' 'vm.dirty_writeback_centisecs = 1500' 'kernel.nmi_watchdog = 0' \
  > /etc/sysctl.d/60-jabba-economies.conf
sysctl -q -p /etc/sysctl.d/60-jabba-economies.conf 2>/dev/null && done="$done cache"
for policy in /sys/class/scsi_host/host*/link_power_management_policy; do
  [ -w "$policy" ] && echo med_power_with_dipm > "$policy" 2>/dev/null && sata=1
done
[ -n "${sata:-}" ] && done="$done sata"
if [ -w /sys/module/snd_hda_intel/parameters/power_save ]; then
  echo 1 > /sys/module/snd_hda_intel/parameters/power_save && done="$done son"
fi
for preference in /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference; do
  [ -w "$preference" ] && echo balance_power > "$preference" 2>/dev/null && cpu=1
done
[ -n "${cpu:-}" ] && done="$done processeur"
route=$(ip route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit }}')
wired=""
[ -n "$route" ] && [ ! -d "/sys/class/net/$route/wireless" ] && wired=1
for radio in /sys/class/rfkill/rfkill*; do
  [ -e "$radio/type" ] || continue
  case "$(cat "$radio/type")" in
    bluetooth) echo 1 > "$radio/soft" 2>/dev/null && done="$done bluetooth" ;;
    wlan)
      # Le Wi-Fi n'est coupé que s'il ne sert à rien : câble branché, et aucune adresse sur le Wi-Fi.
      used=""
      for card in /sys/class/net/*/wireless; do
        [ -e "$card" ] || continue
        name=$(basename "$(dirname "$card")")
        ip -4 -o addr show dev "$name" 2>/dev/null | grep -q inet && used=1
      done
      if [ -n "$wired" ] && [ -z "$used" ]; then
        echo 1 > "$radio/soft" 2>/dev/null && done="$done wifi"
      else
        echo 0 > "$radio/soft" 2>/dev/null || true # plus de câble : le Wi-Fi revient (il peut servir)
      fi
      ;;
  esac
done
echo "${done# }"
