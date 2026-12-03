// Les outils favoris (étoile dans l'Établi), dans l'ordre choisi : pour l'écran Favoris et pour la
// rangée « Mes favoris » en haut de l'accueil (comme le dock d'un téléphone : les outils de tous les
// jours, à un toucher, sans chercher).
//
// Sommaire :
//   partagé : favoriteTools, favoriteStripHtml, loadFavoriteStrip
//   interne : stripTileHtml
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { toolIcon } from "../pages/home.js";
import { loadArrangement } from "./card_order.js";
import { openLink } from "./tool_card.js";

/** {chosen, arrangement} : les outils favoris trouvés (les conteneurs et ceux de l'appli ajoutés). */
export async function favoriteTools() {
  const [containers, favorites, arrangement, catalog] = await Promise.all([
    api("/api/tools"),
    api("/api/tools-favorites"),
    loadArrangement("favorites"),
    api("/api/workbench/catalog").catch(() => ({ tools: [] })),
  ]);
  // Les outils de l'appli ajoutés (Mémoire d'atelier, Vidéothèque) s'ouvrent dans Jabba, toujours en marche.
  const builtIn = catalog.tools
    .filter((tool) => tool.built_in && tool.installed)
    .map((tool) => ({ ...tool, state: "active" }));
  const tools = [...containers, ...builtIn];
  tools.forEach((item) => {
    if (!item.link && item.port_https) item.link = `https://${location.hostname}:${item.port_https}`;
  });
  const chosen = favorites.tools.map((id) => tools.find((item) => item.id === id)).filter(Boolean);
  const rank = new Map(arrangement.order.map((id, index) => [id, index]));
  chosen.sort((a, b) => (rank.get(a.id) ?? 1e3) - (rank.get(b.id) ?? 1e3));
  return { chosen, arrangement };
}

/** L'emplacement de la rangée, rempli ensuite par loadFavoriteStrip. */
export function favoriteStripHtml() {
  return `<section class="favorite-strip" id="home-favorites" aria-label="${escapeHtml(t("Mes favoris"))}">
    <div class="favorite-strip-head"><h2 class="section-title">${t("Mes favoris")}</h2><a class="link" href="#/favoris">${t("Tout voir ›")}</a></div>
    <div class="favorite-row"><div class="skeleton" style="height:76px;width:100%"></div></div></section>`;
}

function stripTileHtml(item) {
  const running = item.state !== "stopped";
  const [href, external] = (running && openLink(item)) || ["#/outils", false];
  const label = running ? item.name : t`${item.name} (en pause)`;
  return `<a class="favorite-tile${running ? "" : " off"}" href="${escapeHtml(href)}"${external ? ' target="_blank" rel="noopener"' : ""} aria-label="${escapeHtml(label)}">${toolIcon(item, 40)}<span>${escapeHtml(item.name)}</span></a>`;
}

export async function loadFavoriteStrip() {
  const { chosen: all, arrangement } = await favoriteTools();
  const chosen = all.filter((item) => !arrangement.hidden_items.includes(item.id)); // masqués avec « Ranger »
  const row = $("#home-favorites .favorite-row");
  if (!row) return;
  row.innerHTML = chosen.length
    ? chosen.map(stripTileHtml).join("")
    : `<p class="note">${t("Mets une étoile ☆ sur un outil dans l'Établi : il arrive ici, à un toucher.")} <a class="link" href="#/outils">${t("Établi")}</a></p>`;
}
