// Accueil › « Mes outils » : les outils de l'appli ajoutés (Papiers, Photos…) et les outils favoris du serveur
// (étoile dans l'Établi : Immich, Vaultwarden…), en grandes tuiles comme l'écran d'un téléphone : un toucher
// et on y est. Les favoris d'abord ; « Ranger » (accueil) choisit l'ordre et masque ce qu'on ne veut pas voir.
//
// Sommaire :
//   partagé : homeToolsHtml(), loadHomeTools(arrangement)
//   interne : tileHtml
import { applyArrangement } from "./card_order.js";
import { favoriteTools } from "./favorite_tools.js";
import { openLink } from "./tool_card.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { toolIcon } from "../pages/home.js";

export function homeToolsHtml() {
  return `<section aria-label="${escapeHtml(t("Mes outils"))}"><h2 class="section-title">${t("Mes outils")}</h2>
    <div class="app-tiles" id="home-tools"><div class="skeleton" style="height:96px"></div></div></section>`;
}

function tileHtml(item) {
  const running = item.state !== "stopped";
  const [href, external] = item.page ? [item.page, false] : (running && openLink(item)) || ["#/outils", false];
  const name = running ? item.name : t`${item.name} (en pause)`;
  return `<a class="app-tile${running ? "" : " off"}" href="${escapeHtml(href)}" data-card="${escapeHtml(item.id)}"${external ? ' target="_blank" rel="noopener"' : ""}>${toolIcon(item, 52)}<span class="app-tile-name">${escapeHtml(name)}</span>${external ? '<span class="app-tile-out" aria-hidden="true">↗</span>' : ""}</a>`;
}

/** Les tuiles : outils de l'appli (dans l'ordre du menu) puis favoris du serveur ; rien encore : l'Établi. */
export async function loadHomeTools(arrangement = { order: [], hidden_items: [] }) {
  const place = document.querySelector("#home-tools");
  const { chosen } = await favoriteTools().catch(() => ({ chosen: [] }));
  if (!place?.isConnected) return;
  const own = state.me?.tools || [];
  const others = chosen.filter((item) => !item.built_in && !own.some((tool) => tool.id === item.id));
  const items = [...own, ...others];
  place.innerHTML = items.length
    ? items.map(tileHtml).join("")
    : t`<a class="app-tile app-tile-add" href="#/outils"><span class="icon" aria-hidden="true">＋</span><span>Ajouter un outil</span></a>`;
  applyArrangement(place, arrangement);
}
