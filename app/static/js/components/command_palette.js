// Recherche partout (⌘K ou Ctrl+K, ou le bouton « Rechercher » du menu) : une seule barre qui trouve les écrans
// et réglages, les fiches du Guide (tout de suite, sans le serveur), puis les papiers, l'atelier, les films
// (/api/find) et les fichiers (/api/search). ↑ ↓ pour choisir, Entrée pour ouvrir, Échap pour fermer.
//
// Sommaire :
//   partagé : bindCommandPalette()
//   interne : SHORTCUTS, fold, matches, screens, guideItems, itemHtml, groupHtml, render, searchServer, move,
//             open, close, ensureDialog, dialog, state
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { t } from "../core/i18n.js";
import { state as appState } from "../core/state.js";
import { topicOrder } from "../guide/topics.js";

// Des actions et écrans qui ne sont pas dans le menu, mais qu'on cherche souvent.
const SHORTCUTS = () => [
  { title: t("Envoyer des fichiers"), href: "#/fichiers", words: t("televerser importer upload") },
  { title: t("Numériser un papier"), href: "#/papiers?numeriser", words: t("scanner scan photo document") },
  { title: t("Notes de frais"), href: "#/papiers?onglet=frais", words: t("facture remboursement") },
  { title: t("Frais kilométriques"), href: "#/papiers?onglet=km", words: t("voiture trajet bareme") },
  { title: t("Ajouter un outil"), href: "#/outils", words: t("installer etabli catalogue") },
  { title: t("Sauvegardes"), href: "#/sauvegardes", words: t("backup restaurer phrase") },
  { title: t("Journal"), href: "#/journal", words: t("historique evenements logs") },
  { title: t("Corbeille"), href: "#/corbeille", words: t("supprimes restaurer") },
  { title: t("Favoris"), href: "#/favoris", words: "etoile" },
  { title: t("Tes fichiers sur tes appareils"), href: "#/connecter", words: t("synchroniser ordinateur telephone") },
  { title: t("Admins de Jabba"), href: "#/utilisateurs", words: t("inviter comptes admin") },
  { title: t("Réglages › Moi"), href: "#/reglages?r=moi", words: t("apparence theme signature paraphe") },
  {
    title: t("Réglages › Sécurité"),
    href: "#/reglages?r=securite",
    words: t("mes codes mot de passe double verification"),
  },
  { title: t("Réglages › Alertes"), href: "#/reglages?r=alertes", words: t("notifications surveillance") },
  { title: t("Réglages › Serveur"), href: "#/reglages?r=serveur", words: t("heures de travail redemarrage demenager") },
  { title: t("Réglages › Internet"), href: "#/reglages?r=internet", words: t("domaine adresses tailscale") },
];

const state = { items: [], index: 0, query: "", timer: null, serial: 0 };
let dialog = null;

const fold = (text) =>
  String(text || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "");

function matches(query, ...texts) {
  const haystack = fold(texts.join(" "));
  return fold(query)
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}

/** Les écrans du menu (tels qu'affichés, donc seulement ceux de ce compte) et les raccourcis. */
function screens(query) {
  const menu = [...document.querySelectorAll(".sidebar a[data-page]")].map((link) => ({
    title: link.textContent.trim(),
    href: link.getAttribute("href"),
    words: "",
  }));
  return [...menu, ...SHORTCUTS()]
    .filter((item) => matches(query, item.title, item.words))
    .slice(0, 6)
    .map((item) => ({ title: item.title, detail: "", href: item.href }));
}

function guideItems(query) {
  return topicOrder()
    .filter((topic) => matches(query, topic.title, topic.intro, topic.steps.join(" ")))
    .slice(0, 4)
    .map((topic) => ({ title: topic.title, detail: topic.category.title, href: `#/aide?f=${topic.id}` }));
}

function itemHtml(item, index) {
  return `<a class="palette-item" role="option" id="palette-${index}" href="${escapeHtml(item.href)}" aria-selected="${index === state.index}"><span>${escapeHtml(item.title)}</span>${item.detail ? `<span class="note">${escapeHtml(item.detail)}</span>` : ""}</a>`;
}

function groupHtml(group, start) {
  return `<div class="palette-group" role="group" aria-label="${escapeHtml(group.title)}"><p class="palette-title">${escapeHtml(group.title)}</p>${group.items.map((item, offset) => itemHtml(item, start + offset)).join("")}</div>`;
}

function render(groups, searching) {
  state.items = groups.flatMap((group) => group.items);
  state.index = Math.min(state.index, Math.max(0, state.items.length - 1));
  let start = 0;
  const html = groups
    .map((group) => {
      const part = groupHtml(group, start);
      start += group.items.length;
      return part;
    })
    .join("");
  const list = dialog.querySelector(".palette-results");
  const empty = state.query.length < 2 ? t("Tape au moins 2 lettres.") : t("Rien trouvé.");
  list.innerHTML =
    html + (searching ? `<p class="note palette-wait">${escapeHtml(t("Recherche dans tes données…"))}</p>` : "") ||
    `<p class="note palette-wait">${escapeHtml(empty)}</p>`;
  dialog
    .querySelector("input")
    .setAttribute("aria-activedescendant", state.items.length ? `palette-${state.index}` : "");
}

// Les groupes trouvés sans le serveur, tout de suite ; puis les données (papiers, atelier, films, fichiers).
async function searchServer(query, local) {
  const serial = ++state.serial;
  const [found, files] = await Promise.all([
    api("/api/find?q=" + encodeURIComponent(query)).catch(() => ({ groups: [] })),
    api("/api/search?q=" + encodeURIComponent(query)).catch(() => ({ items: [] })),
  ]);
  if (serial !== state.serial || !dialog.open) return;
  const parent = (path) => path.split("/").slice(0, -1).join("/") || "/";
  const fileItems = files.items.slice(0, 5).map((item) => ({
    title: item.name,
    detail: parent(item.path),
    href: "#/fichiers?chemin=" + encodeURIComponent(item.folder ? item.path : parent(item.path)),
  }));
  if (files.items.length > 5)
    fileItems.push({
      title: t`Tous les fichiers pour « ${query} »`,
      detail: "",
      href: "#/fichiers?q=" + encodeURIComponent(query),
    });
  const groups = [...local, ...found.groups, ...(fileItems.length ? [{ title: t("Fichiers"), items: fileItems }] : [])];
  render(groups, false);
}

function search() {
  const query = dialog.querySelector("input").value.trim();
  state.query = query;
  state.index = 0;
  clearTimeout(state.timer);
  if (query.length < 2) return render([], false);
  const local = [
    { title: t("Aller à"), items: screens(query) },
    { title: t("Guide"), items: guideItems(query) },
  ].filter((group) => group.items.length);
  render(local, true);
  state.timer = setTimeout(() => searchServer(query, local), 220);
}

function move(step) {
  if (!state.items.length) return;
  state.index = (state.index + step + state.items.length) % state.items.length;
  dialog
    .querySelectorAll(".palette-item")
    .forEach((item, index) => item.setAttribute("aria-selected", String(index === state.index)));
  dialog.querySelector(`#palette-${state.index}`)?.scrollIntoView({ block: "nearest" });
  dialog.querySelector("input").setAttribute("aria-activedescendant", `palette-${state.index}`);
}

function close() {
  if (dialog?.open) dialog.close();
}

function ensureDialog() {
  if (dialog) return dialog;
  dialog = document.createElement("dialog");
  dialog.className = "palette";
  dialog.setAttribute("aria-label", t("Recherche partout"));
  dialog.innerHTML = t`<label class="palette-field">${icon("search", 20)}<input type="search" role="combobox" aria-expanded="true" aria-controls="palette-results" aria-autocomplete="list" autocomplete="off" placeholder="${escapeHtml(t("Chercher un écran, un papier, un fichier, un film…"))}"><button class="palette-close" type="button" data-palette-close aria-label="${escapeHtml(t("Fermer la recherche (Échap)"))}"><kbd>Échap</kbd><span aria-hidden="true">✕</span></button></label>
    <div class="palette-results" id="palette-results" role="listbox"></div>`;
  document.body.append(dialog);
  const input = dialog.querySelector("input");
  input.addEventListener("input", search);
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      move(event.key === "ArrowDown" ? 1 : -1);
    } else if (event.key === "Enter" && state.items[state.index]) {
      event.preventDefault();
      location.hash = state.items[state.index].href;
      close();
    }
  });
  // Échap ferme, même dans une fenêtre d'appli où le champ de recherche garde la touche pour lui (il se vidait
  // au lieu de fermer) ; le bouton « Échap » ferme aussi au clic.
  dialog.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation(); // la touche est pour la fenêtre, pas pour l'écran derrière (sélection, menus…)
      close();
    }
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog || event.target.closest("[data-palette-close]")) close(); // un clic à côté ferme
    if (event.target.closest(".palette-item")) close();
  });
  return dialog;
}

function open() {
  if (!appState.me || appState.me.mode !== "admin") return;
  ensureDialog();
  if (dialog.open) return;
  dialog.showModal();
  const input = dialog.querySelector("input");
  input.select();
  search();
}

/** ⌘K / Ctrl+K partout, et les boutons [data-palette] (menu, Plus). */
export function bindCommandPalette() {
  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      open();
    }
  });
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-palette]")) {
      event.preventDefault();
      open();
    }
  });
}
