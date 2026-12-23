// Le menu : en haut ce qui sert tous les jours (Accueil, Fichiers, puis les outils ajoutés, favoris d'abord),
// en dessous la partie « Serveur » (Établi, Disques, Comptes…). Sur téléphone, quatre onglets : Accueil,
// Fichiers, le premier outil (ton favori), Plus. La liste vient de /api/me (« tools ») et se refait quand on
// ajoute ou retire un outil, ou qu'on change ses étoiles.
// Les outils se rangent dans le menu : glisser un lien (ou Alt + ↑ ↓ au clavier). C'est le même ordre que
// « Mes outils » sur l'Accueil : ranger l'un range l'autre. Au-delà de trois outils, ils se regroupent sous deux
// titres (TOOL_GROUPS : Médias et papiers, Maison et atelier), dans ton ordre ; on range alors dans son groupe.
//
// Sommaire :
//   partagé : renderNav(), refreshNav(), markActive(page), groupedTools(tools)
//   interne : SUBPAGES, GROUPS, TOOL_PAGES, TOOL_GROUPS, toolLink, toolsHtml, canArrange, saveNavOrder, moveLink,
//             bindNavOrder, toolOfPage, sameGroup
import { api } from "./api.js";
import { escapeHtml } from "./dom.js";
import { t } from "./i18n.js";
import { decorateNavigation } from "./icons.js";
import { state } from "./state.js";

// Les écrans qui appartiennent à un outil (son lien reste allumé dans le menu).
const SUBPAGES = { photos: ["menage", "trier", "imprimer"] };
// Les écrans rangés sous une entrée du menu.
const GROUPS = {
  outils: ["ouvrir"],
  comptes: ["nuage", "utilisateurs"],
  fichiers: ["corbeille", "connecter"],
  systeme: ["journal", "sauvegardes"],
  plus: ["disques", "systeme", "reglages", "journal", "corbeille", "utilisateurs", "invites", "sauvegardes", "nuage"],
};
// Les écrans d'outils : un outil absent du menu (pas ajouté, ou pas d'accès) allume l'Établi.
const TOOL_PAGES = [
  "atelier",
  "videotheque",
  "courses",
  "taches",
  "papiers",
  "photos",
  "menage",
  "trier",
  "imprimer",
  "veille",
];

// Les groupes des outils dans le menu (le groupe de chaque outil vient du serveur : optional_tools.BUILT_IN).
const TOOL_GROUPS = [
  ["media", () => t("Médias et papiers")],
  ["home", () => t("Maison et atelier")],
];

/** [[titre, outils]] dans l'ordre des groupes, chaque groupe dans ton ordre ; un seul groupe sans titre (3 outils au plus). */
export function groupedTools(tools) {
  if (tools.length <= 3) return tools.length ? [["", tools]] : [];
  return TOOL_GROUPS.map(([id, label]) => [label(), tools.filter((tool) => (tool.group || "home") === id)]).filter(
    ([, members]) => members.length,
  );
}

function toolsHtml(tools) {
  return groupedTools(tools)
    .map(
      ([title, members]) =>
        (title ? `<p class="nav-section">${escapeHtml(title)}</p>` : "") + members.map(toolLink).join(""),
    )
    .join("");
}

const sameGroup = (one, other) => one?.dataset.group === other?.dataset.group;

function toolOfPage(page) {
  return (state.me?.tools || []).find((tool) => tool.id === page || (SUBPAGES[tool.id] || []).includes(page))?.id;
}

const toolLink = (tool) =>
  `<a href="${escapeHtml(tool.page)}" data-page="${escapeHtml(tool.id)}" data-group="${escapeHtml(tool.group || "home")}">${escapeHtml(tool.name)}</a>`;

// Ranger demande d'être admin (le rangement est celui du serveur, pour tous les appareils).
const canArrange = () => state.me?.mode === "admin" && Boolean(state.me?.admin);

// Enregistre l'ordre du menu dans celui de « Mes outils » (les autres tuiles de l'Accueil gardent leur place, à la suite).
async function saveNavOrder(sidebar, focusId = null) {
  const ids = [...sidebar.querySelectorAll("a[data-page]")].map((link) => link.dataset.page);
  try {
    const saved = await api("/api/arrangement/home-tools");
    const rest = saved.order.filter((id) => !ids.includes(id));
    await api("/api/arrangement/home-tools", {
      method: "PUT",
      json: { order: [...ids, ...rest], hidden_items: saved.hidden_items },
    });
    state.me.tools = ids.map((id) => state.me.tools.find((tool) => tool.id === id)).filter(Boolean);
    renderNav();
    markActive(location.hash.slice(2).split("?")[0] || "accueil");
    if (focusId) document.querySelector(`#nav-tools a[data-page="${CSS.escape(focusId)}"]`)?.focus();
  } catch (_) {
    refreshNav(); // le menu reprend l'ordre du serveur
  }
}

function moveLink(sidebar, link, up) {
  const sibling = up ? link.previousElementSibling : link.nextElementSibling;
  if (!sibling || !sibling.matches("a[data-page]") || !sameGroup(link, sibling)) return; // on range dans son groupe
  sidebar.insertBefore(up ? link : sibling, up ? sibling : link);
  link.focus();
  saveNavOrder(sidebar, link.dataset.page);
}

function bindNavOrder(sidebar) {
  if (!canArrange() || sidebar.dataset.bound) return;
  sidebar.dataset.bound = "1";
  let dragged = null;
  sidebar.addEventListener("dragstart", (event) => {
    dragged = event.target.closest?.("a[data-page]");
    if (!dragged) return;
    event.dataTransfer.effectAllowed = "move";
    dragged.classList.add("nav-dragging");
  });
  sidebar.addEventListener("dragover", (event) => {
    const over = event.target.closest?.("a[data-page]");
    if (!dragged || !over || !sameGroup(dragged, over)) return;
    event.preventDefault();
    if (over === dragged) return;
    const after = [...sidebar.children].indexOf(over) > [...sidebar.children].indexOf(dragged);
    sidebar.insertBefore(dragged, after ? over.nextElementSibling : over);
  });
  sidebar.addEventListener("drop", (event) => event.preventDefault());
  sidebar.addEventListener("dragend", () => {
    if (!dragged) return;
    dragged.classList.remove("nav-dragging");
    dragged = null;
    saveNavOrder(sidebar);
  });
  sidebar.addEventListener("keydown", (event) => {
    const link = event.target.closest("a[data-page]");
    if (!link || !event.altKey || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    moveLink(sidebar, link, event.key === "ArrowUp");
  });
}

export function renderNav() {
  const tools = state.me?.tools || [];
  const sidebar = document.querySelector("#nav-tools");
  if (sidebar) {
    sidebar.innerHTML = toolsHtml(tools);
    sidebar.classList.toggle("can-arrange", canArrange() && tools.length > 1);
    if (canArrange()) {
      const hint = t("Glisse pour changer l'ordre (ou Alt + ↑ ↓)");
      sidebar.querySelectorAll("a").forEach((link) => (link.title = hint));
      bindNavOrder(sidebar);
    }
  }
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
