// Écran Accueil : tes outils en grandes tuiles, ce qui t'attend aujourd'hui, la santé en une ligne (seul ce qui demande ton attention
// est déplié), tes dossiers en accès rapide. Les mesures (processeur, mémoire…) sont dans Système.
//
// Sommaire :
//   partagé : pages.accueil (écran), folderLink, toggleFavorite, toolIcon
//   interne : TILE_ICONS, loadQuickAccess
import { applyArrangement, bindOrdering, loadArrangement } from "../components/card_order.js";
import { toast } from "../components/dialogs.js";
import { enableDrop } from "../components/drop_targets.js";
import { healthHtml, loadHealth, loadToday, todayHtml } from "../components/health_card.js";
import { homeToolsHtml, loadHomeTools } from "../components/home_tools.js";
import { loadUnlockCard, unlockCardHtml } from "../components/data_lock_card.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDuration } from "../core/format.js";
import { pages } from "../core/pages.js";
import { refreshNav } from "../core/nav.js";
import { showError } from "../core/router.js";
import { state } from "../core/state.js";
import { loadingHtml } from "../core/tasks.js";
import { icon, toolIconName } from "../core/icons.js";
import { t } from "../core/i18n.js";

pages.accueil = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Bonjour</h1><p class="subtitle">Ton serveur</p></div></div>${loadingHtml()}`;
  const data = await api("/api/status");
  content.innerHTML = t`
    <div class="header">
      <div><h1>${escapeHtml(state.me && state.me.server ? state.me.server[0].toUpperCase() + state.me.server.slice(1) : t("Le serveur"))}</h1><p class="subtitle">Allumé depuis ${formatDuration(data.duration)}</p></div>
      <div class="actions"><button class="btn btn-small" type="button" id="arrange-home" aria-pressed="false">Ranger</button></div>
    </div>
    ${data.issues.length ? t`<a class="banner" href="#/outils"><span><strong>Arrêté ou en panne :</strong> ${escapeHtml(data.issues.join(", "))}</span><strong>Voir</strong></a>` : ""}
    ${data.restart_required ? t`<a class="banner" href="#/systeme"><span>Une mise à jour attend un <strong>redémarrage</strong> (${data.auto_restart === false ? t("redémarre quand tu es devant") : t("il se fera seul à 4 h")}).</span><strong>Voir</strong></a>` : ""}
    ${unlockCardHtml()}
    ${homeToolsHtml()}
    ${todayHtml()}
    ${healthHtml()}
    <section aria-label="Accès rapide">
      <h2 class="section-title">Accès rapide</h2>
      <div id="suggestions"></div>
      <div class="tiles" id="tiles"><div class="skeleton" style="height:72px"></div></div>
    </section>`;
  const toolsGrid = $("#home-tools");
  const tilesGrid = $("#tiles");
  const arrange = $("#arrange-home");
  const [toolsOrder, tiles] = await Promise.all([loadArrangement("home-tools"), loadArrangement("home-tiles")]);
  // Un autre affichage de l'Accueil a pu passer pendant l'attente : ne pas brancher deux fois ses grilles.
  if (!toolsGrid.isConnected) return;
  bindOrdering(arrange, [
    { grid: toolsGrid, screen: "home-tools", onSaved: refreshNav },
    { grid: tilesGrid, screen: "home-tiles" },
  ]);
  loadHomeTools(toolsOrder).catch(() => {});
  loadToday().catch(() => $("#home-today")?.remove());
  loadHealth().catch(() => $("#home-health")?.remove());
  loadUnlockCard(() => pages.accueil().catch(showError));
  loadQuickAccess(tiles).catch((error) => {
    const element = $("#tiles");
    if (element) element.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
  });
};

export const folderLink = (item) => "#/fichiers?chemin=" + encodeURIComponent(item);
const TILE_ICONS = { root: "", space: "ext", disk: "disk", favorite: "favorite" };

async function loadQuickAccess(arrangement = { order: [], hidden_items: [] }) {
  const data = await api("/api/home/folders");
  const tiles = $("#tiles");
  const suggestions = $("#suggestions");
  if (!tiles) return;
  const tile = (item, type) =>
    `<a class="card tile" href="${folderLink(item.path)}" data-card="${escapeHtml(item.path)}"><span class="ic-tile ${TILE_ICONS[type]}" aria-hidden="true"></span><span class="tile-name">${escapeHtml(item.name)}</span><span class="note">${{ root: t("Nextcloud"), space: t("Serveur"), disk: t("Disque branché"), favorite: t("Favori") }[type]}</span></a>`;
  tiles.innerHTML =
    data.essentials.map((item) => tile(item, item.type)).join("") +
    data.favorites.map((value) => tile(value, "favorite")).join("") +
    (data.favorites.length
      ? ""
      : t`<div class="tile tile-empty note">Ajoute un dossier ici avec l'étoile ☆ de l'écran Fichiers.</div>`);
  applyArrangement(tiles, arrangement);
  tiles
    .querySelectorAll("a.tile")
    .forEach((item) =>
      enableDrop(item, decodeURIComponent(item.getAttribute("href").split("chemin=")[1] || ""), () => {}),
    );
  suggestions.innerHTML = data.suggestions
    .map(
      (item) => t`
    <div class="banner suggestion"><span>Tu ouvres souvent <strong>${escapeHtml(item.name)}</strong>. L'ajouter à l'accès rapide ?</span>
      <span class="actions"><button class="btn btn-small btn-primary" data-fav="${escapeHtml(item.path)}">Ajouter</button><button class="btn btn-small" data-ign="${escapeHtml(item.path)}">Non merci</button></span></div>`,
    )
    .join("");
  suggestions.querySelectorAll("[data-fav],[data-ign]").forEach((element) =>
    element.addEventListener("click", async () => {
      const path = element.dataset.fav || element.dataset.ign;
      try {
        await api("/api/favorites", {
          method: "POST",
          json: { path, action: element.dataset.fav ? "add" : "ignore" },
        });
        if (element.dataset.fav) toast(t("Ajouté à l'accès rapide"));
      } catch (error) {
        toast(error.message, true);
      }
      loadQuickAccess().catch(() => {});
    }),
  );
}

// Fait d'un élément (tuile, ligne de dossier) une cible de dépôt de fichiers.
export async function toggleFavorite(path, favorite) {
  await api("/api/favorites", { method: "POST", json: { path, action: favorite ? "remove" : "add" } });
  toast(favorite ? t("Retiré de l'accès rapide") : t("Ajouté à l'accès rapide"));
}

// Icône d'un outil : le logo servi par l'outil lui-même, sinon son initiale.
export function toolIcon(item, size = 40) {
  // Une icône dessinée pour les outils connus ; sinon le logo de l'outil, ou son initiale.
  const drawn = toolIconName(item.id);
  const box = `class="icon" style="width:${size}px;height:${size}px"`;
  if (drawn) return `<span ${box}>${icon(drawn, Math.round(size * 0.5))}</span>`;
  const initial = escapeHtml((item.name || "?")[0].toUpperCase());
  if (!item.icon) return `<span ${box}>${initial}</span>`;
  return `<span ${box}><img alt="" src="/api/icon/${encodeURIComponent(item.id)}" data-initial="${initial}"></span>`;
}

// Logo introuvable : on remet l'initiale. Écouté ici plutôt qu'avec onerror="…",
// que la politique de sécurité de la page bloque.
document.addEventListener(
  "error",
  (event) => {
    const image = event.target;
    if (image.tagName === "IMG" && image.dataset.initial && image.parentNode)
      image.parentNode.textContent = image.dataset.initial;
  },
  true,
);
