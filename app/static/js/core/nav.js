// Le menu : en haut ce qui sert tous les jours (Accueil, Fichiers, puis les outils ajoutés, favoris d'abord),
// en dessous la partie « Serveur » (Établi, Disques, Comptes…). Sur téléphone, quatre onglets : Accueil,
// Fichiers, le premier outil (ton favori), Plus. La liste vient de /api/me (« tools ») et se refait quand on
// ajoute ou retire un outil, ou qu'on change ses étoiles.
//
// Sommaire :
//   partagé : renderNav(), refreshNav(), toolOfPage(page), markActive(page)
//   interne : SUBPAGES, GROUPS, TOOL_PAGES, toolLink
import { api } from "./api.js";
import { escapeHtml } from "./dom.js";
import { t } from "./i18n.js";
import { decorateNavigation } from "./icons.js";
import { state } from "./state.js";

// Les écrans qui appartiennent à un outil (son lien reste allumé dans le menu).
const SUBPAGES = { photos: ["menage", "trier"] };
// Les écrans rangés sous une entrée du menu.
const GROUPS = {
  outils: ["ouvrir"],
  comptes: ["nuage", "utilisateurs"],
  fichiers: ["corbeille", "connecter"],
  systeme: ["journal", "sauvegardes"],
  plus: ["disques", "systeme", "reglages", "journal", "corbeille", "utilisateurs", "invites", "sauvegardes", "nuage"],
};
// Les écrans d'outils : un outil absent du menu (pas ajouté, ou pas d'accès) allume l'Établi.
const TOOL_PAGES = ["atelier", "videotheque", "courses", "taches", "papiers", "photos", "menage", "trier", "veille"];

export function toolOfPage(page) {
  return (state.me?.tools || []).find((tool) => tool.id === page || (SUBPAGES[tool.id] || []).includes(page))?.id;
}

const toolLink = (tool) =>
  `<a href="${escapeHtml(tool.page)}" data-page="${escapeHtml(tool.id)}">${escapeHtml(tool.name)}</a>`;

export function renderNav() {
  const tools = state.me?.tools || [];
  const sidebar = document.querySelector("#nav-tools");
  if (sidebar) sidebar.innerHTML = tools.map(toolLink).join("");
  const tab = document.querySelector("#tab-tool");
  if (tab) {
    // le premier outil (le favori) ; sans outil ajouté : l'Établi, pour en ajouter un
    const first = tools[0] || { id: "outils", name: t("Établi"), page: "#/outils" };
    tab.outerHTML = toolLink(first).replace("<a ", '<a id="tab-tool" ');
  }
  decorateNavigation();
}

export async function refreshNav() {
  try {
    const me = await api("/api/me");
    state.me.tools = me.tools;
    state.me.offers = me.offers;
  } catch (_) {
    return; // le menu garde sa liste
  }
  renderNav();
  markActive(location.hash.slice(2).split("?")[0] || "accueil");
}

/** Allume dans le menu (et les onglets du téléphone) l'entrée de l'écran ouvert. */
export function markActive(page) {
  const tool = toolOfPage(page) || (TOOL_PAGES.includes(page) ? "outils" : null);
  document.querySelectorAll("nav [data-page]").forEach((element) => {
    const entry = element.dataset.page;
    const active = entry === page || entry === tool || (GROUPS[entry] || []).includes(page);
    element.classList.toggle("active", active);
    if (active) element.setAttribute("aria-current", "page");
    else element.removeAttribute("aria-current");
  });
  // Téléphone : un écran sans onglet à lui (un outil rangé dans « Plus ») allume « Plus ».
  const tabs = document.querySelector("nav.tabs");
  if (tabs && page !== "accueil" && !tabs.querySelector("a.active")) {
    tabs.querySelector('[data-page="plus"]')?.classList.add("active");
  }
}
