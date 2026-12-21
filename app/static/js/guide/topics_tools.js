// Guide : les fiches des outils de Jabba (Papiers, Photos, Atelier…). Même forme que topics.js ; tool : l'outil
// à ajouter dans l'Établi pour s'en servir (la fiche le dit, avec un lien, tant qu'il n'est pas là).
//
// Sommaire :
//   partagé : TOOL_TOPICS
//   interne : PAPERS, PHOTOS, HOUSE
import { t } from "../core/i18n.js";

const PAPERS = [
  {
    id: "papers",
    icon: "file-text",
    tool: "papiers",
    title: t("Papiers : ranger et retrouver"),
    intro: t(
      "Dépose une facture, un contrat ou une notice : Jabba le lit, le date, le range, et tu le retrouves par n'importe quel mot.",
    ),
    steps: [
      t("Glisse des PDF ou des photos sur l'écran Papiers, ou « Déposer des papiers »."),
      t("Jabba propose un nom, une date et un dossier ; « À vérifier » liste ce qu'il te demande de confirmer."),
      t("Cherche avec un mot du document : un nom, un numéro, une année."),
    ],
    tip: t(
      "Réglages (sous les onglets) : expéditeurs, types et étiquettes, champs à toi (échéance avec rappel), règles « quand le texte contient… », boîtes courriel dont les pièces jointes entrent seules, et « Tout exporter ». Tout fichier posé dans « À classer » entre aussi tout seul.",
    ),
    show: { to: "papiers", targets: ["#papers-search"] },
  },
  {
    id: "scan",
    icon: "camera",
    tool: "papiers",
    title: t("Numériser avec le téléphone"),
    intro: t("Le téléphone devient un scanner : une feuille photographiée devient un PDF propre, rangé dans Papiers."),
    steps: [
      t("Papiers, « Numériser »."),
      t(
        "Pose la feuille sur un fond plus sombre, bien éclairée, et prends-la en photo (ou laisse la capture automatique).",
      ),
      t("Ajuste les coins si besoin ; la gomme efface une tache ou un doigt."),
      t("Ajoute les pages suivantes, puis enregistre : le PDF arrive dans Papiers."),
    ],
    tip: t("Les pages se remettent dans l'ordre en les glissant, et se tournent d'un quart de tour."),
    show: { to: "papiers", targets: ['#content a[href="#/papiers?numeriser"]'] },
  },
  {
    id: "sign",
    icon: "signature",
    tool: "papiers",
    title: t("Remplir et signer un document"),
    intro: t("Signe un PDF sans l'imprimer : ta signature, ou tes initiales sur chaque page."),
    steps: [
      t("Ouvre le document dans Papiers, puis « Remplir et signer »."),
      t(
        "« Signer dans les cases » pose ta signature où elle est demandée ; « Parapher toutes les pages » ajoute tes initiales.",
      ),
      t("« Enregistrer une copie signée » : l'original ne bouge pas."),
    ],
    tip: t("Ta signature se dessine une fois, au doigt ou à la souris : Réglages, rubrique Moi."),
    show: { to: "papiers", targets: ["#papers-page"] },
  },
  {
    id: "expenses",
    icon: "receipt",
    tool: "papiers",
    title: t("Notes de frais"),
    intro: t("Rassemble tes factures dans une fiche prête à envoyer, avec le total et ta signature."),
    steps: [
      t(
        "Papiers, onglet Notes de frais : remplis une fois tes réglages (« Lire ma carte d'identité » le fait pour toi).",
      ),
      t("Dépose une facture, ou « Choisir dans Papiers… » : Jabba remplit la ligne, tu vérifies les montants."),
      t("« Générer la fiche » : un PDF avec les factures à la suite, rangé dans Papiers."),
    ],
    tip: t("La carte lue est rangée dans Papiers ; vérifie toujours ce qui a été lu avant d'enregistrer."),
    show: { to: "papiers?onglet=frais", targets: ["#expense-pick", "#expenses-page"] },
  },
  {
    id: "mileage",
    icon: "car",
    tool: "papiers",
    title: t("Frais kilométriques"),
    intro: t("Tes trajets en voiture, calculés au barème officiel selon la puissance fiscale du véhicule."),
    steps: [
      t(
        "Papiers, onglet Frais kilométriques : « Lire la carte grise » remplit le véhicule (puissance, électrique ou non).",
      ),
      t("« Ajouter un trajet » ; les trajets habituels se reprennent d'un clic."),
      t("Les trajets rejoignent la fiche de frais en cours."),
    ],
    tip: t("Une voiture électrique a droit au barème majoré de 20 %."),
    show: { to: "papiers?onglet=km", targets: ["#mileage-vehicle"] },
  },
];

const PHOTOS = [
  {
    id: "photos",
    icon: "photo",
    tool: "photos",
    title: t("Photos : faire arriver tes photos"),
    intro: t("Tes photos dans de vrais dossiers, par année et par mois, arrivées toutes seules depuis le téléphone."),
    steps: [
      t("Photos, « Où ranger tes photos ? » : choisis le dossier, une fois."),
      t("« Faire arriver tes photos » : l'appli Nextcloud du téléphone envoie les nouvelles photos toute seule."),
      t("Les doublons exacts sont écartés à l'arrivée ; rien n'est supprimé du téléphone."),
    ],
    tip: t("« Copie sur une clé » garde une copie en plus sur une clé USB branchée au serveur."),
    show: { to: "photos", targets: ["#content .photos-arrival", "#photos-root"] },
  },
  {
    id: "photos-sort",
    icon: "photo",
    tool: "photos",
    title: t("Trier les photos"),
    intro: t("Vide « À ranger » photo par photo : un geste range la photo, la suivante arrive."),
    steps: [
      t("Photos, « Trier »."),
      t("« Ranger » met la photo dans le dossier proposé d'après son jour ; « Ranger dans… » en choisit un autre."),
      t("« Passer » la garde pour plus tard ; « Corbeille » l'écarte."),
    ],
    tip: t("« Annuler » revient toujours en arrière, et les rafales s'affichent ensemble."),
    show: { to: "photos", targets: ['#content a[href="#/trier"]'] },
  },
  {
    id: "photos-cleanup",
    icon: "photo",
    tool: "photos",
    title: t("Le ménage des doublons"),
    intro: t("Jabba repère les photos en double ou presque, et te laisse choisir."),
    steps: [
      t("Photos, « Ménage »."),
      t("Chaque groupe montre les copies ; « Fusionner » garde la meilleure."),
      t("« Tout fusionner » d'un coup, quand tu as vérifié."),
    ],
    tip: t("Rien ne bouge avant « Fusionner », et ce qui part reste 30 jours dans la corbeille."),
    show: { to: "photos", targets: ['#content a[href="#/menage"]'] },
  },
  {
    id: "photos-albums",
    icon: "photo",
    tool: "photos",
    title: t("Albums partagés"),
    intro: t(
      "Montre un dossier de Photos à tes proches pour de bon : ils l'ouvrent dans leur Nextcloud, sans autre outil.",
    ),
    steps: [
      t("Chaque proche se crée un compte Nextcloud (lien d'inscription dans Comptes), et tu le valides."),
      t(
        "Photos, « Albums partagés », puis « Partager un album » : choisis le dossier, puis le groupe (ou crée « Famille » d'un geste, et ajoute ses membres dans Comptes).",
      ),
      t(
        "« Voir l'album » : en lecture seule. « Y proposer des photos » : ils ont en plus un dossier de dépôt ; ce qu'ils y mettent arrive dans « À ranger », et tu le tries avec Trier avant que ça entre dans l'album.",
      ),
    ],
    tip: t("Arrêter un partage n'efface aucune photo. Si le dossier Photos déménage, les partages le suivent."),
    show: { to: "photos", targets: ["#photos-albums"] },
  },
  {
    id: "photos-print",
    icon: "photo",
    tool: "photos",
    title: t("À imprimer"),
    intro: t("Prépare des tirages sans dossier de copies : une sélection retient les photos et le nombre de tirages."),
    steps: [
      t("Photos, « À imprimer », puis « Nouvelle sélection »."),
      t("« Ajouter des photos » : parcours tes dossiers et coche les photos ; − et + règlent le nombre de tirages."),
      t(
        "Branche une clé USB sur le serveur, puis « Copier sur une clé » : la sélection part dans « Jabba - À imprimer », en JPEG, prête pour la borne.",
      ),
    ],
    tip: t(
      "Une photo rangée ailleurs entre-temps est retrouvée toute seule. Le dossier de la sélection sur la clé est refait à chaque copie : une photo retirée ne part pas au tirage.",
    ),
    show: { to: "photos", targets: ['#content a[href="#/imprimer"]'] },
  },
  {
    id: "showcase",
    icon: "eye",
    tool: "photos",
    title: t("Immich en vitrine"),
    intro: t("Immich montre ton dossier Photos autrement : la chronologie, la carte, les visages, la recherche."),
    steps: [
      t("Ajoute Immich dans l'Établi."),
      t("Il se branche tout seul sur ton dossier Photos, en lecture seule : il ne touche jamais à tes fichiers."),
      t("Ouvre-le depuis la carte « Immich en vitrine » de l'écran Photos."),
      t(
        "Agis depuis Immich, Jabba le reporte sur tes fichiers : corbeille ; ajouter une photo de « À ranger » à un album la range ; la retirer de l'album de son dossier et l'ajouter à un autre la change de dossier ; renommer un album renomme son dossier ; un album « À imprimer · Mamie » remplit la sélection « Mamie ».",
      ),
    ],
    tip: t(
      "Tes dossiers restent la référence : Immich n'est qu'une vitrine, que tu peux retirer sans rien perdre. Un album partagé avec des proches garde son nom : renomme-le après avoir arrêté le partage.",
    ),
    show: { to: "photos", targets: ["#photos-showcase"] },
  },
];

const HOUSE = [
  {
    id: "workshop",
    icon: "tool",
    tool: "atelier",
    title: t("Atelier"),
    intro: t("Le carnet de chaque machine, l'inventaire, le stock et les prêts."),
    steps: [
      t("Machines : « Ajouter une machine », puis note interventions, pannes et réglages dans son journal."),
      t("Les rappels d'entretien préviennent quand c'est le moment ; « Fait aujourd'hui » les remet à zéro."),
      t("Stock : ce qui manque passe tout seul dans les Courses."),
      t("Prêts : à qui, depuis quand ; une alerte part si ça traîne."),
    ],
    tip: t(
      "Chaque article a un numéro d'inventaire (tape #000-001 dans la recherche) et une étiquette QR ; les emplacements se rangent sur trois niveaux (Atelier › Étagère › Bac). Inventaire : la valeur par catégorie, et l'export ou l'import en tableur.",
    ),
    show: { to: "atelier", targets: ["#content .header"] },
  },
  {
    id: "shopping",
    icon: "shopping-cart",
    tool: "courses",
    title: t("Courses"),
    intro: t("La liste de la maison, partagée : chacun ajoute, tout le monde voit."),
    steps: [
      t("Tape ce qu'il faut ; les articles habituels se reprennent d'un clic."),
      t("La liste se range par magasin."),
      t("En magasin, « Acheté » met l'article dans le caddie ; « Vider le caddie » en rentrant."),
    ],
    tip: t(
      "Tape plusieurs articles d'un coup (« lait, œufs, pain »). Ce qui manque au stock de l'atelier s'ajoute tout seul, avec le fournisseur le moins cher.",
    ),
    show: { to: "courses", targets: ["#shop-add"] },
  },
  {
    id: "chores",
    icon: "checklist",
    tool: "taches",
    title: t("Tâches de la maison"),
    intro: t("Ce qui revient à la maison et à l'atelier : qui, tous les combien, ce qui est en retard."),
    steps: [
      t("« Commencer avec une liste type », ou « Ajouter une tâche » avec sa fréquence."),
      t("La jauge se remplit jusqu'au jour prévu."),
      t("« Fait » la vide, et retient qui l'a fait."),
    ],
    tip: t(
      "Une tâche revient N jours après la dernière fois ou à date fixe, pour quelqu'un ou à tour de rôle ; une pause pour les tâches de saison, et une alerte chaque matin.",
    ),
    show: { to: "taches", targets: ["#new-chore", "#chore-starter"] },
  },
  {
    id: "page-watch",
    icon: "world-www",
    tool: "veille",
    title: t("Veille des pages"),
    intro: t("Jabba relit une page web et te prévient quand elle change : un prix, une disponibilité, une annonce."),
    steps: [
      t("« Ajouter une page », colle son adresse."),
      t("Choisis tous les combien Jabba la relit."),
      t("Un changement, ou un site qui ne répond plus : une alerte part."),
    ],
    tip: t(
      "« Si le site répond » mesure le temps de réponse et alerte après deux échecs de suite. Une page qui ne se remplit qu'avec JavaScript peut sembler vide : vise une autre page du site. « Pause » arrête une veille sans la perdre.",
    ),
    show: { to: "veille", targets: ["#watch-new"] },
  },
  {
    id: "videos",
    icon: "movie",
    tool: "videotheque",
    title: t("Vidéothèque"),
    intro: t("Tes films et séries, avec leur affiche, et là où tu t'étais arrêté."),
    steps: [
      t("« Dossiers » : ajoute un dossier de films et un dossier de séries."),
      t("Cherche un titre, un réalisateur, un acteur ; filtre par genre."),
      t("« Au hasard » quand tu ne sais pas quoi regarder."),
    ],
    tip: t(
      "Affiches, résumés et acteurs arrivent seuls depuis Wikipédia, sans compte. « Pas la bonne fiche ? Corriger » choisit la bonne page. « Synchroniser » relit les dossiers après avoir ajouté des films.",
    ),
    show: { to: "videotheque", targets: ["#video-search", "#show-folders"] },
  },
];

export const TOOL_TOPICS = [...PAPERS, ...PHOTOS, ...HOUSE];
