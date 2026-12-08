#!/bin/bash
# Chiffrer le disque de données sur place (services/data_lock.py), en tâche de fond : il faut des heures.
# Comme on le recommande pour LUKS2 : le système de fichiers est réduit de 32 Mo (la place de l'en-tête),
# puis « cryptsetup reencrypt --encrypt » chiffre la partition en place. Une coupure en route se reprend
# (cryptsetup garde où il en est) : relancer reprend. La phrase est dans /run (mémoire), effacée à la fin.
# Après : /srv/data s'ouvre avec la phrase (crypttab « noauto ») ; tant qu'il est fermé, le dossier vide
# dessous est verrouillé (chattr +i) pour que rien ne s'écrive par erreur sur le disque du système.
# $DEV (la partition) est posé avant ce texte par l'action. L'étape en cours va dans /run/jabba-chiffrement.etat.
set -u
STATE=/run/jabba-chiffrement.etat
LOG=/run/jabba-chiffrement.journal
KEY=/run/jabba-cle-donnees
CONTAINERS=/run/jabba-chiffrement.conteneurs
step() { printf 'step=%s\nstarted=%s\n' "$1" "$(date +%s)" >"$STATE"; }
fail() {
  printf 'step=failed\nerror=%s\n' "$1" >"$STATE"
  shred -u "$KEY" 2>/dev/null || rm -f "$KEY"
  if [ "${2:-}" = remount ]; then mount "$DEV" /srv/data 2>/dev/null; fi
  # shellcheck disable=SC2046  # une liste d'identifiants, voulue en plusieurs mots
  docker start $(cat "$CONTAINERS" 2>/dev/null) >/dev/null 2>&1
  exit 1
}
[ -s "$KEY" ] || fail "Phrase absente."
resume=0
if cryptsetup isLuks "$DEV" 2>/dev/null; then
  resume=1 # une reprise après coupure : la partition est déjà en cours de chiffrement
fi
step stopping
docker ps -q >"$CONTAINERS"
# shellcheck disable=SC2046
docker stop $(cat "$CONTAINERS") >/dev/null 2>&1
if [ "$resume" = 0 ]; then
  umount /srv/data || fail "Le disque de données est encore utilisé : rien n'a été changé." remount
  step checking
  e2fsck -f -y "$DEV" >>"$LOG" 2>&1
  [ $? -le 1 ] || fail "Le disque a des erreurs : rien n'a été changé." remount
  blocks="$(dumpe2fs -h "$DEV" 2>/dev/null | awk -F: '/^Block count/ { gsub(/ /, "", $2); print $2 }')"
  bsize="$(dumpe2fs -h "$DEV" 2>/dev/null | awk -F: '/^Block size/ { gsub(/ /, "", $2); print $2 }')"
  if [ -z "$blocks" ] || [ -z "$bsize" ]; then
    fail "Taille illisible : rien n'a été changé." remount
  fi
  step shrinking
  resize2fs "$DEV" "$(((blocks * bsize - 32 * 1024 * 1024) / 1024))K" >>"$LOG" 2>&1 ||
    fail "Réduction impossible : rien n'a été changé." remount
fi
step encrypting
if [ "$resume" = 1 ]; then
  cryptsetup reencrypt --resume-only --key-file "$KEY" --progress-frequency 5 "$DEV" >>"$LOG" 2>&1 ||
    fail "Le chiffrement s'est arrêté en route : relance-le depuis Jabba pour le reprendre."
else
  cryptsetup reencrypt --encrypt --type luks2 --reduce-device-size 32M --batch-mode --key-file "$KEY" \
    --progress-frequency 5 "$DEV" >>"$LOG" 2>&1 ||
    fail "Le chiffrement s'est arrêté en route : relance-le depuis Jabba pour le reprendre."
fi
step finishing
# Le disque est chiffré : on le dit au système tout de suite (crypttab, fstab), avant même de l'ouvrir. Si
# l'ouverture rate ensuite, Jabba sait qu'il est chiffré et propose de le déverrouiller avec la phrase.
uuid="$(blkid -s UUID -o value "$DEV")"
grep -q '^jabba-data ' /etc/crypttab 2>/dev/null || echo "jabba-data UUID=$uuid none luks,noauto" >>/etc/crypttab
cp /etc/fstab /etc/fstab.jabba-avant-chiffrement
awk '$2 == "/srv/data" && $1 !~ /^#/ { print "/dev/mapper/jabba-data /srv/data ext4 defaults,nofail,noauto 0 2"; next } { print }' \
  /etc/fstab >/etc/fstab.jabba-nouveau && mv /etc/fstab.jabba-nouveau /etc/fstab
systemctl daemon-reload
if ! findmnt -n /srv/data >/dev/null 2>&1; then
  chattr +i /srv/data 2>/dev/null # le dossier vide sous le montage : rien ne s'y écrit quand c'est fermé
fi
[ -e /dev/mapper/jabba-data ] || cryptsetup open --type luks2 --key-file "$KEY" "$DEV" jabba-data ||
  fail "Chiffré, mais l'ouverture a échoué : déverrouille-le depuis l'Accueil de Jabba avec ta phrase."
resize2fs /dev/mapper/jabba-data >>"$LOG" 2>&1 # le système de fichiers reprend toute la place
mount /dev/mapper/jabba-data /srv/data || fail "Chiffré, mais le montage a échoué : déverrouille depuis Jabba."
shred -u "$KEY" 2>/dev/null || rm -f "$KEY"
# shellcheck disable=SC2046
docker start $(cat "$CONTAINERS") >/dev/null 2>&1
printf 'step=done\nended=%s\n' "$(date +%s)" >"$STATE"
