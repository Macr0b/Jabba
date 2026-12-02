// Écran Favoris : les outils marqués d'une étoile dans l'Établi, en grandes tuiles, à un clic.
// L'Établi gère les outils ; ici, on ouvre ceux qu'on utilise le plus. « Ranger » change leur ordre.
//
// Sommaire :
//   partagé : pages.favoris (écran)
//   interne : tileHtml
import { applyArrangement, bindOrdering, loadArrangement } from "../components/card_order.js";
import { openLink } from "../components/tool_card.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";
import { toolIcon } from "./home.js";

pages.favoris = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Favoris</h1></div></div>${loadingHtml()}`;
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
  content.innerHTML = t`
    <div class="header"><div><div class="title-with-action"><h1>Favoris</h1>${chosen.length > 1 ? t`<button class="btn btn-small" type="button" id="arrange-favorites" aria-pressed="false">Ranger</button>` : ""}</div><p class="subtitle">Les outils que tu utilises le plus, à un clic. Ajoute-les avec l'étoile de leur carte dans l'Établi.</p></div></div>
    ${
      chosen.length
        ? `<div class="tiles tool-tiles" id="favorites-grid">${chosen.map(tileHtml).join("")}</div>`
        : t`<div class="card pad favorites-empty"><p>Pas encore de favori.</p><p class="note">Dans l'<a href="#/outils">Établi</a>, clique sur l'étoile ☆ d'un outil : il apparaît ici.</p></div>`
    }`;
  const grid = $("#favorites-grid");
  if (!grid) return;
  applyArrangement(grid, arrangement);
  if ($("#arrange-favorites")) bindOrdering($("#arrange-favorites"), [{ grid, screen: "favorites" }]);
};

/** Une tuile : l'icône et le nom de l'outil ; en pause, elle mène à l'Établi pour le remettre en marche. */
function tileHtml(item) {
  const running = item.state !== "stopped";
  const target = running ? openLink(item) : null;
  const [href, external] = target || ["#/outils", false];
  const note = running ? escapeHtml(item.role) : t("En pause : à remettre en marche dans l'Établi");
  return `<a class="card tile tool-tile${running ? "" : " off"}" href="${escapeHtml(href)}" data-card="${escapeHtml(item.id)}"${external ? ' target="_blank" rel="noopener"' : ""}>${toolIcon(item, 48)}<span class="tile-name">${escapeHtml(item.name)}</span><span class="note">${note}</span></a>`;
}
