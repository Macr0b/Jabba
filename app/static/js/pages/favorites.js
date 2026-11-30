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
  content.innerHTML = t`<div class="entete"><div><h1>Favoris</h1></div></div>${loadingHtml()}`;
  const [tools, favorites, arrangement] = await Promise.all([
    api("/api/tools"),
    api("/api/tools-favorites"),
    loadArrangement("favorites"),
  ]);
  tools.forEach((item) => {
    if (!item.link && item.port_https) item.link = `https://${location.hostname}:${item.port_https}`;
  });
  const chosen = favorites.tools.map((id) => tools.find((item) => item.id === id)).filter(Boolean);
  content.innerHTML = t`
    <div class="entete"><div><div class="titre-avec-action"><h1>Favoris</h1>${chosen.length > 1 ? t`<button class="btn btn-petit" type="button" id="ranger-favoris" aria-pressed="false">Ranger</button>` : ""}</div><p class="sous-titre">Les outils que tu utilises le plus, à un clic. Ajoute-les avec l'étoile de leur carte dans l'Établi.</p></div></div>
    ${
      chosen.length
        ? `<div class="tuiles tuiles-outils" id="grille-favoris">${chosen.map(tileHtml).join("")}</div>`
        : t`<div class="carte pad vide-favoris"><p>Pas encore de favori.</p><p class="note">Dans l'<a href="#/outils">Établi</a>, clique sur l'étoile ☆ d'un outil : il apparaît ici.</p></div>`
    }`;
  const grid = $("#grille-favoris");
  if (!grid) return;
  applyArrangement(grid, arrangement);
  if ($("#ranger-favoris")) bindOrdering($("#ranger-favoris"), [{ grid, screen: "favorites" }]);
};

/** Une tuile : l'icône et le nom de l'outil ; en pause, elle mène à l'Établi pour le remettre en marche. */
function tileHtml(item) {
  const running = item.state !== "stopped";
  const target = running ? openLink(item) : null;
  const [href, external] = target || ["#/outils", false];
  const note = running ? escapeHtml(item.role) : t("En pause : à remettre en marche dans l'Établi");
  return `<a class="carte tuile tuile-outil${running ? "" : " eteint"}" href="${escapeHtml(href)}" data-carte="${escapeHtml(item.id)}"${external ? ' target="_blank" rel="noopener"' : ""}>${toolIcon(item, 48)}<span class="nom-tuile">${escapeHtml(item.name)}</span><span class="note">${note}</span></a>`;
}
