// Fichiers : la liste d'un dossier — tri et affichage (liste ou grille) gardés pour chaque dossier, les lignes,
// les tuiles, la barre « Trier par / Liste / Grille ». Utilisé par l'écran Fichiers (pages/files.js).
//
// Sommaire :
//   partagé : readViewPreferences, sortEntries, toolsListHtml, listingHtml, bindViewChoices
//   interne : SORT_OPTIONS, DEFAULT_VIEW, collator, OLD_SORT_KEYS, OLD_VIEWS, fromOldNames, saveViewPreferences,
//             checkboxHtml, nameLinkHtml, dropTarget, rowHtml, tileHtml, sortHeaderHtml
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes, formatWhen } from "../core/format.js";
import { t } from "../core/i18n.js";
import { downloadUrl, entryIcon } from "./viewer.js";

const SORT_OPTIONS = [
  ["name", 1, t("Nom (A → Z)")],
  ["name", -1, t("Nom (Z → A)")],
  ["modified", -1, t("Date (récent d'abord)")],
  ["modified", 1, t("Date (ancien d'abord)")],
  ["size", -1, t("Taille (gros d'abord)")],
  ["size", 1, t("Taille (petit d'abord)")],
];
const DEFAULT_VIEW = { view: "list", sort: "name", direction: 1 };
const collator = new Intl.Collator("fr", { numeric: true, sensitivity: "base" });

export function readViewPreferences(path) {
  try {
    const saved = JSON.parse(localStorage.getItem("jabba-vue:" + path) || "null") || {};
    return { ...DEFAULT_VIEW, ...fromOldNames(saved) };
  } catch (_) {
    return { ...DEFAULT_VIEW };
  }
}
// Choix gardés avant la 0.17 (vue, tri, sens) ou la 0.18 (liste, grille) : noms français, à relire une fois.
const OLD_SORT_KEYS = { nom: "name", taille: "size", modifie: "modified" };
const OLD_VIEWS = { liste: "list", grille: "grid" };
function fromOldNames(saved) {
  if (!("vue" in saved || "tri" in saved || "sens" in saved))
    return { ...saved, view: OLD_VIEWS[saved.view] || saved.view };
  return { view: OLD_VIEWS[saved.vue] || "list", sort: OLD_SORT_KEYS[saved.tri] || "name", direction: saved.sens || 1 };
}
function saveViewPreferences(path, preferences) {
  try {
    localStorage.setItem("jabba-vue:" + path, JSON.stringify(preferences));
  } catch (_) {
    /* navigation privée : le choix vaut pour cette visite seulement */
  }
}

// Les dossiers restent toujours en haut, comme dans l'explorateur de fichiers.
export function sortEntries(list, key, direction) {
  const value = (entry) =>
    key === "size" ? entry.size || 0 : key === "modified" ? Date.parse(entry.modified) || 0 : entry.name;
  return [...list].sort((a, b) => {
    if (a.folder !== b.folder) return a.folder ? -1 : 1;
    const compared =
      key === "name" ? collator.compare(a.name, b.name) : value(a) - value(b) || collator.compare(a.name, b.name);
    return compared * direction;
  });
}

const checkboxHtml = (item, index) =>
  t`<input type="checkbox" class="checkbox" data-choice="${index}" aria-label="Sélectionner ${escapeHtml(item.name)}">`;
const nameLinkHtml = (item, index, link) =>
  item.folder
    ? `<a href="${link(item.path)}">${escapeHtml(item.name)}</a>`
    : `<a href="${downloadUrl(item.path)}" data-open="${index}">${escapeHtml(item.name)}</a>`;
const dropTarget = (item) => (item.folder && item.writable ? ` data-folder="${escapeHtml(item.path)}"` : "");

function rowHtml(item, index, link) {
  return t`
        <div class="row item" data-i="${index}"${dropTarget(item)}>
          <span class="name">${checkboxHtml(item, index)}${entryIcon(item)}
            <span>${nameLinkHtml(item, index, link)}
            <span class="mobile-detail">${formatBytes(item.size)} · ${formatWhen(item.modified)}</span></span></span>
          <span class="grey col-wide">${formatBytes(item.size)}</span>
          <span class="grey col-wide">${formatWhen(item.modified)}</span>
          <button class="btn-menu" type="button" aria-label="Actions pour ${escapeHtml(item.name)}">•••</button>
        </div>`;
}

function tileHtml(item, index, link) {
  return t`
        <div class="file-tile item" data-i="${index}"${dropTarget(item)}>
          ${checkboxHtml(item, index)}
          <span class="tile-preview">${entryIcon(item, 256)}</span>
          <span class="file-tile-name">${nameLinkHtml(item, index, link)}</span>
          <span class="note">${item.folder ? t("Dossier") : formatBytes(item.size)}</span>
          <button class="btn-menu" type="button" aria-label="Actions pour ${escapeHtml(item.name)}">•••</button>
        </div>`;
}

function sortHeaderHtml(preferences, key, label, extraClass = "") {
  const active = preferences.sort === key;
  return t`<span class="${extraClass}"><button class="sort${active ? " active" : ""}" type="button" data-sort="${key}" aria-label="Trier par ${label.toLowerCase()}${active ? (preferences.direction === 1 ? t(", ordre croissant") : t(", ordre décroissant")) : ""}">${label}${active ? (preferences.direction === 1 ? " ↑" : " ↓") : ""}</button></span>`;
}

// La barre sous le fil d'Ariane : tri, liste ou grille, tout sélectionner.
export function toolsListHtml(preferences, count) {
  const grid = preferences.view === "grid";
  return t`<div class="tools-list">
      <label class="sort-choice"><span>Trier par</span>
        <select id="sort" aria-label="Trier par">${SORT_OPTIONS.map(([key, sens, label]) => `<option value="${key}:${sens}"${preferences.sort === key && preferences.direction === sens ? " selected" : ""}>${label}</option>`).join("")}</select></label>
      <div class="view-toggle" role="group" aria-label="Affichage">
        <button class="btn btn-small${grid ? "" : " active"}" type="button" data-view="list" aria-pressed="${!grid}">Liste</button>
        <button class="btn btn-small${grid ? " active" : ""}" type="button" data-view="grid" aria-pressed="${grid}">Grille</button>
      </div>
      ${count ? t`<button class="btn btn-small" type="button" id="select-all">Tout sélectionner</button>` : ""}
    </div>`;
}

// Le contenu du dossier, en liste (avec ses titres de colonnes) ou en grille.
export function listingHtml(entries, preferences, link) {
  const grid = preferences.view === "grid";
  return `${grid ? "" : `<div class="row titles">${sortHeaderHtml(preferences, "name", t("Nom"))}${sortHeaderHtml(preferences, "size", t("Taille"), "col-wide")}${sortHeaderHtml(preferences, "modified", t("Modifié"), "col-wide")}<span></span></div>`}
      ${
        entries.length
          ? grid
            ? `<div class="files-grid">${entries.map((item, index) => tileHtml(item, index, link)).join("")}</div>`
            : entries.map((item, index) => rowHtml(item, index, link)).join("")
          : t`<div class="empty">Ce dossier est vide.</div>`
      }`;
}

// Tri et affichage, mémorisés pour ce dossier.
export function bindViewChoices(path, preferences, reload) {
  const savePreference = (change) => {
    saveViewPreferences(path, { ...preferences, ...change });
    reload();
  };
  content.querySelectorAll("[data-sort]").forEach((button) => {
    button.onclick = () =>
      savePreference({
        sort: button.dataset.sort,
        direction:
          preferences.sort === button.dataset.sort ? -preferences.direction : button.dataset.sort === "name" ? 1 : -1,
      });
  });
  $("#sort").onchange = (event) => {
    const [key, sens] = event.target.value.split(":");
    savePreference({ sort: key, direction: +sens });
  };
  content.querySelectorAll("[data-view]").forEach((button) => {
    button.onclick = () => savePreference({ view: button.dataset.view });
  });
}
