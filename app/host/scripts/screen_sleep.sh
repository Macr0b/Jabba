#!/bin/sh
# L'écran du serveur s'éteint après 1 minute, et le reste : sans redémarrer, et à chaque démarrage de Jabba.
# - délai de mise en veille de la console : 60 s (le même que consoleblank=60 posé par l'installeur) ;
# - seuls les messages graves du noyau s'affichent encore à l'écran (un message rallume l'écran) :
#   kernel.printk à 3, gardé dans /etc/sysctl.d ;
# - le terminal de l'écran (tty1) reçoit le même délai, puis, une minute plus tard, la mise hors tension : sans
#   ce second délai (zéro par défaut, donc jamais), l'écran devient seulement noir et le moniteur reste allumé,
#   rétroéclairage compris ; avec lui, le signal est coupé et le moniteur passe en veille.
# Écrit ensuite le délai en place et le niveau des messages, pour l'appli.
echo 60 > /sys/module/kernel/parameters/consoleblank 2>/dev/null || true
printf '%s\n' '# Jabba : seuls les messages graves du noyau rallument l'"'"'écran du serveur.' \
  'kernel.printk = 3 4 1 3' > /etc/sysctl.d/90-jabba-ecran.conf
sysctl -q -p /etc/sysctl.d/90-jabba-ecran.conf || true
if [ -c /dev/tty1 ]; then
  TERM=linux setterm --blank 1 --powersave powerdown --powerdown 1 > /dev/tty1 < /dev/tty1 2>/dev/null || true
fi
printf 'consoleblank=%s printk=%s\n' "$(cat /sys/module/kernel/parameters/consoleblank 2>/dev/null)" \
  "$(cut -f1 /proc/sys/kernel/printk 2>/dev/null)"
