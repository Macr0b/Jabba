// Mémoire d'atelier : la fiche d'un article du stock. Quantité (− +), où racheter, numéro
// d'inventaire, emplacement, identification (marque, modèle, série), achat et garantie, machines,
// fournisseurs, photos et documents, étiquette QR.
// Données sur le serveur (services/workshop_stock.py).
//
// Sommaire :
//   partagé : showItem(id)
//   interne : supplierRowHtml, supplierLinksHtml, headerNote, itemHtml, bindItem
import { attachmentsHtml, bindAttachments } from "../components/item_attachments.js";
import { confirmAction, toast } from "../components/dialogs.js";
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
  return parts.filter(Boolean).join(" — ");
}

function itemHtml(item, data) {
  const machines = data.machines
    .map(
      (machine) =>
        `<label class="checkbox"><input type="checkbox" name="machines" value="${escapeHtml(machine.id)}"${item.machines.includes(machine.id) ? " checked" : ""}> ${escapeHtml(machine.name)}</label>`,
    )
    .join("");
  const units = data.units.map((unit) => `<option value="${escapeHtml(unit)}">`).join("");
  const warranty = item.warranty_until
    ? item.warranty_soon
      ? t` <span class="badge p-warn">Garantie jusqu'au ${formatDay(item.warranty_until)}</span>`
      : t` <span class="badge">Garantie jusqu'au ${formatDay(item.warranty_until)}</span>`
    : "";
  return t`<p><a class="link" href="#/atelier?vue=stock">← Tout le stock</a></p>
    <div class="header"><div><h1>${escapeHtml(item.name)}</h1><p class="subtitle">${headerNote(item)}${warranty}</p></div>
      <div class="actions"><button class="btn" type="button" id="print-label">Étiquette QR</button>
        <button class="btn" type="button" id="remove-item">Retirer l'article</button></div></div>
    <section class="card pad stock-big">
      <button class="btn" type="button" data-step="-1" aria-label="Un de moins">−</button>
      <span><strong class="stock-count">${quantityText(item)}</strong>${item.low ? t` <span class="badge p-warn">À racheter</span>` : ""}
        ${item.threshold !== null ? t`<br><span class="note">Alerte à partir de ${item.threshold}</span>` : ""}</span>
      <button class="btn" type="button" data-step="1" aria-label="Un de plus">+</button>
    </section>
    ${supplierLinksHtml(item.suppliers)}
    ${attachmentsHtml(item)}
    <form class="card pad workshop-form" id="edit-item">
      <label class="field"><span>Nom</span><input name="name" required maxlength="80" value="${escapeHtml(item.name)}"></label>
      <label class="field"><span>Catégorie</span><select name="category"><option value="">(aucune)</option>${treeOptions(data.categories, item.category)}</select></label>
      <label class="field"><span>Emplacement</span><select name="place"><option value="">(aucun)</option>${treeOptions(data.locations, item.place)}</select></label>
      <label class="field"><span>Précision</span><input name="location" maxlength="80" value="${escapeHtml(item.location)}" placeholder="tiroir du haut"></label>
      <label class="field"><span>Quantité</span><input name="quantity" inputmode="decimal" value="${item.quantity}" required></label>
      <label class="field"><span>Unité</span><input name="unit" list="stock-units" maxlength="80" value="${escapeHtml(item.unit)}"></label>
      <label class="field"><span>Alerte à partir de</span><input name="threshold" inputmode="decimal" value="${item.threshold ?? ""}" placeholder="vide : pas d'alerte"></label>
      <datalist id="stock-units">${units}</datalist>
      <label class="field large"><span>Note</span><textarea name="note" rows="2" maxlength="5000">${escapeHtml(item.note)}</textarea></label>
      <fieldset class="large identity-fields"><legend>Identification et achat</legend>
        <label class="field"><span>Marque</span><input name="brand" maxlength="80" value="${escapeHtml(item.brand || "")}" placeholder="Makita"></label>
        <label class="field"><span>Modèle</span><input name="model" maxlength="120" value="${escapeHtml(item.model || "")}" placeholder="DHP482"></label>
        <label class="field"><span>Numéro de série</span><input name="serial" maxlength="120" value="${escapeHtml(item.serial || "")}"></label>
        <label class="field"><span>Acheté le</span><input name="purchase_date" type="date" value="${escapeHtml(item.purchase_date || "")}"></label>
        <label class="field"><span>Prix d'achat</span><input name="purchase_price" maxlength="80" value="${escapeHtml(item.purchase_price || "")}" placeholder="129 €"></label>
        <label class="field"><span>Magasin</span><input name="purchase_shop" maxlength="80" value="${escapeHtml(item.purchase_shop || "")}"></label>
        <label class="field"><span>Garantie jusqu'au</span><input name="warranty_until" type="date" value="${escapeHtml(item.warranty_until || "")}"></label>
        <p class="note">Une alerte arrive un mois avant la fin de la garantie.</p>
      </fieldset>
      <fieldset class="large stock-machines"><legend>Machines qui l'utilisent</legend>${machines || t`<p class="note">Aucune machine dans l'onglet Machines.</p>`}</fieldset>
      <fieldset class="large"><legend>Fournisseurs</legend><div id="suppliers">${item.suppliers.map(supplierRowHtml).join("")}</div>
        <button class="btn btn-small" type="button" id="add-supplier">Ajouter un fournisseur</button></fieldset>
      <div class="actions"><button class="btn btn-primary" type="submit">Enregistrer</button></div>
    </form>`;
}

function bindItem(item, data) {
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
  bindAttachments(item, data.attachments_root, refresh);
  $("#print-label").onclick = () =>
    printLabel(
      "item",
      item.id,
      item.name,
      ["#" + item.asset, item.place_path, item.location].filter(Boolean).join(" · "),
    );
  $("#remove-item").onclick = async () => {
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
  };
}

export async function showItem(itemId) {
  const [item, data] = await Promise.all([
    api("/api/workshop/stock/items/" + encodeURIComponent(itemId)),
    api("/api/workshop/stock"),
  ]);
  content.innerHTML = itemHtml(item, data);
  bindItem(item, data);
}
