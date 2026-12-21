// Navigation : affiche l'écran demandé par l'adresse (#/fichiers…), ou l'erreur.
//
// Sommaire :
//   partagé : showError, router
//   interne : TITLES, START
import { content } from "./dom.js";
import { pages } from "./pages.js";
import { markActive } from "./nav.js";
import { showToolOffer } from "../components/tool_offer.js";
import { setGuidePage } from "../components/guide_button.js";
import { state } from "./state.js";
import { errorHtml } from "./tasks.js";
import { lastFailure, showUnreachable } from "../pages/help.js";
import { t } from "./i18n.js";
import { afterRoute, beforeRoute } from "./history_nav.js";

// ------------------------------------------------------------ navigation
state.me = null;
export function showError(entry) {
  if (entry && entry.unreachable) return showUnreachable(entry.unreachable);
  content.innerHTML = t`<div class="header"><div><h1>Oups</h1></div></div>${errorHtml(entry)}`;
}

// Titre de l'onglet du navigateur, repris par la barre « ‹ écran d'avant » (history_nav.js).
const TITLES = () => ({
  outils: t("Établi"),
  ouvrir: t("Outil"),
  nuage: t("Comptes Nextcloud"),
  atelier: t("Atelier"),
  videotheque: t("Vidéothèque"),
  courses: t("Courses"),
  taches: t("Tâches"),
  veille: t("Veille des pages"),
  papiers: t("Papiers"),
  photos: t("Photos"),
  menage: t("Ménage des photos"),
  trier: t("Trier les photos"),
  imprimer: t("À imprimer"),
  accueil: t("Accueil"),
  aide: t("Guide"),
  corbeille: t("Corbeille"),
  connecter: t("Tes fichiers sur tes appareils"),
  disques: t("Disques"),
  favoris: t("Favoris"),
  fichiers: t("Fichiers"),
  invite: t("Invité"),
  invites: t("Invités"),
  journal: t("Journal"),
  plus: t("Plus"),
  reglages: t("Réglages"),
  sauvegardes: t("Sauvegardes"),
  systeme: t("Système"),
  utilisateurs: t("Admins de Jabba"),
});

// Chaque navigation a un numéro. Un écran lent qui finit après qu'on soit passé à un autre
// a pu écrire par-dessus : on réaffiche alors l'écran demandé en dernier.
let latestNavigation = 0;
let latestFinished = 0;

// L'écran d'ouverture : l'accueil, ou l'outil d'une appli à part (/appli/papiers : interface_files.APPS).
const START = document.querySelector('meta[name="jabba-start"]')?.content || "accueil";

export async function router() {
  const navigation = ++latestNavigation;
  const [path, query] = (location.hash.slice(2) || (state.me && state.me.mode === "guest" ? "invite" : START)).split(
    "?",
  );
  let page = pages[path] ? path : "accueil";
  if (state.me && state.me.mode === "guest" && page !== "aide") page = "invite";
  // Sans réponse du serveur : écran « serveur injoignable » (l'Aide reste ouverte).
  if (!state.me && page !== "aide") return showUnreachable(lastFailure);
  if (page !== "ouvrir") document.body.classList.remove("fullscreen");
  markActive(page);
  setGuidePage(page);
  document.title = t("Jabba · ") + (TITLES()[page] || page[0].toUpperCase() + page.slice(1));
  beforeRoute();
  try {
    // un outil pas encore ajouté : ce qu'il apporte et « Ajouter », au lieu d'une erreur
    if (!showToolOffer(page)) await pages[page](new URLSearchParams(query || ""));
  } catch (error) {
    if (navigation === latestNavigation) showError(error);
  }
  if (navigation === latestNavigation) afterRoute(page, query || "");
  if (navigation === latestNavigation) latestFinished = navigation;
  else if (latestFinished === latestNavigation) router();
}
