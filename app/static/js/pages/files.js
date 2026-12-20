// Écran Fichiers : parcourir, chercher, envoyer, déplacer, supprimer (la Corbeille : pages/trash.js).
//
// Sommaire :
//   partagé : pages.fichiers (écran)
//   interne : moreActions, openEntry, readViewPreferences, fromOldNames, saveViewPreferences, sortEntries, rowHtml, tileHtml, searchBarHtml, wireSearch, showSearchResults, filesHistory, rememberFolder, goInHistory, navigationBarHtml, locationsCache, readLocations, locationPickerHtml, checkboxHtml, nameLinkHtml, dropTarget
import { bindMenus, menuHtml } from "../components/card_menu.js";
import { confirmAction, dialogElement, toast } from "../components/dialogs.js";
import { attachSelection, toggleAll, SHORTCUTS } from "../components/file_selection.js";
import { publicModeOpen } from "../components/public_mode_card.js";
import { enableDrop } from "../components/drop_targets.js";
import { droppedItems, pickedItems, uploadItems } from "../components/folder_upload.js";
import { kindOf, entryIcon, downloadUrl, openViewer } from "../components/viewer.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes, formatWhen } from "../core/format.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";
import { toggleFavorite, folderLink } from "./home.js";
import { t } from "../core/i18n.js";

function openEntry(list, index) {
  const entry = list[index];
  if (entry.folder) location.hash = folderLink(entry.path);
  else if (kindOf(entry.name)) openViewer(list, index);
  else location.href = downloadUrl(entry.path);
}

const searchBarHtml = (query = "") => t`<form class="search" id="search-form" role="search">
    <input type="search" name="q" value="${escapeHtml(query)}" placeholder="Chercher un fichier ou un dossier, partout" aria-label="Chercher" autocomplete="off" enterkeyhint="search">
  </form>`;
function wireSearch() {
  const element = $("#search-form");
  if (element)
    element.onsubmit = (event) => {
      event.preventDefault();
      const query = element.q.value.trim();
      if (query.length >= 2) location.hash = "#/fichiers?q=" + encodeURIComponent(query);
    };
}

async function showSearchResults(query) {
  content.innerHTML = t`<div class="header"><div><h1>Recherche</h1><p class="subtitle">« ${escapeHtml(query)} »</p></div></div>${searchBarHtml(query)}${loadingHtml(4)}`;
  wireSearch();
  const data = await api("/api/search?q=" + encodeURIComponent(query));
  const element = data.items;
  content.innerHTML = t`
    <div class="header"><div><h1>Recherche</h1><p class="subtitle">${element.length} résultat${element.length > 1 ? "s" : ""} pour « ${escapeHtml(query)} »</p></div>
      <div class="actions"><a class="btn" href="#/fichiers">← Fichiers</a></div></div>
    ${searchBarHtml(query)}
    <section class="card table" aria-label="Résultats">
      ${
        element.length
          ? element
              .map(
                (item, index) => `
        <div class="row">
          <span class="name">${entryIcon(item)}
            <span><a href="#" data-open="${index}">${escapeHtml(item.name)}</a>
            <span class="path-detail"><a href="${folderLink(item.path.split("/").slice(0, -1).join("/") || "/")}">${escapeHtml(item.path.split("/").slice(0, -1).join("/") || "/")}</a></span></span></span>
          <span class="grey col-wide">${item.folder ? t("Dossier") : formatBytes(item.size)}</span>
          <span class="grey col-wide">${formatWhen(item.modified)}</span>
          <span></span>
        </div>`,
              )
              .join("")
          : t`<div class="empty">Rien trouvé. Essaie un autre mot, ou une partie du nom.</div>`
      }
    </section>
    ${data.full ? "" : t`<p class="note">La recherche s'est arrêtée avant la fin (trop de fichiers). Précise ta recherche.</p>`}`;
  wireSearch();
  content.querySelectorAll("[data-open]").forEach((node) =>
    node.addEventListener("click", (event) => {
      event.preventDefault();
      openEntry(element, +node.dataset.open);
    }),
  );
}

// Historique de navigation dans Fichiers : Précédent / Suivant, comme dans l'explorateur de fichiers.
const filesHistory = { stack: [], pos: -1, skip: null };
function rememberFolder(path) {
  const history = filesHistory;
  if (history.skip !== null && history.stack[history.skip] === path) history.pos = history.skip;
  else if (history.stack[history.pos - 1] === path)
    history.pos -= 1; // retour du navigateur ou de la souris
  else if (history.stack[history.pos + 1] === path) history.pos += 1;
  else if (history.stack[history.pos] !== path) {
    history.stack = history.stack
      .slice(0, history.pos + 1)
      .concat(path)
      .slice(-100);
    history.pos = history.stack.length - 1;
  }
  history.skip = null;
}
function goInHistory(direction) {
  const history = filesHistory;
  const target = history.pos + direction;
  if (target < 0 || target >= history.stack.length) return;
  history.skip = target;
  location.hash = "#/fichiers?chemin=" + encodeURIComponent(history.stack[target]);
}
function navigationBarHtml(path, link, root) {
  const history = filesHistory;
  const parent = "/" + path.split("/").filter(Boolean).slice(0, -1).join("/");
  return t`<div class="files-nav" role="group" aria-label="Navigation">
    <button class="btn btn-small" id="nav-prev" title="Précédent (⌘[)" aria-label="Précédent"${history.pos > 0 ? "" : " disabled"}>‹</button>
    <button class="btn btn-small" id="nav-next" title="Suivant (⌘])" aria-label="Suivant"${history.pos < history.stack.length - 1 ? "" : " disabled"}>›</button>
    ${
      path !== "/"
        ? t`<a class="btn btn-small" href="${link(parent)}" title="Dossier parent (⌘↑)">↑ Dossier parent</a>
    <a class="btn btn-small" href="${link("/")}" title="Revenir au début">⌂ ${escapeHtml(root)}</a>`
        : ""
    }
  </div>`;
}
document.addEventListener("keydown", (event) => {
  if (
    !location.hash.startsWith("#/fichiers") ||
    location.hash.includes("q=") ||
    dialogElement.open ||
    /INPUT|TEXTAREA|SELECT/.test(event.target.tagName)
  )
    return;
  const command = event.metaKey || event.ctrlKey;
  if ((command && event.key === "[") || (event.altKey && event.key === "ArrowLeft")) {
    event.preventDefault();
    goInHistory(-1);
  } else if ((command && event.key === "]") || (event.altKey && event.key === "ArrowRight")) {
    event.preventDefault();
    goInHistory(1);
  } else if (command && event.key === "ArrowUp") {
    event.preventDefault();
    const hours = $("#nav-fichiers-parent");
    if (hours) location.hash = hours.getAttribute("href");
  }
});

// Emplacements où naviguer : Mes fichiers, puis chaque espace et chaque disque branché.
const locationsCache = { t: 0, v: null };
async function readLocations() {
  if (locationsCache.v && Date.now() - locationsCache.t < 30000) return locationsCache.v;
  try {
    const data = await api("/api/home/folders");
    locationsCache.v = data.essentials;
    locationsCache.t = Date.now();
  } catch (_) {
    locationsCache.v = locationsCache.v || [];
  }
  return locationsCache.v;
}
function locationPickerHtml(list, path, link) {
  if (!list || list.length < 2) return "";
  const active = [...list].filter(
    (item) => item.path !== "/" && (path === item.path || path.startsWith(item.path + "/")),
  )[0];
  return t`<nav class="slots" aria-label="Emplacement">${list
    .map((item) => {
      const selected = active ? active === item : item.path === "/";
      const icon = item.type === "disk" ? "ic-disk" : item.type === "root" ? "ic-home" : "ic-folder";
      return `<a class="slot-chip${selected ? " active" : ""}" href="${link(item.path)}"${selected ? ' aria-current="true"' : ""}><span class="${icon}" aria-hidden="true"></span>${escapeHtml(item.name)}</a>`;
    })
    .join("")}</nav>`;
}

// ------------------------------------------------------------ liste : tri, affichage, éléments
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

function readViewPreferences(path) {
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
function sortEntries(list, key, direction) {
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

/** Le menu « ••• » de l'en-tête : ce qui sert moins souvent (une seule action principale reste en vue). */
function moreActions(data, path) {
  const mobile = "only-mobile"; // sur ordinateur, ceux-là ont leur bouton à l'écran
  return [
    data.writable ? { action: "new-folder", text: t("Nouveau dossier"), className: mobile } : null,
    path !== "/"
      ? {
          action: "favorite",
          text: data.favorite ? t("★ Retirer des favoris") : t("☆ Mettre en favori"),
          className: mobile,
        }
      : null,
    data.items.length ? { action: "select-all", text: t("Tout sélectionner"), className: mobile } : null,
    data.writable ? { action: "upload-folder", text: t("Envoyer un dossier") } : null,
    { action: "devices", text: t("Sur mes appareils") },
    { action: "trash", text: t("Corbeille") },
    data.nextcloud_link ? { action: "nextcloud", text: t("Ouvrir dans Nextcloud ↗") } : null,
    { action: "keyboard", text: t("Raccourcis clavier"), className: "only-desktop" },
  ].filter(Boolean);
}

pages.fichiers = async (params) => {
  if (params.get("q")) return showSearchResults(params.get("q"));
  const path = params.get("chemin") || "/";
  rememberFolder(path);
  content.innerHTML = t`<div class="header"><div><h1>Fichiers</h1></div></div>${loadingHtml(5)}`;
  const [data, locations] = await Promise.all([api("/api/files?path=" + encodeURIComponent(path)), readLocations()]);
  const parts = path.split("/").filter(Boolean);
  const link = (item) => "#/fichiers?chemin=" + encodeURIComponent(item);
  const thread = [
    `<a href="${link("/")}"${data.source === "disk" ? "" : ' data-path="/"'}>${data.source === "disk" ? t("Serveur") : t("Nextcloud")}</a>`,
  ]
    .concat(
      parts.map((value, index) =>
        index === parts.length - 1
          ? `<strong>${escapeHtml(value)}</strong>`
          : `<a href="${link("/" + parts.slice(0, index + 1).join("/"))}" data-path="${escapeHtml("/" + parts.slice(0, index + 1).join("/"))}">${escapeHtml(value)}</a>`,
      ),
    )
    .join('<span class="sep">/</span>');
  const title = parts.length ? parts[parts.length - 1] : t("Fichiers");
  const preferences = readViewPreferences(path);
  const entries = sortEntries(data.items, preferences.sort, preferences.direction);
  const grid = preferences.view === "grid";
  const sortHeader = (key, label, extraClass = "") => {
    const active = preferences.sort === key;
    return t`<span class="${extraClass}"><button class="sort${active ? " active" : ""}" type="button" data-sort="${key}" aria-label="Trier par ${label.toLowerCase()}${active ? (preferences.direction === 1 ? t(", ordre croissant") : t(", ordre décroissant")) : ""}">${label}${active ? (preferences.direction === 1 ? " ↑" : " ↓") : ""}</button></span>`;
  };
  content.innerHTML = t`
    <div class="header">
      <div><h1>${escapeHtml(title)}${data.writable ? "" : t('<span class="read-only">Lecture seule</span>')}</h1>
        <p class="subtitle">${data.source === "disk" ? t("Disque du serveur (Nextcloud désactivé)") : t("Ton Nextcloud · synchronisé avec ton téléphone et ton ordinateur")}</p></div>
      <div class="actions files-actions">
        ${path !== "/" ? `<button class="btn" id="star" aria-pressed="${data.favorite}">${data.favorite ? t("★ Favori") : t("☆ Favori")}</button>` : ""}
        ${data.writable ? t`<button class="btn" id="new">Nouveau dossier</button><button class="btn btn-primary" id="upload">Envoyer des fichiers</button>` : ""}
        ${menuHtml("files-more", t("Autres actions"), moreActions(data, path))}
      </div>
    </div>
    ${searchBarHtml()}
    ${locationPickerHtml(locations, path, link)}
    <div class="nav-row">${navigationBarHtml(path, link, data.source === "disk" ? t("Serveur") : t("Nextcloud"))}
    <nav class="breadcrumb" aria-label="Emplacement">${thread}</nav>
    <div class="tools-list">
      <label class="sort-choice"><span>Trier par</span>
        <select id="sort" aria-label="Trier par">${SORT_OPTIONS.map(([key, sens, label]) => `<option value="${key}:${sens}"${preferences.sort === key && preferences.direction === sens ? " selected" : ""}>${label}</option>`).join("")}</select></label>
      <div class="view-toggle" role="group" aria-label="Affichage">
        <button class="btn btn-small${grid ? "" : " active"}" type="button" data-view="list" aria-pressed="${!grid}">Liste</button>
        <button class="btn btn-small${grid ? " active" : ""}" type="button" data-view="grid" aria-pressed="${grid}">Grille</button>
      </div>
      ${entries.length ? t`<button class="btn btn-small" type="button" id="select-all">Tout sélectionner</button>` : ""}
    </div></div>
    <dl class="shortcuts" id="shortcuts" hidden>${SHORTCUTS.map(([keys, label]) => `<dt><kbd>${escapeHtml(keys)}</kbd></dt><dd>${escapeHtml(label)}</dd>`).join("")}</dl>
    <section class="card table${grid ? " vue-grille" : ""}" aria-label="Contenu du dossier">
      ${grid ? "" : `<div class="row titles">${sortHeader("name", t("Nom"))}${sortHeader("size", t("Taille"), "col-wide")}${sortHeader("modified", t("Modifié"), "col-wide")}<span></span></div>`}
      ${
        entries.length
          ? grid
            ? `<div class="files-grid">${entries.map((item, index) => tileHtml(item, index, link)).join("")}</div>`
            : entries.map((item, index) => rowHtml(item, index, link)).join("")
          : t`<div class="empty">Ce dossier est vide.</div>`
      }
      ${data.writable ? t`<div class="drop-zone" id="drop-zone">Glisse des fichiers ou des dossiers ici pour les envoyer dans « ${escapeHtml(title)} »</div>` : ""}
    </section>
    <input type="file" id="choices" multiple hidden>
    <input type="file" id="folder-choice" webkitdirectory multiple hidden>`;

  const reload = () => pages.fichiers(params).catch(showError);
  $("#nav-prev").onclick = () => goInHistory(-1);
  $("#nav-next").onclick = () => goInHistory(1);
  const parentLink = content.querySelector(".files-nav a");
  if (parentLink) parentLink.id = "nav-fichiers-parent";
  wireSearch();
  const openAt = (index) => {
    const entry = entries[index];
    if (entry.folder) location.hash = link(entry.path);
    else if (kindOf(entry.name)) openViewer(entries, index);
    else location.href = downloadUrl(entry.path);
  };
  content.querySelectorAll("[data-open]").forEach((element) =>
    element.addEventListener("click", (event) => {
      const entry = entries[+element.dataset.open];
      if (kindOf(entry.name)) {
        event.preventDefault();
        openViewer(entries, +element.dataset.open);
      }
    }),
  );
  // Tri et affichage, mémorisés pour ce dossier.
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
  bindMenus(content.querySelector(".files-actions"), (action) => {
    if (action === "upload-folder") $("#folder-choice").click();
    else if (action === "new-folder") $("#new").click();
    else if (action === "favorite") $("#star").click();
    else if (action === "select-all") $("#select-all")?.click();
    else if (action === "keyboard") $("#shortcuts").hidden = !$("#shortcuts").hidden;
    else if (action === "nextcloud") window.open(data.nextcloud_link, "_blank", "noopener");
    else location.hash = { trash: "#/corbeille", devices: "#/connecter" }[action];
  });
  const star = $("#star");
  if (star)
    star.onclick = async () => {
      try {
        await toggleFavorite(path, data.favorite);
      } catch (error) {
        toast(error.message, true);
      }
      reload();
    };
  const send = (items) => uploadItems(path, items, reload);

  if (data.writable) {
    $("#new").onclick = async () => {
      const name = await confirmAction({ title: t("Nouveau dossier"), field: "", confirmLabel: t("Créer") });
      if (!name) return;
      if (/[\\/]/.test(name)) return toast(t("Le nom ne peut pas contenir / ou \\"), true);
      try {
        await api("/api/files/folder", { method: "POST", json: { path: path + "/" + name } });
        toast(t("Dossier créé"));
      } catch (error) {
        toast(error.message, true);
      }
      reload();
    };
    const choices = $("#choices");
    const folderChoice = $("#folder-choice");
    $("#upload").onclick = () => choices.click();
    [choices, folderChoice].forEach((input) => {
      input.onchange = () => {
        send(pickedItems(input.files));
        input.value = "";
      };
    });
    const dropZone = $("#drop-zone");
    const area = $(".table");
    const fromComputer = (event) => event.dataTransfer.types.includes("Files");
    ["dragenter", "dragover"].forEach((value) =>
      area.addEventListener(value, (event) => {
        if (!fromComputer(event)) return; // un glisser depuis la liste vise un dossier, pas cette zone
        event.preventDefault();
        dropZone.classList.add("hover");
      }),
    );
    ["dragleave", "drop"].forEach((value) =>
      area.addEventListener(value, (event) => {
        if (value === "drop" || !area.contains(event.relatedTarget)) dropZone.classList.remove("hover");
      }),
    );
    area.addEventListener("drop", async (event) => {
      if (event.jabbaPris || !fromComputer(event)) return; // déjà pris par un dossier de la liste
      event.preventDefault();
      send(await droppedItems(event.dataTransfer));
    });
  }

  // Glisser sur un dossier de la liste, ou sur le fil d'Ariane : envoi depuis l'ordinateur, ou déplacement.
  content.querySelectorAll(".item[data-folder]").forEach((row) => enableDrop(row, row.dataset.folder, reload));
  if (data.writable)
    content
      .querySelectorAll(".breadcrumb a[data-path]")
      .forEach((crumb) => enableDrop(crumb, crumb.dataset.path, reload));

  const selectAllButton = $("#select-all");
  if (selectAllButton) selectAllButton.onclick = toggleAll;
  attachSelection(entries, {
    folder: data,
    publicOpen: data.source === "nextcloud" && (await publicModeOpen()),
    after: reload,
    open: openAt,
    link,
    addToQuickAccess: async (folderPath) => {
      try {
        await toggleFavorite(folderPath, false);
      } catch (error) {
        toast(error.message, true);
      }
    },
  });
};
