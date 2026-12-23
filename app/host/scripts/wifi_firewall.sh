#!/bin/sh
# Pare-feu du serveur (services/guest_network.py), refait seulement s'il change. $1 : la carte réseau de la
# maison ; la suite : les ports des outils fermés au Wi-Fi des invités.
# 1. Wi-Fi des invités : depuis la carte $1, ces ports sont fermés aux outils Docker (chaîne JABBA-WIFI,
#    accrochée à DOCKER-USER), en IPv4 et en IPv6.
# 2. Garde IPv6 (chaîne JABBA-V6, accrochée à INPUT) : beaucoup de box laissent entrer tout l'IPv6 (pare-feu
#    IPv6 coupé d'office), et Docker publie aussi les ports en IPv6, par un relais qui fait passer le visiteur
#    pour une adresse interne (172.16.0.0/12) : Nextcloud le croirait relais de confiance, la porte du Wi-Fi le
#    croirait de la maison. Depuis Internet, seules passent les réponses, Tailscale (UDP 41641) et la porte de
#    Nextcloud (Caddy, TCP 8443) ; depuis la maison (préfixes de la carte $1, adresses locales), tout passe sauf
#    les ports fermés aux invités, comme en IPv4.
# Code 1 si une règle n'a pas pu être posée.
interface="$1"
shift
status=0

# $1 : ip6tables ou iptables ; $2 : la chaîne ; $3 : son point d'accroche (vide : chaîne appelée par une autre) ;
# $4 : les règles voulues, une par ligne, écrites comme « -S » les montre (sinon elles seraient refaites à chaque fois).
apply_chain() {
  tables="$1"
  chain="$2"
  hook="$3"
  wanted="$4"
  current=$("$tables" -S "$chain" 2>/dev/null | grep '^-A ')
  if [ "$wanted" = "$current" ] && { [ -z "$hook" ] || "$tables" -C "$hook" -j "$chain" 2>/dev/null; }; then
    return 0
  fi
  "$tables" -N "$chain" 2>/dev/null
  "$tables" -F "$chain" || return 1
  echo "$wanted" | while read -r rule; do
    [ -z "$rule" ] && continue
    # shellcheck disable=SC2086 # une règle = plusieurs mots, sans espace ni caractère spécial dedans
    "$tables" $rule || echo erreur
  done | grep -q erreur && return 1
  [ -z "$hook" ] || "$tables" -C "$hook" -j "$chain" 2>/dev/null || "$tables" -I "$hook" -j "$chain"
}

for tables in iptables ip6tables; do
  "$tables" -S DOCKER-USER >/dev/null 2>&1 || continue
  wanted=$(for port in "$@"; do echo "-A JABBA-WIFI -i $interface -p tcp -m conntrack --ctorigdstport $port --ctdir ORIGINAL -j DROP"; done)
  apply_chain "$tables" JABBA-WIFI DOCKER-USER "$wanted" || status=1
done

if ip6tables -S INPUT >/dev/null 2>&1; then
  lan=$(for port in "$@"; do echo "-A JABBA-V6-LAN -p tcp -m tcp --dport $port -j DROP"; done)
  apply_chain ip6tables JABBA-V6-LAN "" "$lan" || status=1
  # les préfixes de la maison : ceux que la box annonce sur la carte (routes « sur place »)
  prefixes=$(ip -6 -o route show dev "$interface" 2>/dev/null | awk '$1 ~ /::\/[0-9]+$/ && $1 !~ /^fe80/ {print $1}' | sort -u)
  guard=$(
    echo "-A JABBA-V6 -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN"
    echo "-A JABBA-V6 -i lo -j RETURN"
    echo "-A JABBA-V6 -i tailscale0 -j RETURN"
    echo "-A JABBA-V6 -p ipv6-icmp -j RETURN"
    for prefix in fe80::/10 fc00::/7 $prefixes; do
      echo "-A JABBA-V6 -s $prefix -g JABBA-V6-LAN" # « -g » : la maison ne revient pas jusqu'au refus final
    done
    echo "-A JABBA-V6 -p udp -m udp --dport 41641 -j RETURN"
    echo "-A JABBA-V6 -p tcp -m tcp --dport 8443 -j RETURN"
    echo "-A JABBA-V6 -j DROP"
  )
  apply_chain ip6tables JABBA-V6 INPUT "$guard" || status=1
fi
exit $status
