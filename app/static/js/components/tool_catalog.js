// Établi : la mémoire du serveur, et « Ajouter un outil » : ceux qu'on installe d'un bouton (Vaultwarden,
// Immich, Time Machine, Mémoire d'atelier…), rangés par usage (fichiers fixés côté serveur, host/catalog.py).
// Une fois installé, l'outil rejoint « Mes outils » (tool_card.js) : son curseur le met en pause ou le
// relance, sans jamais toucher à ses données ; « Désinstaller » est dans son menu « ••• ».
//
// Sommaire :
//   partagé : memoryBarHtml, memoryBannerHtml, bindCatalog
//   interne : GROUPS, offerCardHtml, offersHtml, enable
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { formatBytes } from "../core/format.js";
import { t } from "../core/i18n.js";
import { followTask } from "../core/tasks.js";
import { toolIcon } from "../pages/home.js";
import { toolCardHtml } from "./tool_card.js";
import { toolMenuHtml } from "./tool_menu.js";

const LOW_MEMORY = 0.5 * 1024 ** 3; // en dessous, le serveur risque de ramer

/** La barre de mémoire : la part des outils, le reste du système, puis ce qui est libre. */
export function memoryBarHtml(memory) {
  const percent = (bytes) => Math.max(0, Math.min(100, (bytes / (memory.total || 1)) * 100)).toFixed(1);
  const system = Math.max(memory.used - memory.tools, 0);
  return `<div class="memory-bar" role="img" aria-label="${escapeHtml(t`${formatBytes(memory.used)} utilisés sur ${formatBytes(memory.total)}`)}">
      <span class="tools-part" style="width:${percent(memory.tools)}%"></span><span class="system-part" style="width:${percent(system)}%"></span>
    </div>
    <div class="memory-legend"><span><i class="tools-part"></i>${escapeHtml(t("Outils"))}</span><span><i class="system-part"></i>${escapeHtml(t("Système"))}</span><span><i></i>${escapeHtml(t("Libre"))}</span></div>`;
}

export function memoryBannerHtml() {
  return '<div id="workbench-memory" class="note workbench-memory"></div>';
}

// « Ajouter un outil » : les outils pas encore installés, rangés par usage.
const GROUPS = [
  [t("Fichiers et souvenirs"), ["papiers", "photos", "nextcloud", "immich"]],
  [t("Films et séries"), ["videotheque", "jellyfin"]],
  [t("Atelier et maison"), ["atelier", "courses", "taches"]],
  [t("Sécurité"), ["vaultwarden", "adguard-home", "antivirus"]],
  [t("Sauvegarde"), ["time-machine"]],
  [t("Veille"), ["veille"]],
];

/** Un outil pas encore installé : ce qu'il fait, ce qu'il prendrait en mémoire, et « Ajouter » (le même mot
 * pour tous ; la ligne grise dit si c'est intégré à Jabba ou ce que ça prend en mémoire). */
function offerCardHtml(tool, memory) {
  const remaining = memory.free - tool.memory;
  const tooMuch = !tool.built_in && remaining < LOW_MEMORY;
  const cost = tool.built_in
    ? t("Intégré à Jabba : ne prend rien de plus.")
    : tooMuch
      ? t`Prend environ ${formatBytes(tool.memory)} : il n'en resterait que ${formatBytes(Math.max(remaining, 0))}. Mets d'abord un autre outil en pause.`
      : t`Prend environ ${formatBytes(tool.memory)} de mémoire : il en resterait ${formatBytes(remaining)}.`;
  return `<article class="card pad tool offer" data-offer="${escapeHtml(tool.id)}">
      <div class="top"><div class="tool-title">${toolIcon({ id: tool.id, name: tool.name })}<div><h2>${escapeHtml(tool.name)}</h2><div class="role">${escapeHtml(tool.role)}</div></div></div>
      <div class="top-right">${toolMenuHtml(tool)}</div></div>
      <div class="offer-footer"><p class="note${tooMuch ? " memory-alert" : ""}">${cost}</p>
      <button class="btn btn-primary" type="button" data-enable="${escapeHtml(tool.id)}"${tooMuch ? " disabled" : ""}>${escapeHtml(t("Ajouter"))}</button></div>
      <div class="tool-panel" data-panel="${escapeHtml(tool.id)}" hidden></div>
    </article>`;
}

/** Les offres rangées par usage ; `extras` : des cartes déjà prêtes, par identifiant (l'antivirus). */
function offersHtml(off, memory, extras) {
  const cards = { ...extras };
  off.forEach((tool) => (cards[tool.id] = offerCardHtml(tool, memory)));
  const placed = new Set(GROUPS.flatMap(([, ids]) => ids));
  const others = Object.keys(cards).filter((id) => !placed.has(id));
  return [...GROUPS, [t("Autres"), others]]
    .map(([title, ids]) => {
      const html = ids.filter((id) => cards[id]).map((id) => cards[id]);
      return html.length
        ? `<h3 class="group-title">${escapeHtml(title)}</h3><div class="grid g2">${html.join("")}</div>`
        : "";
    })
    .join("");
}

async function enable(tool, scope, reload) {
  const button = scope.querySelector(`[data-enable="${tool.id}"]`);
  button.disabled = true;
  button.textContent = tool.built_in ? t("Ajout…") : t("Installation…");
  try {
    const task = await api(`/api/workbench/${encodeURIComponent(tool.id)}/install`, {
      method: "POST",
      json: {},
    });
    if (task) await followTask(task); // un outil de l'appli s'ajoute tout de suite
    toast(t`${tool.name} est installé`);
    reload();
  } catch (error) {
    toast(error.message, true);
    button.disabled = false;
    button.textContent = t("Ajouter");
  }
}

/** Remplit l'Établi : les outils de l'appli ajoutés vont dans « Mes outils » (`grid`), les autres dans
 * « Ajouter un outil » (`offers`, avec les cartes déjà prêtes de `extras`) ; puis la ligne de mémoire.
 * `favorites` : les outils favoris, pour l'étoile des outils de l'appli (comme les autres cartes). */
export function bindCatalog({ grid, offers, extras = {}, favorites = [] }, reload, onCards) {
  api("/api/workbench/catalog")
    .then((result) => {
      const memory = result.memory;
      const banner = $("#workbench-memory");
      if (banner)
        banner.innerHTML =
          t`Mémoire du serveur : <strong>${formatBytes(memory.used)}</strong> utilisés sur ${formatBytes(memory.total)}, dont ${formatBytes(memory.tools)} pour les outils. Libre : <strong>${formatBytes(memory.free)}</strong>.` +
          memoryBarHtml(memory);
      if (!grid || !offers) return;
      const builtInOn = result.tools
        .filter((tool) => tool.built_in && tool.installed)
        .map((tool) => ({ ...tool, state: "active", editable: false }));
      const off = result.tools.filter((tool) => !tool.installed);
      grid.insertAdjacentHTML(
        "beforeend",
        builtInOn.map((tool) => toolCardHtml(tool, false, favorites.includes(tool.id))).join(""),
      );
      offers.innerHTML = offersHtml(off, memory, extras);
      offers.querySelectorAll("[data-enable]").forEach((button) => {
        button.onclick = () =>
          enable(
            off.find((tool) => tool.id === button.dataset.enable),
            offers,
            reload,
          );
      });
      if (onCards) onCards([...builtInOn, ...off]);
    })
    .catch(() => {});
}
