// Stock de l'atelier : le panneau d'un arbre à trois niveaux, catégories (avec couleur) ou emplacements.
// Nommer, renommer, ranger (↑ ↓), retirer, et ajouter une branche à l'endroit voulu.
//
// Sommaire :
//   partagé : treeOptions(entries, selected, maxDepth), treePanelHtml(kind, data, open), bindTreePanel(kind, data, send)
//   interne : KINDS, COLOR_NAMES, rowHtml
import { confirmAction } from "./dialogs.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const COLOR_NAMES = {
  green: t("Vert"),
  blue: t("Bleu"),
  orange: t("Orange"),
  purple: t("Violet"),
  red: t("Rouge"),
  yellow: t("Jaune"),
  grey: t("Gris"),
};

// Ce qui change d'un arbre à l'autre : adresse, données, textes.
const KINDS = {
  categories: {
    api: "/api/workshop/stock/categories",
    entries: (data) => data.categories,
    colors: true,
    title: t("Catégories"),
    help: t("Trois niveaux : grande catégorie › catégorie › sous-catégorie. Chaque grande catégorie a sa couleur."),
    field: t("Nouvelle catégorie"),
    example: t("Fraises"),
    top: t("(aucune : grande catégorie)"),
    remove: t("Tout ce qu'elle contient part avec elle. Les articles restent, sans catégorie."),
  },
  places: {
    api: "/api/workshop/stock/places",
    entries: (data) => data.locations,
    colors: false,
    title: t("Emplacements"),
    help: t(
      "Trois niveaux : pièce › meuble › bac (Atelier › Étagère du fond › Bac 3). Chacun a sa page et son étiquette QR.",
    ),
    field: t("Nouvel emplacement"),
    example: t("Étagère du fond"),
    top: t("(aucun : le plus grand, une pièce)"),
    remove: t("Tout ce qu'il contient part avec lui. Les articles restent, sans emplacement."),
  },
};

/** `maxDepth` : 2 pour choisir où ranger une nouvelle branche (pas de 4e niveau). */
export function treeOptions(entries, selected, maxDepth = 3) {
  return entries
    .filter((entry) => entry.depth <= maxDepth)
    .map(
      (entry) =>
        `<option value="${escapeHtml(entry.id)}"${entry.id === selected ? " selected" : ""}>${escapeHtml(entry.path)}</option>`,
    )
    .join("");
}

function rowHtml(kind, entry, colors) {
  const color =
    KINDS[kind].colors && entry.depth === 1
      ? `<select class="btn btn-small" data-color="${escapeHtml(entry.id)}" aria-label="${escapeHtml(t`Couleur de ${entry.name}`)}">${colors
          .map(
            (name) =>
              `<option value="${name}"${name === entry.color ? " selected" : ""}>${escapeHtml(COLOR_NAMES[name])}</option>`,
          )
          .join("")}</select>`
      : "";
  const name =
    kind === "places"
      ? `<a class="link" href="#/atelier?lieu=${encodeURIComponent(entry.id)}">${escapeHtml(entry.name)}</a>`
      : escapeHtml(entry.name);
  return `<li class="setting-row category-row cat-${KINDS[kind].colors ? entry.color : "grey"}" style="--depth:${entry.depth}">
      <span class="category-name">${name}</span>
      <span class="actions">${color}
        <button class="btn btn-small" type="button" data-move="${escapeHtml(entry.id)}" data-direction="up" aria-label="${escapeHtml(t`Monter ${entry.name}`)}">↑</button>
        <button class="btn btn-small" type="button" data-move="${escapeHtml(entry.id)}" data-direction="down" aria-label="${escapeHtml(t`Descendre ${entry.name}`)}">↓</button>
        <button class="btn btn-small" type="button" data-rename="${escapeHtml(entry.id)}">${t("Renommer")}</button>
        <button class="btn btn-small" type="button" data-remove="${escapeHtml(entry.id)}" aria-label="${escapeHtml(t`Retirer ${entry.name}`)}">×</button></span></li>`;
}

export function treePanelHtml(kind, data, open, empty = "") {
  const what = KINDS[kind];
  const entries = what.entries(data);
  const rows = entries.map((entry) => rowHtml(kind, entry, data.colors)).join("");
  return `<section class="card pad tree-panel" id="${kind}-panel"${open ? "" : " hidden"}><h2>${escapeHtml(what.title)}</h2>
      <p class="note">${escapeHtml(what.help)}</p>
      ${rows ? `<ul class="workshop-list">${rows}</ul>` : empty}
      <form class="inline-form" id="${kind}-form">
        <label class="field"><span>${escapeHtml(what.field)}</span><input name="name" required maxlength="80" placeholder="${escapeHtml(what.example)}"></label>
        <label class="field"><span>${t("Dans")}</span><select name="parent"><option value="">${escapeHtml(what.top)}</option>${treeOptions(entries, "", 2)}</select></label>
        <button class="btn" type="submit">${t("Ajouter")}</button>
      </form></section>`;
}

/** `send(url, options, message)` : envoie puis redessine l'écran. */
export function bindTreePanel(kind, data, send) {
  const what = KINDS[kind];
  const panel = $(`#${kind}-panel`);
  const url = (id) => `${what.api}/${encodeURIComponent(id)}`;
  const find = (id) => what.entries(data).find((entry) => entry.id === id);
  $(`#${kind}-form`).onsubmit = (event) => {
    event.preventDefault();
    send(what.api, { method: "POST", json: Object.fromEntries(new FormData(event.target)) }, t("Ajouté"));
  };
  panel.querySelectorAll("[data-color]").forEach((select) => {
    select.onchange = () => send(url(select.dataset.color), { method: "PATCH", json: { color: select.value } });
  });
  panel.querySelectorAll("[data-move]").forEach((button) => {
    button.onclick = () =>
      send(url(button.dataset.move) + "/move", { method: "POST", json: { direction: button.dataset.direction } });
  });
  panel.querySelectorAll("[data-rename]").forEach((button) => {
    const entry = find(button.dataset.rename);
    button.onclick = async () => {
      const name = await confirmAction({
        title: t`Renommer ${entry.name}`,
        field: entry.name,
        confirmLabel: t("Renommer"),
      });
      if (name) send(url(entry.id), { method: "PATCH", json: { name } });
    };
  });
  panel.querySelectorAll("[data-remove]").forEach((button) => {
    const entry = find(button.dataset.remove);
    button.onclick = async () => {
      const ok = await confirmAction({
        title: t`Retirer ${entry.name} ?`,
        text: what.remove,
        confirmLabel: t("Retirer"),
        danger: true,
      });
      if (ok) send(url(entry.id), { method: "DELETE" });
    };
  });
}
