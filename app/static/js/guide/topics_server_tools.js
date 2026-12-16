// Guide : les fiches des outils qui tournent à côté de Jabba (Nextcloud, Jellyfin, AdGuard Home, Vaultwarden,
// Immich, Time Machine, l'antivirus) et ce qui vaut pour tous (accès, adresses, journaux, désinstaller).
// Même forme que topics.js ; show vise la carte de l'outil dans l'Établi (installé, ou à ajouter).
//
// Sommaire :
//   partagé : SERVER_TOOL_TOPICS
//   interne : card, TOOLS, COMMON
import { t } from "../core/i18n.js";

// La carte d'un outil dans l'Établi, qu'il soit installé ou proposé.
const card = (id) => ({ to: "outils", targets: [`[data-card="${id}"]`, `[data-offer="${id}"]`, `#${id}-offer`] });

const TOOLS = [
  {
    id: "nextcloud",
    icon: "cloud",
    title: t("Nextcloud : tes fichiers partout"),
    intro: t(
      "Nextcloud synchronise tes fichiers entre le serveur, l'ordinateur et le téléphone. Jabba l'installe et le règle : rien à taper.",
    ),
    steps: [
      t(
        "Établi, « Ajouter un outil », Nextcloud, « Ajouter » : 5 à 10 minutes la première fois, la carte suit l'avancement.",
      ),
      t(
        "Menu ••• de la carte, « Identifiants » : range ce mot de passe dans ton gestionnaire, c'est le seul de Nextcloud à garder.",
      ),
      t(
        "Sur chaque appareil : Fichiers, « Autres actions », « Sur mes appareils » donne le bon téléchargement et l'adresse à copier.",
      ),
      t(
        "Sur ordinateur, « À la demande » laisse les fichiers sur le serveur tant que tu ne les ouvres pas : rien ne remplit le disque.",
      ),
      t("Conseillé : la double vérification de Nextcloud (avatar, Paramètres personnels, Sécurité)."),
      t(
        "L'appli dit « déconnecté » ou « identifiants invalides » ? Elle vise une ancienne adresse : retire le compte dans l'appli, puis ajoute-le avec l'adresse donnée par Jabba.",
      ),
    ],
    tip: t(
      "Les disques USB : Nextcloud ne les relit plus de lui-même (il les réveillerait) ; Jabba lui fait relire un disque quand il est réveillé. Un fichier copié sur le disque ailleurs apparaît donc au réveil suivant. Un fichier supprimé reste 30 jours dans la corbeille de Nextcloud.",
    ),
    show: card("nextcloud"),
  },
  {
    id: "jellyfin",
    icon: "movie",
    title: t("Jellyfin : films et séries sur la télé"),
    intro: t(
      "Jellyfin lit tes films et séries sur la télé, le téléphone ou l'ordinateur. Jabba fait l'assistant de démarrage et crée les médiathèques Films et Séries.",
    ),
    steps: [
      t("Établi, « Ajouter un outil », Jellyfin, « Ajouter ». Le mot de passe est dans « Identifiants »."),
      t("Range les films dans « Films et séries › Films », les séries dans « Films et séries › Séries »."),
      t(
        "Un disque USB apparaît dans /disques/<son nom> : ajoute une médiathèque vers ses sous-dossiers, jamais sa racine.",
      ),
      t("Sur la télé ou le téléphone : une appli Jellyfin, à l'adresse de la carte (Tailscale allumé)."),
    ],
    tip: t(
      "Processeur Intel : Tableau de bord, Lecture, Transcodage, « Intel QuickSync » rend la lecture plus légère. Si une vidéo refuse ensuite de se lire, remets « Aucune ».",
    ),
    show: card("jellyfin"),
  },
  {
    id: "adguard",
    icon: "shield-check",
    title: t("AdGuard Home : moins de pubs"),
    intro: t(
      "AdGuard Home bloque publicités et traqueurs, seulement pour les appareils que tu choisis. Un nouvel appareil passe sans filtre.",
    ),
    steps: [
      t("Établi, « Ajouter un outil », AdGuard Home : Jabba crée son compte et coupe le filtrage général."),
      t("Sur un appareil : réglages Wi-Fi, DNS manuel, l'adresse du serveur. Il apparaît alors dans Jabba."),
      t("Menu ••• de la carte, « Appareils » : un interrupteur par appareil, effet immédiat."),
      t(
        "Toute la maison, une fois en confiance : le serveur comme DNS dans la box. Serveur éteint, plus aucun site ne s'ouvre.",
      ),
    ],
    tip: t(
      "Un site coince ? Journal des requêtes dans la page d'AdGuard, puis « Débloquer » ; ou éteins l'appareil dans Jabba le temps de dépanner. Les pubs des grandes plateformes vidéo passent quand même : un bloqueur dans le navigateur s'en charge.",
    ),
    show: card("adguard-home"),
  },
  {
    id: "vaultwarden",
    icon: "lock",
    title: t("Vaultwarden : tes mots de passe"),
    intro: t(
      "Un gestionnaire de mots de passe chez toi, compatible avec les applis Bitwarden (ordinateur, téléphone, navigateur).",
    ),
    steps: [
      t("« Ouvrir » (il s'ouvre à part), puis « Créer un compte » : un e-mail et un mot de passe principal."),
      t("Le mot de passe principal ne se retrouve pas, même par le serveur : note-le sur papier, en lieu sûr."),
      t(
        "Ton coffre créé : menu ••• de la carte, « Réglages », ferme les inscriptions (sinon quiconque atteint le serveur peut s'en créer un).",
      ),
      t("Dans les applis Bitwarden : choisis « Auto-hébergé » et donne l'adresse de la carte."),
      t(
        "Pour reprendre tes anciens mots de passe : exporte-les en CSV, puis Outils, « Importer des données » ; supprime le fichier ensuite.",
      ),
    ],
    tip: t(
      "Le coffre reste joignable même si Jabba est arrêté, et les applis gardent une copie chiffrée hors connexion. Il ne s'affiche pas dans Jabba : c'est voulu, contre les fausses pages.",
    ),
    show: card("vaultwarden"),
  },
  {
    id: "immich",
    icon: "photo",
    title: t("Immich : la galerie photos"),
    intro: t(
      "Immich montre tes photos façon galerie : chronologie, carte, visages, recherche. Environ 3 Go de mémoire.",
    ),
    steps: [
      t("Établi, « Ajouter un outil », Immich. Le premier compte créé est l'administrateur."),
      t(
        "Avec l'outil Photos de Jabba : Photos, « Immich en vitrine », « Brancher Immich » ; chaque dossier devient un album.",
      ),
      t(
        "Les photos du téléphone arrivent par l'appli Nextcloud : n'active pas la sauvegarde automatique de l'appli Immich.",
      ),
      t("Pour d'autres personnes : Administration, Utilisateurs, « Créer un utilisateur »."),
    ],
    tip: t(
      "Le serveur rame à la première analyse ? Coupe la reconnaissance des visages le temps qu'elle finisse (Administration, Paramètres).",
    ),
    show: card("immich"),
  },
  {
    id: "time-machine",
    icon: "history",
    title: t("Time Machine : la sauvegarde des Mac"),
    intro: t(
      "Le serveur devient le disque de sauvegarde de tes Mac, par le réseau. Pas de page web : tout se fait depuis le Mac.",
    ),
    steps: [
      t("Établi, « Ajouter un outil », Time Machine, puis menu ••• de la carte, « Identifiants »."),
      t("Sur le Mac : Réglages Système, Général, Time Machine, « Ajouter un disque de sauvegarde », TimeMachine."),
      t("Utilisateur « timemachine » et le mot de passe copié ; garde-le dans le trousseau."),
      t("Laisse la première sauvegarde se faire à la maison, Mac branché : des heures selon la taille."),
    ],
    tip: t(
      "À l'installation, Jabba le limite à la moitié de la place libre du disque de données ; menu ••• de la carte, « Réglages », pour changer. Plein, il efface les plus anciennes sauvegardes.",
    ),
    show: card("time-machine"),
  },
  {
    id: "antivirus",
    icon: "virus",
    title: t("L'antivirus"),
    intro: t(
      "Il analyse les dépôts des invités dans la minute et les nouveaux fichiers chaque heure. Déjà installé si le serveur a 4 Go de mémoire ou plus.",
    ),
    steps: [
      t("Sur sa carte, coche les disques à analyser en entier une fois par mois, la nuit, ou « Analyser maintenant »."),
      t("Un fichier infecté est mis à l'écart, jamais supprimé, et une alerte part."),
    ],
    tip: t("Il n'utilise jamais plus d'un demi-cœur du processeur : le serveur ne chauffe pas pendant une analyse."),
    show: card("antivirus"),
  },
];

const COMMON = [
  {
    id: "tool-access",
    icon: "users",
    title: t("Qui a accès à quel outil"),
    intro: t("Un outil peut être réservé à certains comptes."),
    steps: [
      t(
        "Menu ••• de la carte, « Accès » (super admin) : « Tous les comptes », ou « Seulement… » puis coche des statuts ou des comptes.",
      ),
      t(
        "Ceux qui n'y ont pas droit ne voient plus l'outil ; pour l'Atelier et la Vidéothèque, le serveur refuse aussi leurs données.",
      ),
      t("Le compte du serveur garde toujours l'accès."),
    ],
    tip: t(
      "Un outil à part (Immich, Jellyfin…) a ses propres comptes : c'est sa page de connexion qui le ferme vraiment.",
    ),
    show: { to: "outils", targets: ["#workbench-grid .tool .top-right", "#content .header"] },
  },
  {
    id: "tool-addresses",
    icon: "link",
    title: t("L'adresse de chaque outil"),
    intro: t(
      "Chaque outil qui a un compte reçoit son adresse à lui (https://immich.ton-réseau.ts.net) : les gestionnaires de mots de passe ne les confondent plus.",
    ),
    steps: [
      t("Elle est créée pendant l'installation de l'outil, avec la clé Tailscale donnée au script d'installation."),
      t(
        "Clé manquante ou expirée : Réglages, Internet, carte « Adresses des outils ». Ouvre la page des clés Tailscale, crée une clé, colle-la, puis « Créer les adresses ».",
      ),
      t("Une fois l'adresse créée, enregistre le mot de passe de l'outil à sa nouvelle adresse dans ton gestionnaire."),
    ],
    tip: t("Les machines d'outils retirés, hors ligne depuis une semaine, sont retirées de Tailscale toutes seules."),
    show: { to: "reglages?r=internet", targets: ["#content .subtabs"] },
  },
  {
    id: "tool-config",
    icon: "settings",
    title: t("Journaux, configuration, outil à toi"),
    intro: t("Pour regarder sous le capot d'un outil, sans risque de tout casser."),
    steps: [
      t("Menu ••• d'un outil, « Journaux » : les dernières lignes de ses conteneurs."),
      t(
        "« Configuration » : son fichier compose et son .env, mots de passe cachés. « Modifier » redemande ton mot de passe et garde une copie.",
      ),
      t("Si l'outil ne repart pas après une modification, Jabba remet l'ancienne configuration tout seul."),
      t(
        "« Un outil à toi », en bas d'« Ajouter un outil » : n'importe quelle appli Docker, avec les mêmes garde-fous.",
      ),
    ],
    tip: t("Refusé d'office : ce qui donnerait la main sur le serveur, ou le dossier d'un autre outil."),
    show: { to: "outils", targets: ["#workbench-grid .tool .top-right", "#content .header"] },
  },
  {
    id: "uninstall",
    icon: "trash",
    title: t("Désinstaller, réinstaller"),
    intro: t("Désinstaller arrête un outil sans rien effacer : fichiers, base et réglages restent sur le disque."),
    steps: [
      t("Menu ••• de la carte, « Désinstaller » : l'outil et son adresse s'arrêtent."),
      t("Le réajouter retrouve tout comme avant : mêmes comptes, mêmes mots de passe, mêmes fichiers, mêmes partages."),
      t(
        "Un outil d'une ancienne version que Jabba ne connaît plus : son « Désinstaller » le retire en entier, données comprises.",
      ),
    ],
    tip: t(
      "Pendant que Nextcloud est désinstallé, l'écran Fichiers ne répond plus ; les copies déjà sur tes appareils restent là.",
    ),
    show: { to: "outils", targets: ["#workbench-grid .tool .top-right", "#content .header"] },
  },
];

export const SERVER_TOOL_TOPICS = [...TOOLS, ...COMMON];
