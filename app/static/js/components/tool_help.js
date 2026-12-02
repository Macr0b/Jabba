// Aide et informations d'un outil de l'Établi, affichées dans sa carte (menu « ••• »).
//
// Sommaire :
//   partagé : helpHtml, infoHtml, canUninstall, uninstallUrl
import { escapeHtml } from "../core/dom.js";
import { formatBytes } from "../core/format.js";
import { t } from "../core/i18n.js";

const HELP = {
  jellyfin: [
    t(
      "Tes films et séries sur la télé : Jellyfin a de vraies applis pour Apple TV, Android TV, les télés Samsung et LG, et Chromecast. Sur le Mac, l'iPhone et l'iPad, la Vidéothèque de Jabba fait la même chose sans rien installer. Les disques ajoutés à Jabba apparaissent dans le dossier /disques.",
    ),
    "https://jellyfin.org/docs/",
  ],
  nextcloud: [
    t(
      "Tes fichiers, ton agenda et tes contacts, synchronisés sur le Mac et l'iPhone (applis Nextcloud). Les comptes se gèrent dans Comptes.",
    ),
    "https://docs.nextcloud.com/",
  ],
  antivirus: [
    t(
      "ClamAV analyse les dépôts des invités, les nouveaux fichiers et les disques cochés. Un fichier infecté est mis à l'écart, jamais supprimé.",
    ),
    "https://docs.clamav.net/",
  ],
  vaultwarden: [
    t(
      "Tes mots de passe, dans les applis Bitwarden (Mac, iPhone, navigateur) : à l'ouverture, choisis « auto-hébergé » et donne l'adresse du bouton Ouvrir. Joignable seulement par Tailscale.",
    ),
    "https://github.com/dani-garcia/vaultwarden/wiki",
  ],
  immich: [
    t(
      "Tes photos et vidéos : installe l'appli Immich sur l'iPhone, donne l'adresse du bouton Ouvrir et active la sauvegarde automatique. Les photos vont dans Photos-Immich sur le disque de données.",
    ),
    "https://docs.immich.app/",
  ],
  "time-machine": [
    t(
      "Les sauvegardes Time Machine des Mac, par le réseau : sur le Mac, Réglages Système → Général → Time Machine → Ajouter un disque de sauvegarde → TimeMachine.",
    ),
    "",
  ],
  "adguard-home": [
    t(
      "Bloque publicités et traqueurs, seulement pour les appareils que tu choisis : menu … → Appareils, un interrupteur par appareil. Un nouvel appareil passe sans filtre. Pour qu'un appareil apparaisse, il doit utiliser le serveur comme DNS : dans la box (Freebox OS : Paramètres → DHCP) pour toute la maison, ou dans les réglages Wi-Fi de l'appareil. La page d'AdGuard (compte « admin ») montre le détail de ce qui est bloqué.",
    ),
    "https://github.com/AdguardTeam/AdGuardHome/wiki",
  ],
  veille: [
    t(
      "Colle l'adresse d'une page (une annonce, les nouveautés d'un logiciel, la notice d'une machine) : Jabba la relit à ton rythme et te prévient quand elle change, en te montrant ce qui a été ajouté et retiré. Tu peux ne surveiller qu'un morceau de la page, ignorer des lignes (date du jour, compteur) et n'être prévenu que si certains mots apparaissent. Ou choisis « Si le site répond » : une alerte quand il tombe, une autre quand il revient. Pour le prix et le stock des fournisseurs de l'atelier, la Mémoire d'atelier les suit déjà. Limite : une page qui ne se remplit qu'avec JavaScript (certaines boutiques) peut paraître vide ; vise alors une autre page du site ou « Si le site répond ».",
    ),
    "",
  ],
  videotheque: [
    t(
      "Tes films et séries en affiches, avec leur résumé pris sur Wikipédia, « Continuer à regarder », la reprise là où tu t'étais arrêté et « vu / pas vu », pour chaque compte. Choisis les dossiers des films et des séries ; la lecture passe par le lecteur de Jabba, qui lit tous les formats. Pour regarder sur une télé, Jellyfin reste là, avec ses applis.",
    ),
    "",
  ],
  papiers: [
    t(
      "Tes documents (factures, contrats, notices, fiches de paie) lus, rangés et retrouvés par n'importe quel mot, même dans un scan. Dépose un PDF ou une photo, ou pose-le dans le dossier « À classer » (depuis le scanner, Nextcloud ou Fichiers) : Jabba lit son texte, devine sa date, son expéditeur, son type et ses étiquettes, et le range par année. Il arrive « À vérifier » jusqu'à ce que tu le relises. Aussi : scanner au téléphone (capture automatique, mode carte recto-verso), « Ranger dans… » un dossier à toi (créé sur le moment), PDF cherchable, PDF léger ou images JPEG, courriels, règles, champs à toi, vues, modification en lot, fusionner, découper, tourner, rangement par modèle, page intercalaire pour scanner une pile, et « Tout exporter ». Formats lus : PDF et images (JPEG, PNG, TIFF) ; un document Word ou LibreOffice s'enregistre d'abord en PDF.",
    ),
    "",
  ],
  taches: [
    t(
      "Ce qui revient à la maison et à l'atelier (ménage, arrosage, entretien), rangé par pièce. Une jauge par tâche se remplit du vert au rouge jusqu'au jour prévu ; « Fait » d'un toucher la vide et note qui l'a fait. Une tâche revient N jours après la dernière fois, ou à date fixe ; elle peut être pour quelqu'un, pour un compte, ou à tour de rôle. Pause pour les tâches de saison, et une alerte chaque matin pour ce qui est à faire.",
    ),
    "",
  ],
  courses: [
    t(
      "La liste de courses de la maison, partagée entre les comptes et rangée par magasin. Tape plusieurs articles d'un coup (« lait, œufs, pain »), touche une ligne pour la barrer, retrouve tes habituels et tes récents d'un toucher. Ce qui passe sous son seuil dans le stock de la Mémoire d'atelier arrive tout seul, avec le lien et le prix du fournisseur ; « Acheté » remet la quantité dans le stock.",
    ),
    "",
  ],
  atelier: [
    t(
      "Le carnet de chaque machine (journal des interventions et des pannes, réglages, rappels d'entretien, dossier des manuels), Mes outils (chaque outil, son état, prêté ou pas), le stock rangé par pôles et ateliers (Laser, CNC, Impression 3D, Couture, Bois, Métal…) et par emplacements (pièce, meuble, bac), avec numéro d'inventaire, fournisseurs, garantie, photos et documents, et une alerte quand il faut racheter, les prêts, et une étiquette à QR code par machine, article ou emplacement.",
    ),
    "",
  ],
};

/** Les outils qu'on peut désinstaller depuis l'Établi, et comment. Jellyfin aussi, même installé
 * à la main : ses réglages restent dans son dossier, les films ne bougent pas. */
const UNINSTALL = {
  jellyfin: "/api/workbench/jellyfin/remove",
  antivirus: "/api/antivirus/remove",
  vaultwarden: "/api/workbench/vaultwarden/remove",
  immich: "/api/workbench/immich/remove",
  "time-machine": "/api/workbench/time-machine/remove",
  "adguard-home": "/api/workbench/adguard-home/remove",
  atelier: "/api/workbench/atelier/remove",
  courses: "/api/workbench/courses/remove",
  veille: "/api/workbench/veille/remove",
  taches: "/api/workbench/taches/remove",
  papiers: "/api/workbench/papiers/remove",
  videotheque: "/api/workbench/videotheque/remove",
};

export const canUninstall = (id) => id in UNINSTALL;
export const uninstallUrl = (id) => UNINSTALL[id];

export function helpHtml(id) {
  const [text, link] = HELP[id] || [t("Pas d'aide écrite pour cet outil."), ""];
  return `<p>${escapeHtml(text)}</p>${link ? t`<p><a href="${escapeHtml(link)}" target="_blank" rel="noopener">Documentation de l'outil ↗</a></p>` : ""}`;
}

/** Ce qu'on sait de l'outil : état, version, mémoire, dossier, conteneurs. */
export function infoHtml(item, version, usage) {
  const lines = [
    [t("État"), item.state || t("pas installé")],
    [t("Version"), version || "—"],
    [t("Mémoire"), usage ? formatBytes(usage.memory) : item.memory ? t`environ ${formatBytes(item.memory)}` : "—"],
    [t("Dossier"), item.folder || "—"],
    [
      t("Conteneurs"),
      (item.containers || []).map((container) => `${container.name} (${container.state})`).join(", ") || "—",
    ],
  ];
  return `<dl class="tool-info">${lines.map(([label, value]) => `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd>`).join("")}</dl>`;
}
