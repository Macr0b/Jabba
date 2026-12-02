#!/bin/sh
# Consommation du processeur (services/power_saving.py) : le compteur d'énergie du processeur (RAPL, Intel
# et AMD récents, lisible par root seul), relu à 2 secondes d'écart. Écrit des milliwatts, ou rien si le
# processeur ne le donne pas. Un compteur qui repart de zéro entre deux lectures : on prend sa portée.
total=0
found=""
for zone in /sys/class/powercap/intel-rapl:[0-9]; do
  [ -r "$zone/energy_uj" ] || continue
  first=$(cat "$zone/energy_uj")
  eval "first_$(basename "$zone" | tr -c 'a-z0-9\n' '_')=$first"
  found=1
done
[ -n "$found" ] || exit 0
sleep 2
for zone in /sys/class/powercap/intel-rapl:[0-9]; do
  [ -r "$zone/energy_uj" ] || continue
  key=$(basename "$zone" | tr -c 'a-z0-9\n' '_')
  eval "first=\${first_$key:-}"
  [ -n "$first" ] || continue
  second=$(cat "$zone/energy_uj")
  if [ "$second" -lt "$first" ]; then
    second=$((second + $(cat "$zone/max_energy_range_uj")))
  fi
  total=$((total + second - first))
done
echo $((total / 2000))
