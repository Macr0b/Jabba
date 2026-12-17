// Guide : les fiches de dépannage (les soucis les plus courants, dans l'ordre des gestes à faire).
// Même forme que topics.js ; « unreachable » est la fiche ouverte depuis l'écran « serveur injoignable ».
//
// Sommaire :
//   partagé : TROUBLE_TOPICS
import { t } from "../core/i18n.js";

export const TROUBLE_TOPICS = [
  {
    id: "unreachable",
    icon: "alert-triangle",
    title: t("Jabba ne s'ouvre pas ou dit « injoignable »"),
    steps: [
      t("Ouvre l'appli Tailscale sur cet appareil : elle doit indiquer « Connected »."),
      t("Coupe tout autre VPN : il peut bloquer Tailscale et le réseau local."),
      t(
        "Vérifie que le serveur est allumé (après une coupure de courant, rallume-le) et que son câble réseau va bien à la box.",
      ),
      t("Essaie depuis un autre appareil : si ça marche ailleurs, le souci vient de cet appareil."),
      t("Juste après une mise à jour de l'appli, attends 2 minutes."),
    ],
  },
  {
    id: "second-factor",
    icon: "key",
    title: t("Se connecter sans son téléphone (double vérification)"),
    steps: [
      t(
        "À la connexion, touche « Utiliser un code de secours » et tape l'un des 10 codes reçus à l'activation (chaque code sert une fois).",
      ),
      t(
        "Plus de codes ni de téléphone : un autre super admin ouvre Réglages, Sécurité, carte Double vérification, « Téléphone perdu (autre compte) ».",
      ),
      t("Une fois reconnecté, ajoute ton nouveau téléphone et crée de nouveaux codes de secours."),
    ],
  },
  {
    id: "password",
    icon: "lock",
    title: t("Mot de passe oublié"),
    steps: [
      t("Compte du serveur : « Mot de passe oublié ? » à la connexion, puis le code de secours (6 mots)."),
      t(
        "Autre compte admin : « Mot de passe oublié ? » envoie une demande au super admin ; une fois acceptée, un mot de passe provisoire s'affiche sur ton appareil.",
      ),
    ],
  },
  {
    id: "disk-missing",
    icon: "database",
    title: t("Un disque branché n'apparaît pas"),
    steps: [
      t("Attends 15 secondes, puis Disques, « Actualiser »."),
      t(
        "Formats lisibles : exFAT, FAT, NTFS, ext4. Un disque formaté pour Mac (APFS) est signalé comme illisible : reformate-le en exFAT.",
      ),
      t(
        "Le disque fait des petits clics et n'apparaît pas : il manque de courant. Branche-le directement sur le serveur, ou sur un hub qui a son propre bloc secteur.",
      ),
      t("Si tu avais choisi « Oublier ce disque », remets-le en ajout automatique depuis Disques."),
    ],
  },
  {
    id: "disk-empty",
    icon: "folder",
    title: t("Un dossier de disque paraît vide dans Fichiers"),
    steps: [
      t(
        "Juste après le branchement, Nextcloud relit le disque : quelques minutes pour un gros disque. Actualise ensuite.",
      ),
      t("Vérifie dans Disques que le disque est bien affiché avec son espace utilisé."),
    ],
  },
  {
    id: "alerts-missing",
    icon: "bell",
    title: t("Les alertes n'arrivent pas"),
    steps: [
      t("Sur téléphone, Jabba doit être installée sur l'écran d'accueil pour recevoir des alertes."),
      t("Réglages, Alertes : active les alertes sur cet appareil et vérifie les interrupteurs par type."),
      t("Réglages de l'appareil, Notifications, Jabba : elles doivent être autorisées."),
    ],
  },
  {
    id: "guests-missing",
    icon: "wifi",
    title: t("Les invités n'arrivent pas sur la page Wi-Fi"),
    steps: [
      t("Invités : l'accès doit être ouvert."),
      t("L'invité doit être sur le même Wi-Fi que le serveur, sans VPN."),
      t("Donne-lui le QR code ; si tu as changé le code, l'ancien ne marche plus."),
    ],
  },
  {
    id: "tool-down",
    icon: "tools",
    title: t("Un outil du serveur ne s'ouvre pas"),
    steps: [
      t("Établi : le curseur de l'outil doit être activé."),
      t("Menu ••• de sa carte, « Redémarrer », puis attends une minute."),
      t("Un outil arrêté ou illisible est aussi signalé dans le Journal (Système)."),
    ],
  },
  {
    id: "boot",
    icon: "power",
    title: t("Le serveur ne revient pas après un redémarrage"),
    steps: [
      t(
        "Attends 5 minutes : un disque lent ou une vérification peuvent retarder le démarrage. Le serveur ne réapparaît dans Tailscale qu'à la fin.",
      ),
      t(
        "Écran noir et rien ne bouge : débranche les disques et adaptateurs USB, puis éteins (appui long sur le bouton).",
      ),
      t(
        "Réglages du BIOS conseillés pour un portable serveur : démarrage USB et réseau désactivés, Fast Boot désactivé, disque interne en premier.",
      ),
      t(
        "Si la machine bloque parfois au démarrage : Réglages, Serveur, « Redémarrage après une mise à jour » sur « À la main ». Jabba te prévient et tu redémarres quand tu es devant.",
      ),
      t("Si les blocages continuent : mise à jour du BIOS (site du fabricant), ou changer de machine."),
    ],
  },
  {
    id: "recovery",
    icon: "lifebuoy",
    title: t("Plan de reprise : le serveur est mort, tout réinstaller"),
    steps: [
      t(
        "Dès aujourd'hui : range la phrase de passe des sauvegardes et le code de secours du serveur dans ton gestionnaire de mots de passe, pas seulement sur le serveur.",
      ),
      t(
        "Sur une machine neuve : installe Debian, puis la méthode d'installation de Jabba (installer.sh), avec le même nom de serveur.",
      ),
      t(
        "Branche le disque des sauvegardes, connecte-toi au serveur en SSH et liste les copies : restic -r /chemin/du/disque/.sauvegardes-jabba snapshots (la phrase de passe est demandée).",
      ),
      t(
        "Remets les fichiers : restic -r … restore latest --target / --include /srv/data. Pareil pour /opt/stacks (les outils et leurs réglages).",
      ),
      t(
        "Nextcloud : réimporte /opt/stacks/nextcloud/sauvegarde-base.sql dans le conteneur nextcloud-db avant de le relancer depuis l'Établi.",
      ),
    ],
    tip: t(
      "Fais ce test une fois, à blanc, sur un autre ordinateur : c'est le seul moyen d'être sûr que la sauvegarde sert vraiment.",
    ),
  },
];
