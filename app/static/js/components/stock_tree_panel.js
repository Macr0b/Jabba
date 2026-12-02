// Stock de l'atelier : le panneau d'un arbre à trois niveaux, catégories (avec couleur) ou emplacements.
// Nommer, renommer, ranger (↑ ↓), retirer, et ajouter : on choisit d'abord le niveau (grande catégorie,
// catégorie, sous-catégorie), « Dans » ne propose que le niveau au-dessus ; « + » sur une ligne ajoute dedans.
//
// Sommaire :
//   partagé : treeOptions(entries, selected, maxDepth), treePanelHtml(kind, data, open, empty, extra),
//             bindTreePanel(kind, data, send)
//   interne : KINDS, COLOR_NAMES, rowHtml, chooseLevel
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
    levels: [t("Grande catégorie"), t("Catégorie"), t("Sous-catégorie")],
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
    levels: [t("Pièce"), t("Meuble"), t("Bac")],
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
        ${entry.depth < 3 ? `<button class="btn btn-small" type="button" data-add-in="${escapeHtml(entry.id)}" aria-label="${escapeHtml(t`Ajouter dans ${entry.name}`)}">+</button>` : ""}
        <button class="btn btn-small" type="button" data-move="${escapeHtml(entry.id)}" data-direction="up" aria-label="${escapeHtml(t`Monter ${entry.name}`)}">↑</button>
        <button class="btn btn-small" type="button" data-move="${escapeHtml(entry.id)}" data-direction="down" aria-label="${escapeHtml(t`Descendre ${entry.name}`)}">↓</button>
        <button class="btn btn-small" type="button" data-rename="${escapeHtml(entry.id)}">${t("Renommer")}</button>
        <button class="btn btn-small" type="button" data-remove="${escapeHtml(entry.id)}" aria-label="${escapeHtml(t`Retirer ${entry.name}`)}">×</button></span></li>`;
}

/** `empty` : montré quand l'arbre est vide ; `extra` : montré en dessous de l'arbre dans tous les cas. */
export function treePanelHtml(kind, data, open, empty = "", extra = "") {
  const what = KINDS[kind];
  const entries = what.entries(data);
  const rows = entries.map((entry) => rowHtml(kind, entry, data.colors)).join("");
  return `<section class="card pad tree-panel" id="${kind}-panel"${open ? "" : " hidden"}><h2>${escapeHtml(what.title)}</h2>
      <p class="note">${escapeHtml(what.help)}</p>
      ${rows ? `<ul class="workshop-list">${rows}</ul>` : empty}${extra}
      <form class="inline-form" id="${kind}-form">
        <label class="field"><span>${t("Niveau")}</span><select name="level">${what.levels
          .map((label, index) => `<option value="${index + 1}">${escapeHtml(label)}</option>`)
          .join("")}</select></label>
        <label class="field"><span>${escapeHtml(what.field)}</span><input name="name" required maxlength="80" placeholder="${escapeHtml(what.example)}"></label>
        <label class="field" data-parent-field hidden><span>${t("Dans")}</span><select name="parent">${treeOptions(entries, "", 2)}</select></label>
        <button class="btn" type="submit">${t("Ajouter")}</button>
      </form></section>`;
}

/** Le niveau choisi : « Dans » n'apparaît qu'à partir du 2e niveau, et ne propose que le niveau au-dessus. */
function chooseLevel(form, entries, level) {
  const field = form.querySelector("[data-parent-field]");
  const select = form.elements.namedItem("parent");
  const parents = entries.filter((entry) => entry.depth === level - 1);
  field.hidden = level === 1;
  select.innerHTML = parents.length
    ? parents.map((entry) => `<option value="${escapeHtml(entry.id)}">${escapeHtml(entry.path)}</option>`).join("")
    : `<option value="">${escapeHtml(t("(crée d'abord le niveau au-dessus)"))}</option>`;
}

/** `send(url, options, message)` : envoie puis redessine l'écran. */
export function bindTreePanel(kind, data, send) {
  const what = KINDS[kind];
  const panel = $(`#${kind}-panel`);
  const url = (id) => `${what.api}/${encodeURIComponent(id)}`;
  const find = (id) => what.entries(data).find((entry) => entry.id === id);
  const form = $(`#${kind}-form`);
  const levelChanged = () => chooseLevel(form, what.entries(data), Number(form.elements.namedItem("level").value));
  form.elements.namedItem("level").onchange = levelChanged;
  levelChanged();
  form.onsubmit = (event) => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(form));
    send(
      what.api,
      { method: "POST", json: { name: fields.name, parent: fields.level === "1" ? "" : fields.parent } },
      t("Ajouté"),
    );
  };
  // « + » sur une ligne : le niveau du dessous, dans cette branche, prêt à taper.
  panel.querySelectorAll("[data-add-in]").forEach((button) => {
    button.onclick = () => {
      const entry = find(button.dataset.addIn);
      form.elements.namedItem("level").value = String(entry.depth + 1);
      levelChanged();
      form.elements.namedItem("parent").value = entry.id;
      form.elements.namedItem("name").focus();
    };
  });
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
