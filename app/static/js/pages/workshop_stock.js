// Mémoire d'atelier, onglet Stock : les articles rangés par catégories (grande catégorie › catégorie ›
// sous-catégorie, chaque grande catégorie avec sa couleur), + et − d'un geste, ce qui est
// à racheter ; puis la fiche d'un article (fournisseurs avec leurs liens, machines, étiquette).
// Données sur le serveur (services/workshop_stock.py).
//
// Sommaire :
//   partagé : showStock(params), showItem(id)
//   interne : categoryOptions, rowHtml, groupsHtml, chipsHtml, categoryRowHtml, categoriesHtml, stockHtml,
//             bindCategories, bindStock, filterRows, supplierRowHtml, supplierLinksHtml, itemHtml, bindItem,
//             quantityText, COLOR_NAMES
import { confirmAction, toast } from "../components/dialogs.js";
import { printLabel, workshopTabsHtml } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

let categoriesOpen = false; // le panneau des catégories reste ouvert après un ajout
const quantityText = (item) => `${String(item.quantity).replace(".", ",")} ${escapeHtml(item.unit)}`;

const COLOR_NAMES = {
  green: t("Vert"),
  blue: t("Bleu"),
  orange: t("Orange"),
  purple: t("Violet"),
  red: t("Rouge"),
  yellow: t("Jaune"),
  grey: t("Gris"),
};
let activeTop = ""; // la grande catégorie choisie en haut de la liste (vide : toutes)

/** `maxDepth` : 2 pour choisir où ranger une nouvelle catégorie (pas de 4e niveau). */
function categoryOptions(categories, selected, maxDepth = 3) {
  return categories
    .filter((category) => category.depth <= maxDepth)
    .map(
      (category) =>
        `<option value="${escapeHtml(category.id)}"${category.id === selected ? " selected" : ""}>${escapeHtml(category.path)}</option>`,
    )
    .join("");
}

// ---------------------------------------------------------------- la liste
function rowHtml(item) {
  const search = [item.name, item.location, item.note].join(" ").toLowerCase();
  return `<li class="stock-row" data-search="${escapeHtml(search)}" data-low="${item.low}">
      <span><a class="link" href="#/atelier?article=${encodeURIComponent(item.id)}"><strong>${escapeHtml(item.name)}</strong></a>
        ${item.low ? t`<span class="badge p-warn">À racheter</span>` : ""}
        ${item.location ? `<br><span class="note">${escapeHtml(item.location)}</span>` : ""}</span>
      <span class="stock-quantity">
        <button class="btn btn-small" type="button" data-adjust="${escapeHtml(item.id)}" data-delta="-1" aria-label="${escapeHtml(t`Un de moins : ${item.name}`)}">−</button>
        <span class="stock-count">${quantityText(item)}</span>
        <button class="btn btn-small" type="button" data-adjust="${escapeHtml(item.id)}" data-delta="1" aria-label="${escapeHtml(t`Un de plus : ${item.name}`)}">+</button>
      </span></li>`;
}

/** Une carte par catégorie qui a des articles, dans l'ordre de l'arbre ; « Sans catégorie » à la fin. */
function groupsHtml(data) {
  const groups = data.categories.map((category) => ({
    title: category.path,
    top: category.top,
    color: category.color,
    items: data.items.filter((item) => item.category === category.id),
  }));
  groups.push({
    title: t("Sans catégorie"),
    top: "",
    color: "grey",
    items: data.items.filter((item) => !item.category),
  });
  return groups
    .filter((group) => group.items.length)
    .map(
      (
        group,
      ) => `<section class="card pad stock-group cat-${group.color}" data-top="${escapeHtml(group.top)}"><h2>${escapeHtml(group.title)}</h2>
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

function categoryRowHtml(category, colors) {
  const color =
    category.depth === 1
      ? `<select class="btn btn-small" data-color="${escapeHtml(category.id)}" aria-label="${escapeHtml(t`Couleur de ${category.name}`)}">${colors
          .map(
            (name) =>
              `<option value="${name}"${name === category.color ? " selected" : ""}>${escapeHtml(COLOR_NAMES[name])}</option>`,
          )
          .join("")}</select>`
      : "";
  return `<li class="setting-row category-row cat-${category.color}" style="--depth:${category.depth}">
      <span class="category-name">${escapeHtml(category.name)}</span>
      <span class="actions">${color}
        <button class="btn btn-small" type="button" data-move-category="${escapeHtml(category.id)}" data-direction="up" aria-label="${escapeHtml(t`Monter ${category.name}`)}">↑</button>
        <button class="btn btn-small" type="button" data-move-category="${escapeHtml(category.id)}" data-direction="down" aria-label="${escapeHtml(t`Descendre ${category.name}`)}">↓</button>
        <button class="btn btn-small" type="button" data-rename-category="${escapeHtml(category.id)}">${t("Renommer")}</button>
        <button class="btn btn-small" type="button" data-remove-category="${escapeHtml(category.id)}" aria-label="${escapeHtml(t`Retirer la catégorie ${category.name}`)}">×</button></span></li>`;
}

function categoriesHtml(data) {
  const rows = data.categories.map((category) => categoryRowHtml(category, data.colors)).join("");
  const empty = t`<p class="note">Aucune catégorie. Commence avec de grandes catégories (Laser, CNC, Outils manuels, Cuisine), à renommer ensuite comme tu veux, ou crée les tiennes.</p>
      <p><button class="btn" type="button" id="starter-categories">Commencer avec Laser, CNC, Outils manuels, Cuisine</button></p>`;
  return t`<section class="card pad" id="categories-panel"${categoriesOpen ? "" : " hidden"}><h2>Catégories</h2>
      <p class="note">Trois niveaux : grande catégorie › catégorie › sous-catégorie. Chaque grande catégorie a sa couleur.</p>
      ${rows ? `<ul class="workshop-list">${rows}</ul>` : empty}
      <form class="inline-form" id="category-form">
        <label class="field"><span>Nouvelle catégorie</span><input name="name" required maxlength="80" placeholder="Fraises"></label>
        <label class="field"><span>Dans</span><select name="parent"><option value="">(aucune : grande catégorie)</option>${categoryOptions(data.categories, "", 2)}</select></label>
        <button class="btn" type="submit">Ajouter</button>
      </form></section>`;
}

function stockHtml(data) {
  const units = data.units.map((unit) => `<option value="${escapeHtml(unit)}">`).join("");
  return t`<div class="header"><div><h1>Mémoire d'atelier</h1><p class="subtitle">Le stock de l'atelier : consommables, visserie, matériaux.</p></div>
      <div class="actions"><button class="btn" type="button" id="show-categories">Catégories</button>
        <button class="btn btn-primary" type="button" id="new-item">Ajouter un article</button></div></div>
    ${workshopTabsHtml("stock", data.low)}
    ${categoriesHtml(data)}
    <form class="card pad workshop-form" id="item-form" hidden>
      <label class="field"><span>Nom</span><input name="name" required maxlength="80" placeholder="Fraise 6 mm 2 dents"></label>
      <label class="field"><span>Catégorie</span><select name="category"><option value="">(aucune)</option>${categoryOptions(data.categories, "")}</select></label>
      <label class="field"><span>Emplacement</span><input name="location" maxlength="80" placeholder="Bac 3, étagère du fond"></label>
      <label class="field"><span>Quantité</span><input name="quantity" inputmode="decimal" value="1" required></label>
      <label class="field"><span>Unité</span><input name="unit" list="stock-units" value="pièces" maxlength="80"></label>
      <label class="field"><span>Alerte à partir de</span><input name="threshold" inputmode="decimal" placeholder="2 (vide : pas d'alerte)"></label>
      <datalist id="stock-units">${units}</datalist>
      <div class="actions"><button class="btn btn-primary" type="submit">Ajouter</button><button class="btn" type="button" id="cancel-item">Annuler</button></div>
    </form>
    ${
      data.items.length
        ? `${chipsHtml(data.categories)}<div class="stock-tools"><input type="search" id="stock-search" placeholder="${escapeHtml(t("Chercher un article"))}" aria-label="${escapeHtml(t("Chercher un article"))}">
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

function bindCategories(data, send) {
  const url = (id) => `/api/workshop/stock/categories/${encodeURIComponent(id)}`;
  const find = (id) => data.categories.find((item) => item.id === id);
  const starter = $("#starter-categories");
  if (starter)
    starter.onclick = () => send("/api/workshop/stock/categories/starter", { method: "POST" }, t("Catégories créées"));
  content.querySelectorAll("[data-color]").forEach((select) => {
    select.onchange = () => send(url(select.dataset.color), { method: "PATCH", json: { color: select.value } });
  });
  content.querySelectorAll("[data-move-category]").forEach((button) => {
    button.onclick = () =>
      send(url(button.dataset.moveCategory) + "/move", {
        method: "POST",
        json: { direction: button.dataset.direction },
      });
  });
  content.querySelectorAll("[data-rename-category]").forEach((button) => {
    const category = find(button.dataset.renameCategory);
    button.onclick = async () => {
      const name = await confirmAction({
        title: t("Renommer la catégorie"),
        field: category.name,
        confirmLabel: t("Renommer"),
      });
      if (name) send(url(category.id), { method: "PATCH", json: { name } });
    };
  });
  content.querySelectorAll("[data-remove-category]").forEach((button) => {
    const category = find(button.dataset.removeCategory);
    button.onclick = async () => {
      const ok = await confirmAction({
        title: t`Retirer la catégorie ${category.name} ?`,
        text: t("Tout ce qu'elle contient part avec elle. Les articles restent, sans catégorie."),
        confirmLabel: t("Retirer"),
        danger: true,
      });
      if (ok) send(url(category.id), { method: "DELETE" });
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
      { method: "POST", json: Object.fromEntries(new FormData(form)) },
      t("Article ajouté"),
    );
  };
  $("#show-categories").onclick = () => {
    const panel = $("#categories-panel");
    panel.hidden = !panel.hidden;
    categoriesOpen = !panel.hidden;
    if (!panel.hidden) $("#category-form").elements.namedItem("name").focus();
  };
  $("#category-form").onsubmit = (event) => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.target));
    send("/api/workshop/stock/categories", { method: "POST", json: fields }, t("Catégorie ajoutée"));
  };
  bindCategories(data, send);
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

// ---------------------------------------------------------------- un article
function supplierRowHtml(supplier = {}) {
  return t`<div class="supplier-row" data-supplier>
      <label class="field"><span>Fournisseur</span><input data-key="name" maxlength="80" value="${escapeHtml(supplier.name || "")}" placeholder="Nom du magasin ou du site"></label>
      <label class="field"><span>Lien</span><input data-key="url" type="url" maxlength="1000" value="${escapeHtml(supplier.url || "")}" placeholder="https://…"></label>
      <label class="field"><span>Prix</span><input data-key="price" maxlength="80" value="${escapeHtml(supplier.price || "")}" placeholder="12,90 € les 2"></label>
      <label class="field"><span>Référence</span><input data-key="ref" maxlength="80" value="${escapeHtml(supplier.ref || "")}"></label>
      <button class="btn btn-small" type="button" data-remove-supplier aria-label="${escapeHtml(t("Retirer ce fournisseur"))}">×</button>
    </div>`;
}

/** Où racheter : chaque fournisseur, son lien (s'il y en a un), son prix et sa référence. */
function supplierLinksHtml(suppliers) {
  if (!suppliers.length) return "";
  const rows = suppliers
    .map((supplier) => {
      const name = escapeHtml(supplier.name || supplier.url);
      const link = supplier.url
        ? `<a class="link" href="${escapeHtml(supplier.url)}" target="_blank" rel="noopener noreferrer">${name} ↗</a>`
        : `<strong>${name}</strong>`;
      const details = [supplier.price, supplier.ref && t`réf. ${supplier.ref}`]
        .filter(Boolean)
        .map(escapeHtml)
        .join(" · ");
      return `<li>${link}${details ? ` <span class="note">${details}</span>` : ""}</li>`;
    })
    .join("");
  return t`<section class="card pad"><h2>Où racheter</h2><ul class="supplier-links">${rows}</ul></section>`;
}

function itemHtml(item, data) {
  const machines = data.machines
    .map(
      (machine) =>
        `<label class="checkbox"><input type="checkbox" name="machines" value="${escapeHtml(machine.id)}"${item.machines.includes(machine.id) ? " checked" : ""}> ${escapeHtml(machine.name)}</label>`,
    )
    .join("");
  const units = data.units.map((unit) => `<option value="${escapeHtml(unit)}">`).join("");
  return t`<p><a class="link" href="#/atelier?vue=stock">← Tout le stock</a></p>
    <div class="header"><div><h1>${escapeHtml(item.name)}</h1>${item.location ? `<p class="subtitle">${escapeHtml(item.location)}</p>` : ""}</div>
      <div class="actions"><button class="btn" type="button" id="print-label">Étiquette QR</button>
        <button class="btn" type="button" id="remove-item">Retirer l'article</button></div></div>
    <section class="card pad stock-big">
      <button class="btn" type="button" data-step="-1" aria-label="Un de moins">−</button>
      <span><strong class="stock-count">${quantityText(item)}</strong>${item.low ? t` <span class="badge p-warn">À racheter</span>` : ""}
        ${item.threshold !== null ? t`<br><span class="note">Alerte à partir de ${item.threshold}</span>` : ""}</span>
      <button class="btn" type="button" data-step="1" aria-label="Un de plus">+</button>
    </section>
    ${supplierLinksHtml(item.suppliers)}
    <form class="card pad workshop-form" id="edit-item">
      <label class="field"><span>Nom</span><input name="name" required maxlength="80" value="${escapeHtml(item.name)}"></label>
      <label class="field"><span>Catégorie</span><select name="category"><option value="">(aucune)</option>${categoryOptions(data.categories, item.category)}</select></label>
      <label class="field"><span>Emplacement</span><input name="location" maxlength="80" value="${escapeHtml(item.location)}"></label>
      <label class="field"><span>Quantité</span><input name="quantity" inputmode="decimal" value="${item.quantity}" required></label>
      <label class="field"><span>Unité</span><input name="unit" list="stock-units" maxlength="80" value="${escapeHtml(item.unit)}"></label>
      <label class="field"><span>Alerte à partir de</span><input name="threshold" inputmode="decimal" value="${item.threshold ?? ""}" placeholder="vide : pas d'alerte"></label>
      <datalist id="stock-units">${units}</datalist>
      <label class="field large"><span>Note</span><textarea name="note" rows="2" maxlength="5000">${escapeHtml(item.note)}</textarea></label>
      <fieldset class="large stock-machines"><legend>Machines qui l'utilisent</legend>${machines || t`<p class="note">Aucune machine dans l'onglet Machines.</p>`}</fieldset>
      <fieldset class="large"><legend>Fournisseurs</legend><div id="suppliers">${item.suppliers.map(supplierRowHtml).join("")}</div>
        <button class="btn btn-small" type="button" id="add-supplier">Ajouter un fournisseur</button></fieldset>
      <div class="actions"><button class="btn btn-primary" type="submit">Enregistrer</button></div>
    </form>`;
}

function bindItem(item) {
  const base = "/api/workshop/stock/items/" + encodeURIComponent(item.id);
  const refresh = () => showItem(item.id).catch(showError);
  const bindRemoveSupplier = () =>
    content.querySelectorAll("[data-remove-supplier]").forEach((button) => {
      button.onclick = () => button.closest("[data-supplier]").remove();
    });
  bindRemoveSupplier();
  $("#add-supplier").onclick = () => {
    $("#suppliers").insertAdjacentHTML("beforeend", supplierRowHtml());
    bindRemoveSupplier();
    $("#suppliers [data-supplier]:last-child input").focus();
  };
  content.querySelectorAll("[data-step]").forEach((button) => {
    button.onclick = async () => {
      try {
        await api(base + "/adjust", { method: "POST", json: { delta: Number(button.dataset.step) } });
        refresh();
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
  $("#edit-item").onsubmit = async (event) => {
    event.preventDefault();
    const form = event.target;
    const fields = Object.fromEntries(new FormData(form));
    fields.machines = [...form.querySelectorAll("[name=machines]:checked")].map((box) => box.value);
    fields.suppliers = [...form.querySelectorAll("[data-supplier]")].map((row) =>
      Object.fromEntries([...row.querySelectorAll("[data-key]")].map((input) => [input.dataset.key, input.value])),
    );
    try {
      await api(base, { method: "PATCH", json: fields });
      toast(t("Enregistré"));
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  $("#print-label").onclick = () => printLabel("item", item.id, item.name, item.location);
  $("#remove-item").onclick = async () => {
    const ok = await confirmAction({
      title: t`Retirer ${item.name} du stock ?`,
      confirmLabel: t("Retirer"),
      danger: true,
    });
    if (!ok) return;
    try {
      await api(base, { method: "DELETE" });
      location.hash = "#/atelier?vue=stock";
    } catch (error) {
      toast(error.message, true);
    }
  };
}

export async function showItem(itemId) {
  const [item, data] = await Promise.all([
    api("/api/workshop/stock/items/" + encodeURIComponent(itemId)),
    api("/api/workshop/stock"),
  ]);
  content.innerHTML = itemHtml(item, data);
  bindItem(item);
}
