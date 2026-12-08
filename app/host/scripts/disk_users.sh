#!/bin/sh
# Qui se sert de ce disque en ce moment (services/disk_sleep.py, « Qui réveille ce disque ? ») : les
# programmes qui y ont un fichier ouvert ou s'y trouvent, et le conteneur (l'outil) de chacun. Lu dans
# /proc seulement : rien n'est lu sur le disque lui-même. Une ligne par programme : « nom conteneur ».
mount="$1"
for entry in /proc/[0-9]*; do
  hit=""
  case "$(readlink "$entry/cwd" 2>/dev/null)" in "$mount" | "$mount"/*) hit=1 ;; esac
  if [ -z "$hit" ]; then
    for fd in "$entry"/fd/*; do
      case "$(readlink "$fd" 2>/dev/null)" in "$mount"/*) hit=1 && break ;; esac
    done
  fi
  [ -n "$hit" ] || continue
  name="$(cat "$entry/comm" 2>/dev/null)"
  container="$(grep -o 'docker[-/][0-9a-f]\{12\}' "$entry/cgroup" 2>/dev/null | head -n 1 | sed 's/^docker.//')"
  if [ -n "$container" ] && command -v docker >/dev/null 2>&1; then
    container="$(docker inspect --format '{{.Name}}' "$container" 2>/dev/null | sed 's#^/##')"
  fi
  echo "${name:-?} ${container:--}"
done | sort -u | head -n 20
