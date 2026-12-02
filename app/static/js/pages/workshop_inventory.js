// Mémoire d'atelier, onglet Inventaire : les chiffres du stock (nombre d'articles et valeur d'achat
// par grande catégorie et par emplacement), ce qui demande de l'attention (à racheter, garanties,
// entretiens en retard), la veille des prix des fournisseurs, et le stock en tableur : exporter, importer.
// Données sur le serveur (services/workshop_inventory.py).
//
// Sommaire :
//   partagé : showInventory()
//   interne : euros, groupTableHtml, attentionHtml, pricesHtml, inventoryHtml, bindInventory
import { toast } from "../components/dialogs.js";
import { priceHtml, sinceText, sparklineHtml } from "../components/price_watch.js";
import { workshopTabsHtml } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDay } from "../core/format.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

const euros = (value) => value.toLocaleString("fr-FR", { style: "currency", currency: "EUR" });

function groupTableHtml(title, groups, emptyName) {
  if (!groups.length) return "";
  const rows = groups
    .map(
      (group) =>
        `<tr><th scope="row">${escapeHtml(group.name || emptyName)}</th><td>${group.count}</td><td>${euros(group.value)}</td></tr>`,
    )
    .join("");
  return `<section class="card pad"><h2>${escapeHtml(title)}</h2>
      <table class="inventory-table"><thead><tr><th></th><th>${t("Articles")}</th><th>${t("Valeur d'achat")}</th></tr></thead><tbody>${rows}</tbody></table></section>`;
}

function attentionHtml(data) {
  const link = (id, text) =>
    `<a class="link" href="#/atelier?article=${encodeURIComponent(id)}">${escapeHtml(text)}</a>`;
  const rows = [
    ...data.low.map((item) => `<li>${link(item.id, item.name)} — ${t("à racheter")}</li>`),
    ...data.warranty_soon.map(
      (item) => `<li>${link(item.id, item.name)} — ${t`garantie jusqu'au ${formatDay(item.until)}`}</li>`,
    ),
    ...data.maintenance_late.map(
      (task) =>
        `<li>${link(task.item, task.name)} — ${escapeHtml(task.title)} (${t`prévu le ${formatDay(task.next)}`})</li>`,
    ),
  ];
  return t`<section class="card pad"><h2>À regarder</h2>
      ${rows.length ? `<ul class="supplier-links">${rows.join("")}</ul>` : t`<p class="note">Rien : rien à racheter, aucune garantie qui finit, aucun entretien en retard.</p>`}</section>`;
}

/** Veille des prix : chaque lien fournisseur du stock, ce que Jabba y a lu, et quand. */
function pricesHtml(prices) {
  if (!prices.length) return "";
  const rows = prices
    .map(
      (link) =>
        `<li><a class="link" href="#/atelier?article=${encodeURIComponent(link.item)}"><strong>${escapeHtml(link.name)}</strong></a>
          <span class="note">${escapeHtml(t`chez ${link.supplier}`)} · ${escapeHtml(sinceText(link.checked))}</span><br>
          <span class="price-watch">${priceHtml(link)} ${sparklineHtml(link.history)}</span></li>`,
    )
    .join("");
  return t`<section class="card pad"><h2>Veille des prix</h2>
      <p class="note">Chaque lien fournisseur est relu une fois par jour. Alerte si le prix baisse de 5 % ou plus, s'il atteint le prix voulu, ou au retour en stock.</p>
      <ul class="supplier-links">${rows}</ul></section>`;
}

function inventoryHtml(data, prices = []) {
  return t`<div class="header"><div><h1>Mémoire d'atelier</h1><p class="subtitle">L'inventaire : ce que tu as, ce que ça vaut, ce qui demande de l'attention.</p></div></div>
    ${workshopTabsHtml("inventory", data.low.length)}
    <div class="inventory-totals">
      <section class="card pad"><p class="note">Articles</p><p class="inventory-big">${data.count}</p></section>
      <section class="card pad"><p class="note">Valeur d'achat</p><p class="inventory-big">${euros(data.value)}</p></section>
    </div>
    ${attentionHtml(data)}
    ${pricesHtml(prices)}
    ${groupTableHtml(t("Par grande catégorie"), data.by_category, t("Sans catégorie"))}
    ${groupTableHtml(t("Par emplacement"), data.by_place, t("Sans emplacement"))}
    <section class="card pad"><h2>Tableur</h2>
      <p class="note">Tout le stock dans un fichier pour Excel ou Numbers ; ou l'inverse : remplir le stock d'un coup à partir d'un tableau (mêmes colonnes que l'export, ou l'export CSV de Homebox ; les noms déjà là sont passés, les catégories et emplacements manquants sont créés).</p>
      <div class="actions"><a class="btn" href="/api/workshop/stock/export.csv" download>Exporter (CSV)</a>
        <label class="btn">Importer un CSV<input type="file" id="import-file" accept=".csv,text/csv" hidden></label></div>
    </section>`;
}

function bindInventory() {
  const input = $("#import-file");
  input.onchange = async () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    try {
      const result = await api("/api/workshop/stock/import", { method: "POST", json: { text: await file.text() } });
      const skipped = result.skipped.length ? t` · ${result.skipped.length} passés (déjà là ou illisibles)` : "";
      toast(t`${result.added} articles ajoutés` + skipped);
      showInventory().catch(showError);
    } catch (error) {
      toast(error.message, true);
    }
  };
}

export async function showInventory() {
  const [data, prices] = await Promise.all([
    api("/api/workshop/stock/stats"),
    api("/api/workshop/prices").catch(() => []),
  ]);
  content.innerHTML = inventoryHtml(data, prices);
  bindInventory();
}
