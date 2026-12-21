// Mémoire d'atelier : la fiche d'un article du stock. Quantité (− +), où racheter, numéro
// d'inventaire, emplacement, étiquettes, champs libres, entretiens qui reviennent, identification
// (marque, modèle, série), achat et garantie, machines, fournisseurs, photos et documents,
// étiquette QR, dupliquer.
// Données sur le serveur (services/workshop_stock.py).
//
// Sommaire :
//   partagé : showItem(id)
//   interne : isHttpLink, supplierRowHtml, supplierLinksHtml, customRowHtml, customFieldsHtml, taskRowHtml,
//             maintenanceHtml, headerNote, itemHtml, badgesHtml, identityFieldsHtml, goneFieldsHtml, bindRows, bindItem,
//             checkPrices, readItemForm, saveItem, removeItem
import { attachmentsHtml, bindAttachments } from "../components/item_attachments.js";
import { confirmAction, toast } from "../components/dialogs.js";
import { priceHtml, sinceText, sparklineHtml } from "../components/price_watch.js";
import { treeOptions } from "../components/stock_tree_panel.js";
import { printLabel } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDay } from "../core/format.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";
import { quantityText } from "./workshop_stock.js";

function supplierRowHtml(supplier = {}) {
  return t`<div class="supplier-row" data-supplier>
      <label class="field"><span>Fournisseur</span><input data-key="name" maxlength="80" value="${escapeHtml(supplier.name || "")}" placeholder="Nom du magasin ou du site"></label>
      <label class="field"><span>Lien</span><input data-key="url" type="url" maxlength="1000" value="${escapeHtml(supplier.url || "")}" placeholder="https://…"></label>
      <label class="field"><span>Prix</span><input data-key="price" maxlength="80" value="${escapeHtml(supplier.price || "")}" placeholder="12,90 € les 2"></label>
      <label class="field"><span>Référence</span><input data-key="ref" maxlength="80" value="${escapeHtml(supplier.ref || "")}"></label>
      <label class="field"><span>Prix voulu (alerte)</span><input data-key="target" maxlength="80" value="${escapeHtml(supplier.target || "")}" placeholder="10 €"></label>
      <button class="btn btn-small" type="button" data-remove-supplier aria-label="${escapeHtml(t("Retirer ce fournisseur"))}">×</button>
    </div>`;
}

/** Où racheter : chaque fournisseur, son lien (s'il y en a un), son prix et sa référence ; pour un lien,
 * ce que la veille des prix y a lu (prix, variation, stock, courbe). `prices` : la veille, par lien. */
function supplierLinksHtml(suppliers, prices = {}) {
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
      const seen = prices[supplier.url];
      const watch = seen
        ? `<br><span class="price-watch">${priceHtml(seen)} ${sparklineHtml(seen.history)} <span class="note">${escapeHtml(sinceText(seen.checked))}</span></span>`
        : "";
      return `<li>${link}${details ? ` <span class="note">${details}</span>` : ""}${watch}</li>`;
    })
    .join("");
  const check = suppliers.some((supplier) => supplier.url)
    ? t`<button class="btn btn-small" type="button" id="check-prices">Vérifier les prix maintenant</button>`
    : "";
  return t`<section class="card pad"><div class="supplier-head"><h2>Où racheter</h2>${check}</div><ul class="supplier-links">${rows}</ul>
    ${check ? t`<p class="note">Jabba relit chaque lien une fois par jour : une alerte arrive si le prix baisse de 5 % ou plus, s'il atteint ton prix voulu, ou si l'article revient en stock.</p>` : ""}</section>`;
}

const isHttpLink = (text) => /^https?:\/\/\S+$/i.test(text || "");

function customRowHtml(field = {}) {
  return t`<div class="custom-row" data-custom>
      <label class="field"><span>Nom</span><input data-key="label" maxlength="80" value="${escapeHtml(field.label || "")}" placeholder="Diamètre"></label>
      <label class="field"><span>Valeur</span><input data-key="value" maxlength="1000" value="${escapeHtml(field.value || "")}" placeholder="6 mm, ou un lien https://…"></label>
      <button class="btn btn-small" type="button" data-remove-row aria-label="${escapeHtml(t("Retirer ce champ"))}">×</button>
    </div>`;
}

/** Les champs libres en lecture : une valeur en https:// devient un lien. */
function customFieldsHtml(fields) {
  if (!fields.length) return "";
  const rows = fields
    .map((field) => {
      const value = isHttpLink(field.value)
        ? `<a class="link" href="${escapeHtml(field.value)}" target="_blank" rel="noopener noreferrer">${escapeHtml(field.value)} ↗</a>`
        : escapeHtml(field.value);
      return `<div><dt>${escapeHtml(field.label)}</dt><dd>${value}</dd></div>`;
    })
    .join("");
  return `<dl class="custom-fields">${rows}</dl>`;
}

function taskRowHtml(task = {}) {
  return t`<div class="task-row" data-task data-id="${escapeHtml(task.id || "")}">
      <label class="field"><span>Entretien</span><input data-key="title" maxlength="200" value="${escapeHtml(task.title || "")}" placeholder="Changer les charbons"></label>
      <label class="field"><span>Tous les (jours)</span><input data-key="every_days" type="number" min="1" max="3650" value="${task.every_days || 180}"></label>
      <label class="field"><span>Prochain</span><input data-key="next" type="date" value="${escapeHtml(task.next || "")}"></label>
      <button class="btn btn-small" type="button" data-remove-row aria-label="${escapeHtml(t("Retirer cet entretien"))}">×</button>
    </div>`;
}

/** Les entretiens à venir, avec « Fait » : le prochain se recale tout seul. */
function maintenanceHtml(item) {
  const tasks = item.maintenance || [];
  if (!tasks.length) return "";
  const today = new Date().toISOString().slice(0, 10);
  const rows = tasks
    .map(
      (task) => `<li class="setting-row"><span><strong>${escapeHtml(task.title)}</strong>
        ${task.next <= today ? t`<span class="badge p-warn">À faire</span>` : ""}
        <br><span class="note">${t`Le ${formatDay(task.next)}, puis tous les ${task.every_days} jours`}</span></span>
        <button class="btn btn-small" type="button" data-done="${escapeHtml(task.id)}">${t("Fait")}</button></li>`,
    )
    .join("");
  return t`<section class="card pad"><h2>Entretien</h2><ul class="workshop-list">${rows}</ul></section>`;
}

/** Sous le titre : numéro, emplacement (lien vers sa page), marque et modèle. */
function headerNote(item) {
  const place = item.place
    ? `<a class="link" href="#/atelier?lieu=${encodeURIComponent(item.place)}">${escapeHtml(item.place_path)}</a>`
    : "";
  const parts = [
    `#${escapeHtml(item.asset)}`,
    [place, escapeHtml(item.location)].filter(Boolean).join(" · "),
    escapeHtml([item.brand, item.model].filter(Boolean).join(" ")),
  ];
  const tags = (item.tags || []).map((tag) => `<span class="badge">${escapeHtml(tag)}</span>`).join(" ");
  return parts.filter(Boolean).join(" — ") + (tags ? " " + tags : "");
}

function itemHtml(item, data, prices = {}) {
  const machines = data.machines
    .map(
      (machine) =>
        `<label class="checkbox"><input type="checkbox" name="machines" value="${escapeHtml(machine.id)}"${item.machines.includes(machine.id) ? " checked" : ""}> ${escapeHtml(machine.name)}</label>`,
    )
    .join("");
  const units = data.units.map((unit) => `<option value="${escapeHtml(unit)}">`).join("");
  return t`<a hidden data-parent href="#/atelier?vue=stock">Tout le stock</a>
    <div class="header"><div><h1>${escapeHtml(item.name)}</h1><p class="subtitle">${headerNote(item)}${badgesHtml(item, data)}</p></div>
      <div class="actions"><button class="btn" type="button" id="print-label">Étiquette QR</button>
        <button class="btn" type="button" id="duplicate-item">Dupliquer</button>
        <button class="btn" type="button" id="remove-item">Retirer l'article</button></div></div>
    ${customFieldsHtml(item.custom_fields || [])}
    <section class="card pad stock-big">
      <button class="btn" type="button" data-step="-1" aria-label="Un de moins">−</button>
      <span><strong class="stock-count">${quantityText(item)}</strong>${item.low ? t` <span class="badge p-warn">À racheter</span>` : ""}
        ${item.threshold !== null ? t`<br><span class="note">Alerte à partir de ${item.threshold}</span>` : ""}</span>
      <button class="btn" type="button" data-step="1" aria-label="Un de plus">+</button>
    </section>
    ${maintenanceHtml(item)}
    ${supplierLinksHtml(item.suppliers, prices)}
    ${attachmentsHtml(item)}
    <form class="card pad workshop-form" id="edit-item">
      <label class="field"><span>Nom</span><input name="name" required maxlength="80" value="${escapeHtml(item.name)}"></label>
      <label class="checkbox large"><input type="checkbox" name="tool"${item.tool ? " checked" : ""}> C'est un outil (il se prête, il s'abîme) : il apparaît dans Mes outils</label>
      <label class="field"><span>État</span><select name="condition">${Object.entries(data.conditions)
        .map(
          ([value, label]) =>
            `<option value="${value}"${value === (item.condition || "ok") ? " selected" : ""}>${escapeHtml(t(label))}</option>`,
        )
        .join("")}</select></label>
      <label class="field"><span>Catégorie</span><select name="category"><option value="">(aucune)</option>${treeOptions(data.categories, item.category)}</select></label>
      <label class="field"><span>Emplacement</span><select name="place"><option value="">(aucun)</option>${treeOptions(data.locations, item.place)}</select></label>
      <label class="field"><span>Précision</span><input name="location" maxlength="80" value="${escapeHtml(item.location)}" placeholder="tiroir du haut"></label>
      <label class="field"><span>Quantité</span><input name="quantity" inputmode="decimal" value="${item.quantity}" required></label>
      <label class="field"><span>Unité</span><input name="unit" list="stock-units" maxlength="80" value="${escapeHtml(item.unit)}"></label>
      <label class="field"><span>Alerte à partir de</span><input name="threshold" inputmode="decimal" value="${item.threshold ?? ""}" placeholder="vide : pas d'alerte"></label>
      <datalist id="stock-units">${units}</datalist>
      <label class="field large"><span>Note</span><textarea name="note" rows="2" maxlength="5000">${escapeHtml(item.note)}</textarea></label>
      <label class="field large"><span>Étiquettes (séparées par des virgules)</span><input name="tags" list="stock-tags" maxlength="900" value="${escapeHtml((item.tags || []).join(", "))}" placeholder="À réparer, Valeur élevée"></label>
      <datalist id="stock-tags">${data.tags.map((tag) => `<option value="${escapeHtml(tag)}">`).join("")}</datalist>
      <fieldset class="large"><legend>Champs libres</legend><div id="custom-fields">${(item.custom_fields || []).map(customRowHtml).join("")}</div>
        <button class="btn btn-small" type="button" id="add-custom">Ajouter un champ</button></fieldset>
      <fieldset class="large"><legend>Entretiens qui reviennent</legend><div id="tasks">${(item.maintenance || []).map(taskRowHtml).join("")}</div>
        <button class="btn btn-small" type="button" id="add-task">Ajouter un entretien</button>
        <p class="note">Une alerte arrive le jour prévu ; « Fait » recale le suivant.</p></fieldset>
      ${identityFieldsHtml(item)}
      ${goneFieldsHtml(item, data)}
      <fieldset class="large stock-machines"><legend>Machines qui l'utilisent</legend>${machines || t`<p class="note">Aucune machine dans l'onglet Machines.</p>`}</fieldset>
      <fieldset class="large"><legend>Fournisseurs</legend><div id="suppliers">${item.suppliers.map(supplierRowHtml).join("")}</div>
        <button class="btn btn-small" type="button" id="add-supplier">Ajouter un fournisseur</button></fieldset>
      <div class="actions"><button class="btn btn-primary" type="submit">Enregistrer</button></div>
    </form>`;
}

// Les pastilles de l'en-tête : garantie, sorti du stock.
function badgesHtml(item, data) {
  const gone = item.gone_date
    ? t` <span class="badge p-grey">${t(data.gone_reasons?.[item.gone_reason] || t("Sorti"))} le ${formatDay(item.gone_date)}</span>`
    : "";
  const warranty = item.warranty_lifetime
    ? t` <span class="badge">Garantie à vie</span>`
    : item.warranty_until
      ? item.warranty_soon
        ? t` <span class="badge p-warn">Garantie jusqu'au ${formatDay(item.warranty_until)}</span>`
        : t` <span class="badge">Garantie jusqu'au ${formatDay(item.warranty_until)}</span>`
      : "";
  return warranty + gone;
}

// Identification et achat : marque, modèle, série, achat, garantie.
function identityFieldsHtml(item) {
  return t`<fieldset class="large identity-fields"><legend>Identification et achat</legend>
        <label class="field"><span>Marque</span><input name="brand" maxlength="80" value="${escapeHtml(item.brand || "")}" placeholder="Marque"></label>
        <label class="field"><span>Modèle</span><input name="model" maxlength="120" value="${escapeHtml(item.model || "")}" placeholder="DHP482"></label>
        <label class="field"><span>Numéro de série</span><input name="serial" maxlength="120" value="${escapeHtml(item.serial || "")}"></label>
        <label class="field"><span>Acheté le</span><input name="purchase_date" type="date" value="${escapeHtml(item.purchase_date || "")}"></label>
        <label class="field"><span>Prix d'achat</span><input name="purchase_price" maxlength="80" value="${escapeHtml(item.purchase_price || "")}" placeholder="129 €"></label>
        <label class="field"><span>Magasin</span><input name="purchase_shop" maxlength="80" value="${escapeHtml(item.purchase_shop || "")}"></label>
        <label class="field"><span>Garantie jusqu'au</span><input name="warranty_until" type="date" value="${escapeHtml(item.warranty_until || "")}"></label>
        <label class="checkbox"><input type="checkbox" name="warranty_lifetime"${item.warranty_lifetime ? " checked" : ""}> Garantie à vie</label>
        <label class="checkbox"><input type="checkbox" name="insured"${item.insured ? " checked" : ""}> Assuré</label>
        <label class="field large"><span>Détails de la garantie</span><input name="warranty_note" maxlength="1000" value="${escapeHtml(item.warranty_note || "")}" placeholder="Carte de garantie dans le classeur, extension 3 ans…"></label>
        <p class="note">Une alerte arrive un mois avant la fin de la garantie.</p>
      </fieldset>`;
}

// Sorti du stock : quand, comment, à qui, pour combien.
function goneFieldsHtml(item, data) {
  return t`<fieldset class="large identity-fields"><legend>Sorti du stock (vendu, donné, jeté, perdu)</legend>
        <label class="field"><span>Le</span><input name="gone_date" type="date" value="${escapeHtml(item.gone_date || "")}"></label>
        <label class="field"><span>Comment</span><select name="gone_reason"><option value="">—</option>${Object.entries(
          data.gone_reasons || {},
        )
          .map(
            ([value, label]) =>
              `<option value="${value}"${value === item.gone_reason ? " selected" : ""}>${escapeHtml(t(label))}</option>`,
          )
          .join("")}</select></label>
        <label class="field"><span>À qui</span><input name="gone_to" maxlength="80" value="${escapeHtml(item.gone_to || "")}"></label>
        <label class="field"><span>Pour combien</span><input name="gone_price" maxlength="80" value="${escapeHtml(item.gone_price || "")}" placeholder="80 €"></label>
        <p class="note">Avec une date, l'article quitte le stock (plus d'alerte, plus compté dans la valeur) mais reste retrouvable : « Sortis du stock » en bas de la liste.</p>
      </fieldset>`;
}

/** Lignes à ajouter et retirer (fournisseurs, champs libres, entretiens). */
function bindRows() {
  const bindRemove = () =>
    content.querySelectorAll("[data-remove-supplier], [data-remove-row]").forEach((button) => {
      button.onclick = () => button.parentElement.remove();
    });
  bindRemove();
  [
    ["#add-supplier", "#suppliers", supplierRowHtml],
    ["#add-custom", "#custom-fields", customRowHtml],
    ["#add-task", "#tasks", taskRowHtml],
  ].forEach(([button, box, html]) => {
    $(button).onclick = () => {
      $(box).insertAdjacentHTML("beforeend", html());
      bindRemove();
      $(box).lastElementChild.querySelector("input").focus();
    };
  });
}

function bindItem(item, data) {
  const base = "/api/workshop/stock/items/" + encodeURIComponent(item.id);
  const refresh = () => showItem(item.id).catch(showError);
  bindRows();
  const check = $("#check-prices");
  if (check) check.onclick = () => checkPrices(check, item, refresh);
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
  $("#edit-item").onsubmit = (event) => saveItem(event, base, refresh);
  bindAttachments(item, data.attachments_root, refresh);
  content.querySelectorAll("[data-done]").forEach((button) => {
    button.onclick = async () => {
      try {
        await api(`${base}/maintenance/${encodeURIComponent(button.dataset.done)}/done`, { method: "POST" });
        toast(t("Noté : le prochain est recalé"));
        refresh();
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
  $("#duplicate-item").onclick = async () => {
    try {
      const copy = await api(base + "/duplicate", { method: "POST" });
      toast(t`Copie créée : ${copy.name}`);
      location.hash = `#/atelier?article=${encodeURIComponent(copy.id)}`;
    } catch (error) {
      toast(error.message, true);
    }
  };
  $("#print-label").onclick = () =>
    printLabel(
      "item",
      item.id,
      item.name,
      ["#" + item.asset, item.place_path, item.location].filter(Boolean).join(" · "),
    );
  $("#remove-item").onclick = () => removeItem(item, base);
}

// « Vérifier les prix » : relire les pages des fournisseurs.
async function checkPrices(check, item, refresh) {
  check.disabled = true;
  check.textContent = t("Lecture des pages…");
  try {
    await api(`/api/workshop/prices/${encodeURIComponent(item.id)}/check`, { method: "POST" });
    refresh();
  } catch (error) {
    toast(error.message, true);
    check.disabled = false;
  }
}

// Tout ce que dit le formulaire de la fiche, prêt à envoyer.
function readItemForm(form) {
  const fields = Object.fromEntries(new FormData(form));
  fields.machines = [...form.querySelectorAll("[name=machines]:checked")].map((box) => box.value);
  fields.tool = form.querySelector("[name=tool]").checked;
  for (const flag of ["insured", "warranty_lifetime"]) fields[flag] = form.querySelector(`[name=${flag}]`).checked;
  const rows = (selector) =>
    [...form.querySelectorAll(selector)].map((row) => ({
      id: row.dataset.id,
      ...Object.fromEntries([...row.querySelectorAll("[data-key]")].map((input) => [input.dataset.key, input.value])),
    }));
  fields.suppliers = rows("[data-supplier]");
  fields.custom_fields = rows("[data-custom]");
  fields.maintenance = rows("[data-task]");
  return fields;
}

// « Enregistrer » la fiche.
async function saveItem(event, base, refresh) {
  event.preventDefault();
  const fields = readItemForm(event.target);
  try {
    await api(base, { method: "PATCH", json: fields });
    toast(t("Enregistré"));
    refresh();
  } catch (error) {
    toast(error.message, true);
  }
}

// « Retirer l'article » : ses photos et documents restent dans les fichiers.
async function removeItem(item, base) {
  const ok = await confirmAction({
    title: t`Retirer ${item.name} du stock ?`,
    text: t("Ses photos et documents restent dans tes fichiers."),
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
}

export async function showItem(itemId) {
  const [item, data, watched] = await Promise.all([
    api("/api/workshop/stock/items/" + encodeURIComponent(itemId)),
    api("/api/workshop/stock"),
    api("/api/workshop/prices").catch(() => []),
  ]);
  const prices = Object.fromEntries(watched.filter((link) => link.item === item.id).map((link) => [link.url, link]));
  content.innerHTML = itemHtml(item, data, prices);
  bindItem(item, data);
}
