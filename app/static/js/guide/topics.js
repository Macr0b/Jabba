// Guide : les catégories et leurs fiches. Une fiche = à quoi ça sert (intro), les étapes, un « bon à savoir »,
// et ce que « Me montrer » désigne (show : l'écran à ouvrir et les éléments à faire clignoter, le premier visible).
// tool : la fiche parle d'un outil à ajouter (elle le dit, avec un lien, tant qu'il n'est pas là).
// Les fiches des outils sont dans topics_tools.js, le dépannage dans topics_trouble.js.
//
// Sommaire :
//   partagé : GUIDE_CATEGORIES, PAGE_TOPIC, topicOrder, findTopic
//   interne : START, FILES, SERVER
import { t } from "../core/i18n.js";
import { SERVER_TOOL_TOPICS } from "./topics_server_tools.js";
import { SETTINGS_TOPICS } from "./topics_settings.js";
import { TOOL_TOPICS } from "./topics_tools.js";
import { TROUBLE_TOPICS } from "./topics_trouble.js";

const START = [
  {
    id: "jabba",
    icon: "server",
    title: t("Jabba en bref"),
    intro: t(
      "Jabba fait de ton serveur maison un seul endroit pour tes fichiers, tes photos, tes papiers et les outils de la maison. Tout reste chez toi : pas d'abonnement, rien de confié à un service extérieur.",
    ),
    steps: [
      t("Accueil : l'état du serveur d'un coup d'œil, tes outils et ton accès rapide."),
      t("Fichiers : tout ce qui est rangé sur le serveur et sur les disques branchés."),
      t("Mes outils : ceux que tu as ajoutés (Papiers, Photos, Atelier…), juste sous Fichiers."),
      t("Serveur : l'Établi, les disques, les comptes, les invités, Système et Réglages."),
    ],
    tip: t(
      "Depuis dehors, Jabba passe par Tailscale : une liaison chiffrée entre tes appareils et le serveur, sans rien ouvrir sur ta box.",
    ),
    show: { to: "accueil", targets: ["#content .header"] },
  },
  {
    id: "menu",
    icon: "map",
    title: t("Se repérer dans le menu"),
    intro: t("Le menu montre d'abord ce que tu utilises tous les jours ; le serveur vient après."),
    steps: [
      t("Sur ordinateur, le menu est à gauche : Accueil, Fichiers, tes outils, puis la partie Serveur."),
      t("Sur téléphone, quatre onglets en bas : Accueil, Fichiers, ton premier outil, et Plus pour tout le reste."),
      t(
        "Pour changer l'ordre, glisse un outil dans le menu ou une tuile de l'Accueil (au doigt : appui long, puis glisse). « Ranger » masque ce que tu ne veux pas voir.",
      ),
    ],
    tip: t(
      "Dans un écran intérieur (une fiche, un document), la barre du haut ‹ ramène là où tu étais, et › repart en avant. Le Guide est toujours en bas du menu ; sur téléphone, dans Plus.",
    ),
    show: { targets: ["#nav-tools", "nav.tabs"] },
  },
  {
    id: "search",
    icon: "search",
    title: t("Chercher partout"),
    intro: t(
      "Une seule barre pour trouver un écran, un réglage, une fiche du Guide, un papier, un article de l'atelier, un film ou un fichier.",
    ),
    steps: [
      t("Sur ordinateur : ⌘K (Mac) ou Ctrl K, ou « Rechercher » en haut du menu."),
      t("Sur téléphone : Plus, « Chercher partout »."),
      t("Tape quelques lettres, sans te soucier des accents ; ↑ ↓ pour choisir, Entrée pour ouvrir."),
    ],
    tip: t("Chaque outil ne répond que pour ce que ton compte a le droit de voir."),
    show: { targets: [".nav-search", "nav.tabs"] },
  },
  {
    id: "app",
    icon: "device-mobile",
    title: t("Mettre Jabba sur ton téléphone"),
    intro: t(
      "Installée sur l'écran d'accueil, Jabba s'ouvre comme une appli, en plein écran, et peut t'envoyer des alertes.",
    ),
    steps: [
      t("Ouvre l'adresse de Jabba dans le navigateur du téléphone (Tailscale allumé)."),
      t("Selon le téléphone : « Partager » puis « Sur l'écran d'accueil », ou le menu ⋮ puis « Installer l'appli »."),
      t("Ouvre ensuite Jabba depuis sa nouvelle icône, et connecte-toi une fois."),
    ],
    tip: t(
      "Un outil peut aussi avoir sa propre icône (Papiers, Photos…) : menu ••• de sa carte dans l'Établi, « Installer sur cet appareil ».",
    ),
    show: { to: "outils", targets: [".tool .top-right"] },
  },
  {
    id: "alerts",
    icon: "bell",
    title: t("Recevoir les alertes"),
    intro: t(
      "Jabba te prévient quand quelque chose demande ton attention : un disque qui faiblit, une sauvegarde ratée, un compte plein, un prêt qui traîne, une page qui change.",
    ),
    steps: [
      t("Réglages, rubrique Alertes : active les alertes sur cet appareil."),
      t("Choisis les types d'alertes que tu veux recevoir, avec leurs interrupteurs."),
      t(
        "« Résumé de la semaine », à cocher : le lundi matin, un seul message dit ce que Jabba a fait tout seul, les alertes de la semaine, la place libre et ce qui attend.",
      ),
      t("Sur téléphone, l'appli doit être installée sur l'écran d'accueil (fiche « Mettre Jabba sur ton téléphone »)."),
    ],
    tip: t("Rien n'arrive ? Vérifie les notifications de Jabba dans les réglages de l'appareil."),
    show: { to: "reglages?r=alertes", targets: ["#content .subtabs"] },
  },
];

const FILES = [
  {
    id: "files",
    icon: "folder",
    title: t("Envoyer et ranger des fichiers"),
    intro: t("Fichiers montre tout ce qui est sur le serveur et sur les disques branchés, comme sur un ordinateur."),
    steps: [
      t("« Envoyer des fichiers », ou glisse-les directement sur la fenêtre."),
      t("« Nouveau dossier » pour ranger ; le bouton ••• d'un fichier pour le renommer, le déplacer, le partager."),
      t("Coche plusieurs fichiers pour agir sur tous d'un coup."),
      t("Grille ou Liste, et le tri, en haut de la liste."),
    ],
    tip: t("Sur téléphone, « Autres actions » regroupe le reste : un dossier entier, tes appareils, la corbeille."),
    show: { to: "fichiers", targets: ["#upload", "#content .files-locations", "#content .header"] },
  },
  {
    id: "share",
    icon: "share",
    title: t("Partager un dossier avec quelqu'un"),
    intro: t("Donne accès à un dossier précis, sans montrer le reste."),
    steps: [
      t("La personne a besoin d'un compte Nextcloud (Comptes) : elle verra le dossier dans son Nextcloud."),
      t("Fichiers, bouton ••• à droite du dossier, « Partager avec… »."),
      t("Choisis qui (un rang, « Tous les membres » ou un groupe), puis « Voir seulement » ou « Voir et modifier »."),
      t("Pour retirer l'accès : Comptes, « Dossiers partagés », Arrêter. Les fichiers ne bougent pas."),
    ],
    tip: t(
      "Ça marche aussi pour un dossier d'un disque : la personne ne voit que ce dossier, jamais le reste du disque.",
    ),
    show: { to: "fichiers", targets: ["#content .btn-menu"] },
  },
  {
    id: "devices",
    icon: "device-desktop",
    title: t("Tes fichiers sur tes appareils"),
    intro: t("Retrouve tes dossiers du serveur dans l'ordinateur ou le téléphone, comme un dossier de plus."),
    steps: [
      t("Fichiers, « Autres actions », « Sur mes appareils »."),
      t("Les étapes s'adaptent à l'appareil sur lequel tu es ; l'adresse à copier est celle de ton serveur."),
      t("Il faut Nextcloud, dans l'Établi : c'est lui qui envoie les fichiers à tes appareils."),
    ],
    tip: t("Chaque compte a son espace ; Jabba te prévient quand il est presque plein."),
    show: { to: "connecter", targets: ["#content .card"] },
  },
  {
    id: "trash",
    icon: "trash",
    title: t("Favoris et corbeille"),
    intro: t("Les dossiers où tu vas souvent à un clic, et un filet si tu supprimes trop vite."),
    steps: [
      t("« ☆ Favori » en haut d'un dossier l'ajoute à tes Favoris (sur téléphone, dans « Autres actions »)."),
      t("Ce que tu supprimes va dans la Corbeille, gardé quelques jours puis effacé tout seul."),
      t("Dans la Corbeille, le bouton ••• d'un élément le remet à sa place."),
    ],
    tip: t("Favoris et Corbeille sont aussi dans Plus, sur téléphone."),
    show: { to: "corbeille", targets: ["#content .header"] },
  },
  {
    id: "backups",
    icon: "history",
    title: t("Sauvegardes : retrouver un fichier"),
    intro: t(
      "Chaque nuit, une copie chiffrée de tes dossiers et des réglages part sur le disque choisi. Seules les nouveautés prennent de la place.",
    ),
    steps: [
      t("Système, Sauvegardes : « Mettre en route » et choisis le disque, une fois."),
      t("Range la phrase de passe ailleurs que sur le serveur : sans elle, la sauvegarde est illisible."),
      t("Un fichier perdu : « Retrouver un fichier », choisis la date, puis « Récupérer »."),
    ],
    tip: t(
      "On garde 7 jours, 4 semaines et 6 mois ; un fichier récupéré revient dans « Mes dossiers › Restaurations », sans rien écraser. Chaque mois, Jabba fait seul un exercice de restauration et t'alerte s'il rate.",
    ),
    show: { to: "sauvegardes", targets: ["#content .header"] },
  },
];

const SERVER = [
  {
    id: "workbench",
    icon: "tools",
    title: t("L'Établi : ajouter et mettre en pause"),
    intro: t(
      "L'Établi rassemble les outils du serveur : ceux de Jabba et ceux qui tournent à côté (Nextcloud, Immich…).",
    ),
    steps: [
      t("« Ajouter un outil » : rangés par usage, avec ce que chacun prend en mémoire."),
      t("Le curseur d'une carte met l'outil en pause : il ne consomme plus rien et garde tout."),
      t("L'étoile le met en tête du menu ; le bouton ••• donne l'aide, les infos et la suppression."),
      t(
        "Les outils se mettent à jour tout seuls, trois jours après la sortie d'une version (le temps qu'un problème soit repéré), aux heures de travail ; si elle ne repart pas, Jabba remet l'ancienne. Pour garder la main sur un outil : ••• › Réglages ; pour tous : Réglages › Serveur.",
      ),
    ],
    tip: t("La barre en haut montre la mémoire du serveur : ce que prennent les outils, et ce qui reste."),
    show: { to: "outils", targets: [".workbench-memory", "#content .header"] },
  },
  {
    id: "disks",
    icon: "database",
    title: t("Brancher un disque"),
    intro: t(
      "Un disque USB branché sur le serveur apparaît dans Fichiers, pour toi et pour ceux à qui tu le partages.",
    ),
    steps: [
      t("Branche le disque, attends quelques secondes : il apparaît dans Disques."),
      t("« Utiliser ce disque » l'ajoute ; « Éjecter » avant de le débrancher."),
      t("« Santé des disques » lit chaque jour l'usure et la chaleur, et t'alerte avant une panne."),
      t("« Bilan sur 30 jours » : les heures de veille par jour, qui réveille le disque le plus, et ses habitudes."),
      t(
        "Formats lisibles : exFAT, FAT, NTFS, ext4. « Écriture autorisée » et « Oublier » demandent le mot de passe du serveur ; « Éjecter » est toujours libre.",
      ),
    ],
    tip: t(
      "Un disque au repos se met en veille, et Jabba vérifie qu'il dort vraiment. « Qui réveille ce disque ? » dit quel programme l'a réveillé, à la seconde près.",
    ),
    show: { to: "disques", targets: ["#disk-health", "#refresh"] },
  },
  {
    id: "mirror",
    icon: "database",
    title: t("Le miroir des disques"),
    intro: t(
      "Avec deux disques identiques dans le serveur, chaque fichier est écrit sur les deux : si l'un lâche, rien n'est perdu et le serveur continue.",
    ),
    steps: [
      t("Le miroir se crée à l'installation : le script le propose dès qu'il voit deux disques identiques."),
      t("Disques › Miroir dit si tout va bien. Une alerte arrive si un disque manque ou faiblit."),
      t(
        "Remplacer un disque : « Retirer » (il est déjà retiré s'il a lâché), sors-le de sa baie, pose le neuf, puis « Ajouter au miroir ». Le serveur recopie tout dessus en fond, pendant que tu t'en sers.",
      ),
      t(
        "Chaque mois, Jabba relit les deux disques pour trouver tôt un secteur illisible, pendant les heures de travail ; il reprend où il s'était arrêté.",
      ),
      t(
        "Sur un NAS à voyants (série DX/DXP), chaque baie dit l'état de son disque, et « Repérer » fait clignoter celle d'un disque pour le trouver.",
      ),
    ],
    tip: t(
      "Le miroir protège d'une panne de disque, pas d'une erreur : un fichier effacé l'est sur les deux disques. La sauvegarde reste indispensable.",
    ),
    show: { to: "disques", targets: ["#mirror-card"] },
  },
  {
    id: "mirror-raid6",
    icon: "database",
    title: t("Ajouter des disques au miroir"),
    intro: t(
      "Un NAS à quatre baies : avec deux disques de plus, le miroir passe en RAID 6. Deux disques peuvent lâcher en même temps sans rien perdre, et la place utile double.",
    ),
    steps: [
      t("Pose deux disques au moins aussi grands que ceux du miroir dans les baies libres."),
      t(
        "Disques › Miroir propose « Passer en RAID 6 » : les deux disques neufs sont vidés, le miroir garde tout son contenu.",
      ),
      t(
        "La transformation dure des heures (environ une journée pour des disques de 4 To). Le serveur reste utilisable ; une coupure de courant ne l'arrête pas.",
      ),
      t(
        "À la fin, une alerte arrive et le disque de données prend la place en plus. S'il est chiffré, elle arrive à son prochain déverrouillage.",
      ),
    ],
    tip: t(
      "Pas de RAID 5 : sur de gros disques, sa reconstruction dure longtemps, et une seconde panne pendant ce temps perd tout. Le RAID 6 ne remplace pas la sauvegarde.",
    ),
    show: { to: "disques", targets: ["#mirror-card"] },
  },
  {
    id: "my-servers",
    icon: "server",
    title: t("Plusieurs serveurs"),
    intro: t("Un serveur à la maison, un autre au fablab : passe de l'un à l'autre depuis le menu, sous « Jabba »."),
    steps: [
      t(
        "Réglages › Serveur › Mes serveurs : « Chercher mes serveurs » trouve les autres Jabba de ton réseau Tailscale (y compris ceux qu'on t'a partagés).",
      ),
      t("Donne une couleur à chaque serveur : elle s'affiche à côté de son nom, pour toujours savoir où tu es."),
      t(
        "Chaque serveur garde ses comptes, ses outils et ses données : la connexion se fait chez lui, rien ne passe de l'un à l'autre.",
      ),
    ],
    tip: t(
      "Sur téléphone, installe chaque serveur comme une appli (« Installer sur cet appareil ») : une icône par serveur, chacune ouvre le sien directement.",
    ),
    show: { to: "reglages?r=serveur", targets: ["#mes-serveurs"] },
  },
  {
    id: "accounts",
    icon: "users",
    title: t("Comptes et rangs"),
    intro: t("Chaque personne de la maison a son compte Nextcloud, son espace et ses dossiers."),
    steps: [
      t("Comptes : « Ajouter un compte », ou valide les demandes d'inscription."),
      t("Les rangs (et les groupes) servent à partager un dossier avec plusieurs personnes d'un coup."),
      t("L'espace donné à chaque compte se règle dans la partie Réglages de Comptes."),
    ],
    tip: t("Les admins de Jabba (ceux qui règlent le serveur) sont à part, dans « Admins de Jabba »."),
    show: { to: "nuage", targets: ["#cloud-add", "#cloud-route"] },
  },
  {
    id: "guests",
    icon: "wifi",
    title: t("Recevoir des invités"),
    intro: t(
      "Les personnes sur ton Wi-Fi voient une page à elles, sans compte ni appli : des dossiers partagés, des outils.",
    ),
    steps: [
      t("Invités : ouvre l'accès avec l'interrupteur."),
      t("Donne le code à 4 chiffres, ou « Imprimer » le QR code à poser dans l'entrée."),
      t("« Partager un dossier » choisit ce qu'ils voient ; « Nouveau code » ferme l'accès à l'ancien."),
    ],
    tip: t("L'invité doit être sur le même Wi-Fi que le serveur, sans VPN."),
    show: { to: "invites", targets: ["#active-switch"] },
  },
  {
    id: "system",
    icon: "settings",
    title: t("Système et mises à jour"),
    intro: t("Système montre la santé du serveur, ses mesures en direct et les mises à jour."),
    steps: [
      t("Une nouvelle version de Jabba : « Installer la … », l'appli redémarre en deux minutes."),
      t("Le Journal raconte ce qui s'est passé : connexions, outils, disques."),
      t("Réglages regroupe le reste, par rubrique : Moi, Sécurité, Alertes, Serveur, Internet."),
    ],
    tip: t("Chaque version est signée : Jabba refuse une mise à jour qui ne vient pas de toi."),
    show: { to: "systeme", targets: ["#system-measures", "#content .header"] },
  },
  {
    id: "move",
    icon: "server",
    title: t("Changer d'ordinateur"),
    intro: t(
      "Passer le serveur sur une autre machine sans rien perdre : comptes, outils, Nextcloud et ses fichiers, réglages de Jabba.",
    ),
    steps: [
      t(
        "Réglages, Serveur, « Déménager vers un nouvel ordinateur » : choisis le disque de données (que tu mettras dans le nouvel ordinateur) ou un disque USB qui a la place pour tout.",
      ),
      t(
        "« Préparer le déménagement » : les outils s'arrêtent, puis la copie se fait (de quelques minutes à quelques heures).",
      ),
      t("Copie prête : « Éteindre l'ancien serveur ». Il libère ses noms dans Tailscale, que le nouveau reprendra."),
      t(
        "Sur le nouvel ordinateur, suis la méthode d'installation avec le même nom de serveur et le même compte ; le script trouve le déménagement et propose de le reprendre.",
      ),
      t("Dans la box, donne au nouvel ordinateur l'adresse réservée de l'ancien."),
    ],
    tip: t(
      "« Annuler » relance les outils et efface la copie. Si la reprise coince, rallume l'ancien serveur : ses données n'ont pas bougé.",
    ),
    show: { to: "reglages?r=serveur", targets: ["#content .subtabs"] },
  },
];

export const GUIDE_CATEGORIES = [
  { id: "start", icon: "rocket", title: t("Bien démarrer"), topics: START },
  { id: "files", icon: "folder", title: t("Fichiers"), topics: FILES },
  { id: "tools", icon: "sparkles", title: t("Mes outils"), topics: TOOL_TOPICS },
  { id: "server-tools", icon: "tools", title: t("Outils du serveur"), topics: SERVER_TOOL_TOPICS },
  { id: "server", icon: "server", title: t("Serveur"), topics: SERVER },
  { id: "settings", icon: "key", title: t("Sécurité et réglages"), topics: SETTINGS_TOPICS },
  { id: "trouble", icon: "lifebuoy", title: t("Dépannage"), topics: TROUBLE_TOPICS },
];

// L'écran → sa fiche (le bouton « ? » de son en-tête).
export const PAGE_TOPIC = {
  accueil: "jabba",
  fichiers: "files",
  connecter: "devices",
  corbeille: "trash",
  favoris: "trash",
  sauvegardes: "backups",
  outils: "workbench",
  disques: "disks",
  nuage: "accounts",
  invites: "guests",
  systeme: "system",
  utilisateurs: "invite-admin",
  reglages: "alerts",
  papiers: "papers",
  photos: "photos",
  trier: "photos-sort",
  menage: "photos-cleanup",
  imprimer: "photos-print",
  atelier: "workshop",
  courses: "shopping",
  taches: "chores",
  veille: "page-watch",
  videotheque: "videos",
};

/** Toutes les fiches, dans l'ordre de lecture (pour « Suivant »). */
export function topicOrder() {
  return GUIDE_CATEGORIES.flatMap((category) => category.topics.map((topic) => ({ ...topic, category })));
}

export function findTopic(id) {
  return topicOrder().find((topic) => topic.id === id) || null;
}
