// Écran Accueil : favoris, santé du serveur, mesures, accès rapide, dossiers suggérés, outils.
//
// Sommaire :
//   partagé : pages.accueil (écran), folderLink, toggleFavorite, toolIcon
//   interne : TILE_ICONS, loadQuickAccess
import { applyArrangement, bindOrdering, loadArrangement } from "../components/card_order.js";
import { toast } from "../components/dialogs.js";
import { enableDrop } from "../components/drop_targets.js";
import { favoriteStripHtml, loadFavoriteStrip } from "../components/favorite_tools.js";
import { healthHtml, loadHealth } from "../components/health_card.js";
import { loadUnlockCard, unlockCardHtml } from "../components/data_lock_card.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDuration, formatBytes, formatPercent } from "../core/format.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { state } from "../core/state.js";
import { loadingHtml } from "../core/tasks.js";
import { icon, toolIconName } from "../core/icons.js";
import { t } from "../core/i18n.js";

pages.accueil = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Bonjour</h1><p class="subtitle">Ton serveur</p></div></div>${loadingHtml()}`;
  const data = await api("/api/status");
  const ok = !data.issues.length;
  content.innerHTML = t`
    <div class="header">
      <div><div class="title-with-action"><h1>${escapeHtml(state.me && state.me.server ? state.me.server[0].toUpperCase() + state.me.server.slice(1) : t("Le serveur"))}</h1><button class="btn btn-small" type="button" id="arrange-home" aria-pressed="false">Ranger</button></div><p class="subtitle">Allumé depuis ${formatDuration(data.duration)} · ${data.active_tools} outil${data.active_tools > 1 ? "s" : ""} sur ${data.tools_total} actif${data.active_tools > 1 ? "s" : ""}</p></div>
      <span class="badge ${ok ? "p-ok" : "p-warn"}" id="home-badge">${ok ? t("Tout va bien") : t("À vérifier")}</span>
    </div>
    ${data.issues.length ? t`<a class="banner" href="#/outils"><span><strong>Arrêté ou en panne :</strong> ${escapeHtml(data.issues.join(", "))}</span><strong>Voir</strong></a>` : ""}
    ${data.restart_required ? t`<a class="banner" href="#/systeme"><span>Une mise à jour attend un <strong>redémarrage</strong> (${data.auto_restart === false ? t("redémarre quand tu es devant") : t("il se fera seul à 4 h")}).</span><strong>Voir</strong></a>` : ""}
    ${unlockCardHtml()}
    ${favoriteStripHtml()}
    ${healthHtml()}
    <div class="grid g4" id="home-measures">
      <div class="card pad measure" data-card="processeur"><div class="label">Processeur</div><div class="val">${data.cpu} %</div><div class="gauge"><span style="width:${data.cpu}%"></span></div></div>
      <div class="card pad measure" data-card="memoire"><div class="label">Mémoire</div><div class="val">${formatBytes(data.memory.used)}</div><div class="detail">sur ${formatBytes(data.memory.total)}</div></div>
      <div class="card pad measure" data-card="temperature"><div class="label">Température</div><div class="val">${data.temperature ?? "—"} °C</div><div class="detail">${data.temperature == null ? "" : data.temperature < 70 ? t("Normale") : data.temperature < 85 ? t("Chaude") : t("Trop chaude")}</div></div>
      <div class="card pad measure" data-card="donnees"><div class="label">Disque de données</div><div class="val">${formatPercent(data.data)} %</div><div class="detail">${formatBytes(data.data?.used)} sur ${formatBytes(data.data?.total)}</div><div class="gauge"><span style="width:${formatPercent(data.data)}%"></span></div></div>
    </div>
    <section aria-label="Accès rapide">
      <h2 class="section-title">Accès rapide</h2>
      <div id="suggestions"></div>
      <div class="tiles" id="tiles"><div class="skeleton" style="height:72px"></div></div>
    </section>
    <section class="card shortcut-list" aria-label="Outils">
      <a href="#/ouvrir?outil=jellyfin"><span>Regarder un film</span><span>Jellyfin</span></a>
      <a href="#/outils"><span>Activer ou gérer les outils</span><span>Établi</span></a>
      <a href="#/disques"><span>Disques et espace</span><span>Disques</span></a>
      <a href="#/systeme"><span>Système et appareils</span><span>Système</span></a>
    </section>`;
  const [measures, tiles] = await Promise.all([loadArrangement("home-measures"), loadArrangement("home-tiles")]);
  applyArrangement($("#home-measures"), measures);
  bindOrdering($("#arrange-home"), [
    { grid: $("#home-measures"), screen: "home-measures" },
    { grid: $("#tiles"), screen: "home-tiles" },
  ]);
  loadFavoriteStrip().catch(() => $("#home-favorites")?.remove());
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
