// Écran Établi : « Mes outils » (installés : en marche ou en pause, cartes de tool_card.js) et « Ajouter un
// outil » (tool_catalog.js). Jabba lui-même, l'accès depuis Internet et les adresses : écran Réglages.
// Puis l'ouverture d'un outil dans l'appli.
//
// Sommaire :
//   partagé : pages.outils (écran), pages.ouvrir (écran)
//   interne : toggleTool, bindStars, loadUsage, loadPendingBadge, checkVersions
import { confirmAction, toast } from "../components/dialogs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { antivirusOfferHtml, bindAntivirus } from "../components/antivirus_card.js";
import { applyArrangement, bindOrdering, loadArrangement } from "../components/card_order.js";
import { bindCatalog, memoryBannerHtml } from "../components/tool_catalog.js";
import { bindCustomTool, customToolHtml } from "../components/custom_tool.js";
import { toolCardHtml } from "../components/tool_card.js";
import { bindToolMenus, runToolAction } from "../components/tool_menu.js";
import { formatBytes, formatWhen } from "../core/format.js";
import { refreshNav } from "../core/nav.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml, followTask } from "../core/tasks.js";
import { toolIcon } from "./home.js";
import { t } from "../core/i18n.js";

pages.outils = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Établi</h1></div></div>${loadingHtml()}`;
  const [tools, versions, savedOrder, favorites] = await Promise.all([
    api("/api/tools"),
    api("/api/tools-versions").catch(() => ({ tools: {}, read: 0 })),
    loadArrangement("workbench"),
    api("/api/tools-favorites").catch(() => ({ tools: [] })),
  ]);
  // Un outil sans adresse à lui est publié sur Tailscale au même nom que Jabba, sur son propre port.
  tools.forEach((item) => {
    if (!item.link && item.port_https) item.link = `https://${location.hostname}:${item.port_https}`;
  });
  const mine = tools.filter((item) => !item.system);
  const updateAvailable = (pid) => Boolean(versions.tools[pid] && !versions.tools[pid].up_to_date);
  const lastCheck = versions.read
    ? t` (dernier passage : ${escapeHtml(formatWhen(new Date(versions.read * 1000).toISOString()))})`
    : "";
  content.innerHTML = t`
    <div class="header"><div><div class="title-with-action"><h1>Établi</h1><button class="btn btn-small" type="button" id="arrange-workbench" aria-pressed="false">Ranger</button></div><p class="subtitle">Tes outils. Le curseur les met en pause : en pause, un outil ne consomme rien et garde tout.</p>${memoryBannerHtml()}</div></div>
    <h2 class="section-title">Mes outils</h2>
    <div class="grid g2" id="workbench-grid">${mine.map((item) => toolCardHtml(item, updateAvailable(item.id), favorites.tools.includes(item.id))).join("")}</div>
    <h2 class="section-title">Ajouter un outil</h2>
    <div id="add-tools"></div>
    ${customToolHtml()}
    <p class="note">« Mettre à jour » télécharge la dernière version de l'outil et le relance (1 à 5 minutes). Tes réglages et tes fichiers sont conservés.
      Jabba regarde chaque jour si une version plus récente existe${lastCheck} et t'alerte. <button class="link" type="button" id="check-versions">Vérifier maintenant</button></p>
    <p class="note">Jabba lui-même, l'accès depuis Internet et les adresses des outils : <a href="#/reglages?r=serveur">Réglages</a>.</p>`;
  loadUsage();
  const reloadPage = () => pages.outils().catch(showError);
  bindAntivirus(reloadPage);
  bindCustomTool(reloadPage);
  bindToolMenus(content, tools, versions, reloadPage);
  const grid = $("#workbench-grid");
  applyArrangement(grid, savedOrder, { pausedLast: true }); // en pause : après ceux qui tournent
  bindOrdering($("#arrange-workbench"), [{ grid, screen: "workbench" }]);
  const extras = mine.some((item) => item.id === "antivirus") ? {} : { antivirus: antivirusOfferHtml() };
  bindCatalog({ grid, offers: $("#add-tools"), extras, favorites: favorites.tools }, reloadPage, (catalogTools) => {
    bindToolMenus(content, catalogTools, versions, reloadPage);
    bindStars(grid); // l'étoile des outils de l'appli (Mémoire d'atelier, Vidéothèque)
    bindAntivirus(reloadPage); // l'offre de l'antivirus arrive avec les autres
    applyArrangement(grid, savedOrder, { pausedLast: true }); // les outils de l'appli arrivent après : ils prennent leur place aussi
    refreshNav(); // un outil ajouté ou retiré : le menu suit
  });
  $("#check-versions").onclick = (event) => checkVersions(event, reloadPage);
  loadPendingBadge();
  bindStars(content);
  content
    .querySelectorAll("[data-toggle]")
    .forEach((element) =>
      element.addEventListener("click", () => toggleTool(tools.find((item) => item.id === element.dataset.toggle))),
    );
  content.querySelectorAll("[data-action]").forEach((element) =>
    element.addEventListener("click", () =>
      runToolAction(
        tools.find((item) => item.id === element.dataset.id),
        element.dataset.action,
        reloadPage,
      ),
    ),
  );
};

/** Le curseur : en pause (après confirmation) ou de nouveau en marche. */
async function toggleTool(item) {
  const resume = item.state === "stopped";
  if (
    !resume &&
    !(await confirmAction({
      title: t`Mettre ${item.name} en pause ?`,
      text: t(
        "Il ne sera plus accessible, sur aucun appareil, jusqu'à ce que tu le remettes en marche. Il ne consomme plus rien, et ses réglages et ses données sont gardés.",
      ),
      confirmLabel: t("Mettre en pause"),
    }))
  )
    return;
  content.querySelectorAll("[data-toggle],[data-action]").forEach((element) => (element.disabled = true));
  try {
    await followTask(
      await api(`/api/tools/${encodeURIComponent(item.id)}/${resume ? "start" : "stop"}`, { method: "POST" }),
    );
  } catch (error) {
    toast(error.message, true);
  }
  if (location.hash.startsWith("#/outils")) pages.outils().catch(showError);
}

// Ouvrir un outil dans l'appli, sans passer par le navigateur.
pages.ouvrir = async (params) => {
  const tools = await api("/api/tools");
  const item = tools.find((item) => item.id === params.get("outil"));
  if (item && !item.link && item.port_https) item.link = `https://${location.hostname}:${item.port_https}`;
  if (!item || !item.link) throw new Error(t("Outil introuvable ou désactivé."));
  document.body.classList.add("fullscreen");
  content.innerHTML = t`
    <div class="toolbar">
      <a class="btn btn-small" href="#/outils">← Établi</a>
      <span class="tool-title">${toolIcon(item, 24)}<strong>${escapeHtml(item.name)}</strong></span>
      <a class="btn btn-small" href="${escapeHtml(item.link)}" target="_blank" rel="noopener">Navigateur ↗</a>
    </div>
    <iframe class="tool-frame" src="${escapeHtml(item.link)}" title="${escapeHtml(item.name)}" allow="fullscreen; autoplay; clipboard-write" allowfullscreen></iframe>
    <p class="note help-frame">Page blanche ? Utilise « Navigateur ↗ » en haut à droite.</p>`;
};

/** L'étoile d'une carte : pleine, l'outil est dans les Favoris (en tête du menu et de l'accueil). */
function bindStars(container) {
  container.querySelectorAll("[data-favorite-tool]").forEach((button) => {
    button.onclick = async () => {
      const favorite = button.getAttribute("aria-pressed") !== "true";
      const id = button.dataset.favoriteTool;
      const name = button.closest("[data-card]")?.querySelector("h2")?.textContent || id;
      try {
        await api("/api/tools-favorites", { method: "POST", json: { id, favorite } });
        button.setAttribute("aria-pressed", String(favorite));
        button.setAttribute("aria-label", favorite ? t`Retirer ${name} des favoris` : t`Ajouter ${name} aux favoris`);
        toast(favorite ? t`${name} est dans tes favoris` : t`${name} n'est plus dans tes favoris`);
        refreshNav(); // les favoris passent en tête du menu
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
}

// Consommation de chaque outil : arrive un peu après (docker stats prend 1 à 2 secondes).
function loadUsage() {
  api("/api/tools-usage")
    .then((usage) => {
      content.querySelectorAll("[data-usage]").forEach((element) => {
        const measured = usage[element.dataset.usage];
        if (!measured) return;
        element.textContent = t`Mémoire ${formatBytes(measured.memory)} · processeur ${String(measured.cpu).replace(".", ",")} %`;
      });
    })
    .catch(() => {});
}

// Inscriptions Nextcloud en attente : une pastille sur « Comptes ».
function loadPendingBadge() {
  if (!$("#cloud-pending-list")) return;
  api("/api/cloud/pending")
    .then((result) => {
      const element = $("#cloud-pending-list");
      if (element && result.pending) {
        element.textContent = result.pending;
        element.hidden = false;
      }
    })
    .catch(() => {});
}

// « Vérifier maintenant » : chercher tout de suite les nouvelles versions des outils.
async function checkVersions(event, reloadPage) {
  event.target.disabled = true;
  try {
    await api("/api/tools-versions/check", { method: "POST" });
  } catch (error) {
    toast(error.message, true);
  }
  reloadPage();
}
