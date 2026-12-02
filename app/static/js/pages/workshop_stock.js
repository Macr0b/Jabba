// Mémoire d'atelier, onglet Stock : les articles rangés par catégories (grande catégorie › catégorie ›
// sous-catégorie, chaque grande catégorie avec sa couleur), + et − d'un geste, ce qui est à racheter,
// et les panneaux Catégories et Emplacements. La fiche d'un article : pages/workshop_item.js.
// Données sur le serveur (services/workshop_stock.py).
//
// Sommaire :
//   partagé : showStock(), quantityText(item)
//   interne : rowHtml, groupsHtml, chipsHtml, stockHtml, bindPanels, bindStock, filterRows, openPanel
import { toast } from "../components/dialogs.js";
import { bindTreePanel, treeOptions, treePanelHtml } from "../components/stock_tree_panel.js";
import { printLabels, workshopTabsHtml } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

let openPanel = ""; // categories, places ou rien : le panneau reste ouvert après un ajout
let activeTop = ""; // la grande catégorie choisie en haut de la liste (vide : toutes)
export const quantityText = (item) => `${String(item.quantity).replace(".", ",")} ${escapeHtml(item.unit)}`;

// ---------------------------------------------------------------- la liste
function rowHtml(item) {
  const search = [
    item.name,
    "#" + item.asset,
    item.place_path,
    item.location,
    item.note,
    item.brand,
    item.model,
    ...(item.tags || []),
  ]
    .join(" ")
    .toLowerCase();
  const where = [item.place_path, item.location].filter(Boolean).join(" · ");
  const tags = (item.tags || []).map((tag) => ` <span class="badge">${escapeHtml(tag)}</span>`).join("");
  return `<li class="stock-row" data-search="${escapeHtml(search)}" data-low="${item.low}" data-item="${escapeHtml(item.id)}">
      <span><a class="link" href="#/atelier?article=${encodeURIComponent(item.id)}"><strong>${escapeHtml(item.name)}</strong></a>
        ${item.low ? t`<span class="badge p-warn">À racheter</span>` : ""}${tags}
        <br><span class="note">#${escapeHtml(item.asset)}${where ? " · " + escapeHtml(where) : ""}</span></span>
      <span class="stock-quantity">
        <button class="btn btn-small" type="button" data-adjust="${escapeHtml(item.id)}" data-delta="-1" aria-label="${escapeHtml(t`Un de moins : ${item.name}`)}">−</button>
        <span class="stock-count">${quantityText(item)}</span>
        <button class="btn btn-small" type="button" data-adjust="${escapeHtml(item.id)}" data-delta="1" aria-label="${escapeHtml(t`Un de plus : ${item.name}`)}">+</button>
      </span></li>`;
}

/** Une carte par catégorie qui a des articles, dans l'ordre de l'arbre ; « Sans catégorie » à la fin. */
function groupsHtml(data) {
  const here = data.items.filter((item) => !item.gone_date);
  const gone = data.items.filter((item) => item.gone_date);
  const groups = data.categories.map((category) => ({
    title: category.path,
    top: category.top,
    color: category.color,
    items: here.filter((item) => item.category === category.id),
  }));
  groups.push({
    title: t("Sans catégorie"),
    top: "",
    color: "grey",
    items: here.filter((item) => !item.category),
  });
  // Vendus, donnés, jetés : plus dans le stock, mais retrouvables (comme les articles archivés de Homebox).
  if (gone.length) groups.push({ title: t("Sortis du stock"), top: "", color: "grey", items: gone, closed: true });
  return groups
    .filter((group) => group.items.length)
    .map((group) =>
      group.closed
        ? `<details class="card pad stock-group stock-gone"><summary><h2>${escapeHtml(group.title)} (${group.items.length})</h2></summary>
        <ul class="workshop-list">${group.items.map(rowHtml).join("")}</ul></details>`
        : `<section class="card pad stock-group cat-${group.color}" data-top="${escapeHtml(group.top)}"><h2>${escapeHtml(group.title)}</h2>
        <ul class="workshop-list">${group.items.map(rowHtml).join("")}</ul></section>`,
    )
    .join("");
}

/** Les grandes catégories en pastilles : un clic ne montre qu'elle. */
function chipsHtml(categories) {
  const tops = categories.filter((category) => category.depth === 1);
  if (!tops.length) return "";
  const chip = (id, label, color) =>
    `<button class="stock-chip cat-${color}" type="button" data-top-filter="${escapeHtml(id)}" aria-pressed="${activeTop === id}">${escapeHtml(label)}</button>`;
  return `<div class="stock-chips" role="group" aria-label="${escapeHtml(t("Grandes catégories"))}">${chip("", t("Tout"), "grey")}${tops
    .map((category) => chip(category.id, category.name, category.color))
    .join("")}</div>`;
}

function stockHtml(data) {
  const units = data.units.map((unit) => `<option value="${escapeHtml(unit)}">`).join("");
  return t`<div class="header"><div><h1>Mémoire d'atelier</h1><p class="subtitle">Le stock de l'atelier : consommables, visserie, matériaux.</p></div>
      <div class="actions"><button class="btn" type="button" data-panel="categories">Catégories</button>
        <button class="btn" type="button" data-panel="places">Emplacements</button>
        <button class="btn btn-primary" type="button" id="new-item">Ajouter un article</button></div></div>
    ${workshopTabsHtml("stock", data.low)}
    ${treePanelHtml(
      "categories",
      data,
      openPanel === "categories",
      t`<p class="note">Aucune catégorie. Commence avec les pôles d'un fablab (Laser, CNC, Impression 3D, Couture, Électronique) et ses ateliers (Bois, Métal, Outils manuels), à renommer ensuite comme tu veux, ou crée les tiennes.</p>`,
      data.starter_missing.length
        ? `<p>${
            data.categories.length
              ? `<span class="note">${escapeHtml(t`Pôles d'un fablab pas encore là : ${data.starter_missing.join(", ")}.`)}</span><br>`
              : ""
          }<button class="btn" type="button" id="starter-categories">${escapeHtml(
            data.categories.length ? t("Ajouter ces pôles") : t("Commencer avec les pôles d'un fablab"),
          )}</button></p>`
        : "",
    )}
    ${treePanelHtml("places", data, openPanel === "places", t`<p class="note">Aucun emplacement : commence par une pièce (Atelier, Garage), puis ses meubles et ses bacs.</p>`)}
    <form class="card pad workshop-form" id="item-form" hidden>
      <label class="field"><span>Nom</span><input name="name" required maxlength="80" placeholder="Fraise 6 mm 2 dents"></label>
      <label class="checkbox"><input type="checkbox" name="tool"> C'est un outil (il se prête, il s'abîme)</label>
      <label class="field"><span>Catégorie</span><select name="category"><option value="">(aucune)</option>${treeOptions(data.categories, "")}</select></label>
      <label class="field"><span>Emplacement</span><select name="place"><option value="">(aucun)</option>${treeOptions(data.locations, "")}</select></label>
      <label class="field"><span>Précision</span><input name="location" maxlength="80" placeholder="tiroir du haut"></label>
      <label class="field"><span>Quantité</span><input name="quantity" inputmode="decimal" value="1" required></label>
      <label class="field"><span>Unité</span><input name="unit" list="stock-units" value="pièces" maxlength="80"></label>
      <label class="field"><span>Alerte à partir de</span><input name="threshold" inputmode="decimal" placeholder="2 (vide : pas d'alerte)"></label>
      <datalist id="stock-units">${units}</datalist>
      <div class="actions"><button class="btn btn-primary" type="submit">Ajouter</button><button class="btn" type="button" id="cancel-item">Annuler</button></div>
    </form>
    ${
      data.items.length
        ? `${chipsHtml(data.categories)}<div class="stock-tools"><input type="search" id="stock-search" placeholder="${escapeHtml(t("Chercher un article"))}" aria-label="${escapeHtml(t("Chercher un article"))}">
           <button class="btn btn-small" type="button" id="print-shown">${t("Étiquettes des articles affichés")}</button>
           <label class="checkbox"><input type="checkbox" id="only-low"${data.low ? "" : " disabled"}> ${t`À racheter seulement (${data.low})`}</label></div>
           <div id="stock-groups">${groupsHtml(data)}</div>
           <p class="note" id="stock-none" hidden>${t("Aucun article ne correspond.")}</p>`
        : t`<p class="note">Le stock est vide : crée des catégories, puis ajoute le premier article.</p>`
    }`;
}

/** Recherche et « À racheter seulement » : masque les lignes, puis les cartes vides. */
function filterRows() {
  const words = ($("#stock-search")?.value || "").toLowerCase().trim();
  const onlyLow = $("#only-low")?.checked;
  let shown = 0;
  content.querySelectorAll(".stock-group").forEach((group) => {
    let groupShown = 0;
    const inTop = !activeTop || group.dataset.top === activeTop;
    group.querySelectorAll(".stock-row").forEach((row) => {
      const visible =
        inTop && (!words || row.dataset.search.includes(words)) && (!onlyLow || row.dataset.low === "true");
      row.hidden = !visible;
      groupShown += visible ? 1 : 0;
    });
    group.hidden = !groupShown;
    shown += groupShown;
  });
  const none = $("#stock-none");
  if (none) none.hidden = shown > 0;
}

function bindPanels(data, send) {
  bindTreePanel("categories", data, send);
  bindTreePanel("places", data, send);
  const starter = $("#starter-categories");
  if (starter)
    starter.onclick = () => send("/api/workshop/stock/categories/starter", { method: "POST" }, t("Pôles ajoutés"));
  content.querySelectorAll("[data-panel]").forEach((button) => {
    button.onclick = () => {
      const kind = button.dataset.panel;
      openPanel = openPanel === kind ? "" : kind;
      ["categories", "places"].forEach((other) => ($(`#${other}-panel`).hidden = other !== openPanel));
      if (openPanel) $(`#${openPanel}-form`).elements.namedItem("name").focus();
    };
  });
  content.querySelectorAll("[data-top-filter]").forEach((chip) => {
    chip.onclick = () => {
      activeTop = chip.dataset.topFilter;
      content
        .querySelectorAll("[data-top-filter]")
        .forEach((other) => other.setAttribute("aria-pressed", other === chip));
      filterRows();
    };
  });
}

function bindStock(data) {
  const refresh = () => showStock().catch(showError);
  const send = async (url, options, message) => {
    try {
      await api(url, options);
      if (message) toast(message);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  const form = $("#item-form");
  $("#new-item").onclick = () => {
    form.hidden = false;
    form.elements.namedItem("name").focus();
  };
  $("#cancel-item").onclick = () => (form.hidden = true);
  form.onsubmit = (event) => {
    event.preventDefault();
    send(
      "/api/workshop/stock/items",
      {
        method: "POST",
        json: { ...Object.fromEntries(new FormData(form)), tool: form.elements.namedItem("tool").checked },
      },
      t("Article ajouté"),
    );
  };
  bindPanels(data, send);
  content.querySelectorAll("[data-adjust]").forEach((button) => {
    button.onclick = async () => {
      try {
        const item = await api(`/api/workshop/stock/items/${encodeURIComponent(button.dataset.adjust)}/adjust`, {
          method: "POST",
          json: { delta: Number(button.dataset.delta) },
        });
        button.parentElement.querySelector(".stock-count").innerHTML = quantityText(item);
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
  const search = $("#stock-search");
  if (search) search.oninput = filterRows;
  const printShown = $("#print-shown");
  if (printShown)
    printShown.onclick = () => {
      const shown = [...content.querySelectorAll(".stock-row:not([hidden])")].map((row) =>
        data.items.find((item) => item.id === row.dataset.item),
      );
      printLabels(
        shown.map((item) => ({
          kind: "item",
          id: item.id,
          title: item.name,
          subtitle: ["#" + item.asset, item.place_path, item.location].filter(Boolean).join(" · "),
        })),
      );
    };
  const onlyLow = $("#only-low");
  if (onlyLow) onlyLow.onchange = filterRows;
}

export async function showStock() {
  const data = await api("/api/workshop/stock");
  content.innerHTML = stockHtml(data);
  bindStock(data);
  if (activeTop && !data.categories.some((category) => category.id === activeTop)) activeTop = "";
  filterRows();
}
