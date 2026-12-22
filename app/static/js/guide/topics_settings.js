// Guide : la sécurité et les réglages du serveur (double vérification, codes, surveillance, onduleur, accès par
// le domaine, chiffrement, heures de travail, énergie, inviter, apparence). Même forme que topics.js.
//
// Sommaire :
//   partagé : SETTINGS_TOPICS
//   interne : SECURITY, SERVER_SETTINGS
import { t } from "../core/i18n.js";

const SECURITY = [
  {
    id: "two-factor",
    icon: "key",
    title: t("La double vérification"),
    intro: t("Après ton mot de passe, Jabba demande une deuxième preuve : un mot de passe volé ne suffit plus."),
    steps: [
      t("Réglages, Sécurité, carte « Double vérification »."),
      t(
        "Une clé d'accès (l'empreinte ou le visage de l'appareil), ou une appli d'authentification (codes à 6 chiffres).",
      ),
      t("Range les 10 codes de secours dans ton gestionnaire : chacun sert une fois, si tu n'as plus ton téléphone."),
    ],
    tip: t("Chaque admin active la sienne. Nextcloud a la sienne aussi, dans ses Paramètres personnels."),
    show: { to: "reglages?r=securite", targets: ["#double", "#content .subtabs"] },
  },
  {
    id: "my-codes",
    icon: "key",
    title: t("Mes codes : où est rangé chaque code"),
    intro: t(
      "Tous les codes autour du serveur, à quoi ils servent et où ils sont rangés. Jabba n'y affiche jamais un code.",
    ),
    steps: [
      t("Réglages, Sécurité, carte « Mes codes » (super admin)."),
      t("Trois groupes : à garder dans ton gestionnaire, gardés par Jabba, et à supprimer de ton gestionnaire."),
      t("« Fiche à imprimer » : remplis-la à la main et range-la chez toi, loin du serveur."),
    ],
    tip: t("La fiche papier sert le jour où tu n'as plus accès à ton gestionnaire de mots de passe."),
    show: { to: "reglages?r=securite", targets: ["#mes-codes", "#content .subtabs"] },
  },
  {
    id: "dead-man",
    icon: "bell",
    title: t("Être prévenu si le serveur se tait"),
    intro: t(
      "Les alertes partent du serveur : éteint, figé ou sans Internet, il ne peut rien dire. Un service extérieur gratuit s'en charge.",
    ),
    steps: [
      t("Crée un compte gratuit sur healthchecks.io, puis un contrôle : période 5 minutes, délai de grâce 15 minutes."),
      t("Copie son adresse de signal (Ping URL)."),
      t("Réglages, Alertes, « Si le serveur ne répond plus » : colle-la, puis enregistre et envoie un premier signal."),
    ],
    tip: t("Jabba envoie un signal de vie toutes les 5 minutes ; quand il se tait, c'est le service qui te prévient."),
    show: { to: "reglages?r=alertes", targets: ["#surveillance", "#content .subtabs"] },
  },
  {
    id: "encryption",
    icon: "lock",
    title: t("Chiffrer le disque de données"),
    intro: t(
      "Chiffré, le disque de données est illisible s'il est volé. Les disques externes, eux, restent lisibles partout.",
    ),
    steps: [
      t("Il faut une sauvegarde réussie de moins de 24 heures."),
      t(
        "Disques, « Chiffrement du disque de données », « Chiffrer… », avec une longue phrase rangée dans ton gestionnaire et sur papier.",
      ),
      t("Le chiffrement se fait sur place, environ une heure par 400 Go ; les outils s'arrêtent puis repartent."),
      t(
        "Après chaque redémarrage, l'Accueil affiche « Disque de données verrouillé » : tape ta phrase, les outils repartent.",
      ),
      t(
        "Serveur réinstallé : le script d'installation reconnaît le disque chiffré (miroir compris), le garde sans rien effacer et propose de l'ouvrir tout de suite ; sinon, Jabba te demande la phrase à l'Accueil.",
      ),
    ],
    tip: t(
      "Phrase perdue, données perdues : seule la sauvegarde reste. Le disque système ne se chiffre qu'en réinstallant Debian.",
    ),
    show: { to: "disques", targets: ["#content .header"] },
  },
];

const SERVER_SETTINGS = [
  {
    id: "domain",
    icon: "world",
    title: t("Nextcloud par ton nom de domaine"),
    intro: t(
      "Pour ouvrir Nextcloud sur Internet à l'adresse cloud.ton-domaine (des liens à partager, des proches sans Tailscale). Jabba, lui, reste privé.",
    ),
    steps: [
      t(
        "Une adresse IPv4 à toi : chez certains fournisseurs, elle se demande dans l'espace abonné (adresse fixe), puis on redémarre la box.",
      ),
      t("Dans la box : redirige le port TCP 443 vers le port 8443 du serveur."),
      t("Chez ton registraire : une entrée DNS de type A, sous-domaine « cloud », vers ton adresse IPv4."),
      t(
        "Réglages, Internet, « Accès par le domaine » : tape ton domaine et active. La liste de vérification se coche toute seule.",
      ),
    ],
    tip: t(
      "Pour que Jabba tienne l'entrée DNS à jour, donne-lui un jeton limité à la zone DNS (Cloudflare) ou une clé OVH à droits limités. Il ne touche qu'à l'entrée « cloud ».",
    ),
    show: { to: "reglages?r=internet", targets: ["#domain-card", "#content .subtabs"] },
  },
  {
    id: "ups",
    icon: "power",
    title: t("L'onduleur"),
    intro: t(
      "Branché en USB, l'onduleur est reconnu tout seul. À une coupure de courant, le serveur s'éteint proprement et se rallume au retour.",
    ),
    steps: [
      t("Système, ligne Courant : « Sur secteur · onduleur 100 % »."),
      t(
        "À la coupure, une alerte ; sous 15 %, le serveur s'éteint proprement, puis l'onduleur le rallume au retour du courant.",
      ),
      t("Essai conseillé une fois : débranche l'onduleur du mur et attends."),
    ],
    tip: t("Un portable a déjà sa batterie ; un mini-PC ou un PC fixe a besoin de l'onduleur."),
    show: { to: "systeme", targets: ["#content .header"] },
  },
  {
    id: "work-hours",
    icon: "history",
    title: t("Heures de travail et énergie"),
    intro: t(
      "Les tâches gourmandes (antivirus complet, relecture des films, analyse des photos) attendent tes heures creuses. Sans réglage : la nuit, de 2 h à 6 h.",
    ),
    steps: [
      t("Réglages, Serveur, « Heures de travail » : une ou plusieurs plages."),
      t("La sauvegarde qui tombe en dehors part au début de la plus longue plage."),
      t("Système, Énergie : ce que consomme le processeur, et les économies que Jabba pose seul à chaque démarrage."),
    ],
    tip: t(
      "Un souci matériel avec les économies ? Sur le serveur : sudo mkdir -p /etc/jabba && sudo touch /etc/jabba/sans-economies, puis redémarre.",
    ),
    show: { to: "reglages?r=serveur", targets: ["#content .subtabs"] },
  },
  {
    id: "invite-admin",
    icon: "users",
    title: t("Inviter un admin"),
    intro: t(
      "Un message à envoyer, avec deux liens : l'accès au serveur par Tailscale, puis la création de son compte Jabba.",
    ),
    steps: [
      t("Comptes, « Admins de Jabba », onglet Admins, « Inviter quelqu'un »."),
      t(
        "Le premier lien partage seulement ce serveur dans Tailscale ; la personne garde son compte gratuit et ne voit pas tes autres appareils.",
      ),
      t(
        "Le second lui fait créer elle-même son compte et son mot de passe. Un lien par personne, valable 7 jours, une seule fois.",
      ),
    ],
    tip: t(
      "Il faut la clé Tailscale (Réglages, Internet). Sans elle, partage le serveur à la main dans la console Tailscale.",
    ),
    show: { to: "utilisateurs", targets: ["#invite"] },
  },
  {
    id: "appearance",
    icon: "sparkles",
    title: t("L'apparence"),
    intro: t("Trois styles, chacun en clair et en sombre, réglés pour chaque appareil."),
    steps: [
      t("Réglages, Moi, carte « Apparence »."),
      t("Cube (vert d'eau), Salle des machines (sombre et chaud) ou Atelier clair (papier et encre)."),
      t("« Comme l'appareil » suit le mode clair ou sombre de l'appareil."),
    ],
    show: { to: "reglages?r=moi", targets: ["#appearance", "#content .subtabs"] },
  },
];

export const SETTINGS_TOPICS = [...SECURITY, ...SERVER_SETTINGS];
