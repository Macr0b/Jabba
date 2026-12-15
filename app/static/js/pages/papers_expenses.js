// Papiers › Notes de frais : « je donne la facture, Jabba remplit la fiche ». Dépose une facture (PDF ou photo)
// ou choisis-la parmi tes papiers : vendeur, numéro, date, articles, HT et TVA arrivent tout seuls,
// modifiables. « Générer la fiche » fait le PDF au style du modèle, les factures à la suite, et le range dans
// Papiers. Données : services/expenses.py ; frais kilométriques : pages/papers_mileage.js.
//
// Sommaire :
//   partagé : showExpenses(), expenseHeader(active), generateHtml(state), bindGenerate(state, again)
//   interne : euros, decimal, settingsHtml, lineHtml, invoiceHtml, draftHtml, historyHtml, readInvoice, pickPaper,
//             bindSettings, bindInvoices, bindAdd, render
import { bindCardRead, cardReadHtml } from "../components/card_read.js";
import { dialogElement, dialogForm, toast } from "../components/dialogs.js";
import { loadMySignature } from "../components/my_signature_card.js";
import { tabsHtml } from "../components/papers_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { timeAgo } from "../core/format.js";
import { t } from "../core/i18n.js";
import { loadingHtml } from "../core/tasks.js";

const euros = (value) =>
  `${Number(value || 0)
    .toFixed(2)
    .replace(".", ",")} €`;
const decimal = (value) => String(value ?? "").replace(".", ",");

export function expenseHeader(active) {
  return (
    t`<div class="header"><div><h1>Papiers</h1><p class="subtitle">Tes documents, tes notes de frais et tes frais kilométriques.</p></div></div>` +
    tabsHtml(active)
  );
}

function settingsHtml(settings) {
  const field = (key, label) =>
    `<label>${escapeHtml(label)}<input name="${key}" value="${escapeHtml(settings[key] || "")}"></label>`;
  return t`<details class="card pad expense-settings"${settings.name ? "" : " open"}><summary><h2>Réglages de la fiche</h2></summary>
    <form id="expense-settings" class="expense-grid">${field("name", t("Nom / Prénom"))}${field("manager", t("Le gérant"))}${field("object", t("Objet par défaut"))}
      <label class="checkbox"><input type="checkbox" name="sign"${settings.sign ? " checked" : ""}> Signer la fiche avec ma signature</label>
      <div class="actions"><button class="btn" type="submit">Enregistrer</button>${cardReadHtml("identity")}</div></form>
    <div id="my-signature" class="expense-signature" hidden></div></details>`;
}

function lineHtml(line) {
  return t`<tr><td><input name="label" value="${escapeHtml(line.label)}" aria-label="Désignation"></td>
    <td><input name="ht" inputmode="decimal" value="${decimal(line.ht)}" aria-label="Coût HT"></td>
    <td><input name="rate" inputmode="decimal" value="${decimal(line.rate)}" aria-label="Taux de TVA"></td>
    <td><input name="tva" inputmode="decimal" value="${decimal(line.tva)}" aria-label="Coût TVA"></td>
    <td><button class="btn btn-small" type="button" data-line-remove aria-label="Retirer l'article">×</button></td></tr>`;
}

function invoiceHtml(invoice) {
  const total = invoice.lines.reduce((sum, line) => sum + line.ht + line.tva, 0);
  const warning = invoice.checked
    ? ""
    : t`<p class="note expense-warning">⚠️ Les articles font ${euros(total)}, la facture dit ${euros(invoice.total_ttc)} : vérifie les montants.</p>`;
  return t`<li class="card pad expense-invoice" data-invoice="${escapeHtml(invoice.id)}">
    <div class="expense-grid"><label>Vendeur<input name="vendor" value="${escapeHtml(invoice.vendor)}"></label>
      <label>N° de facture<input name="number" value="${escapeHtml(invoice.number)}"></label>
      <label>Date<input type="date" name="date" value="${escapeHtml(invoice.date)}"></label></div>
    <table class="expense-lines"><thead><tr><th>Désignation</th><th>HT</th><th>TVA %</th><th>TVA</th><th></th></tr></thead>
      <tbody>${invoice.lines.map(lineHtml).join("")}</tbody></table>${warning}
    <div class="actions"><a class="link" href="#/papiers?doc=${encodeURIComponent(invoice.paper)}">Voir la facture</a>
      <button class="btn btn-small" type="button" data-line-add>Ajouter un article</button>
      <button class="btn btn-small" type="button" data-invoice-remove>Retirer de la fiche</button>
      <button class="btn btn-small btn-primary" type="button" data-invoice-save>Enregistrer</button></div></li>`;
}

function draftHtml(state) {
  const draft = state.draft;
  return t`<section class="card pad"><h2>Fiche en cours</h2>
    <form id="expense-draft" class="expense-grid"><label>Période<input name="period" value="${escapeHtml(draft.period)}"></label>
      <label>Objet<input name="object" value="${escapeHtml(draft.object)}"></label>
      <div class="actions"><button class="btn btn-small" type="submit">Enregistrer</button></div></form>
    <div class="actions expense-add"><label class="btn btn-primary">Déposer une facture<input type="file" id="expense-file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,application/pdf,image/*" hidden></label>
      <button class="btn" type="button" id="expense-pick">Choisir dans Papiers…</button></div>
    <ol class="expense-invoices">${draft.invoices.map(invoiceHtml).join("") || t`<p class="note">Pas encore de facture : dépose-en une, ou choisis-la parmi tes papiers.</p>`}</ol>
    <p class="expense-totals">HT <strong>${euros(draft.totals.ht)}</strong> · TVA <strong>${euros(draft.totals.tva)}</strong> · Total général <strong>${euros(draft.totals.ttc)}</strong></p></section>`;
}

export function generateHtml(state) {
  const trips = state.mileage.trips.length;
  const invoices = state.draft.invoices.length;
  if (!trips && !invoices) return "";
  const both =
    trips && invoices
      ? t`<label class="checkbox"><input type="checkbox" id="expense-with-km" checked> Avec les frais kilométriques (${trips} trajet(s), ${euros(state.mileage.total)}) et le total à rembourser, dans le même PDF</label>`
      : "";
  return t`<section class="card pad"><h2>Générer</h2>${both}
    <p class="note">Le PDF (la fiche, puis les factures) est rangé dans Papiers, numéroté ; la fiche en cours repart à zéro.</p>
    <div class="actions"><button class="btn btn-primary" type="button" id="expense-generate">Générer la fiche</button></div></section>`;
}

function historyHtml(history) {
  if (!history.length) return "";
  return t`<section class="card pad"><h2>Fiches déjà faites</h2><ul class="expense-history">${history
    .map(
      (item) =>
        `<li><a href="#/papiers?doc=${encodeURIComponent(item.document)}">${escapeHtml(item.number)}</a> · ${escapeHtml(item.period)} · ${euros(item.total)} <span class="note">${escapeHtml(timeAgo(item.t))}</span></li>`,
    )
    .join("")}</ul></section>`;
}

function readInvoice(card) {
  const value = (name) => card.querySelector(`[name="${name}"]`).value;
  const number = (input) => Number(String(input.value).replace(",", ".").replace(/\s/g, "")) || 0;
  const lines = [...card.querySelectorAll(".expense-lines tbody tr")].map((row) => ({
    label: row.querySelector('[name="label"]').value,
    ht: number(row.querySelector('[name="ht"]')),
    rate: number(row.querySelector('[name="rate"]')),
    tva: number(row.querySelector('[name="tva"]')),
  }));
  return { id: card.dataset.invoice, vendor: value("vendor"), number: value("number"), date: value("date"), lines };
}

/** Choisir une facture parmi les documents de Papiers (recherche par mot). */
async function pickPaper() {
  const data = await api("/api/papers");
  dialogForm.innerHTML = t`<h2>Choisir une facture</h2><input type="search" id="expense-search" placeholder="Chercher (vendeur, numéro, mot…)" aria-label="Chercher">
    <div class="folder-list" id="expense-papers" role="list"></div>
    <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button></div>`;
  const list = dialogForm.querySelector("#expense-papers");
  const show = (documents) => {
    list.innerHTML = documents
      .slice(0, 40)
      .map(
        (doc) =>
          `<button class="folder-row" type="button" data-paper="${escapeHtml(doc.id)}" role="listitem">${escapeHtml(doc.title)} <span class="note">n° ${doc.asn}${doc.date ? ` · ${escapeHtml(doc.date)}` : ""}</span></button>`,
      )
      .join("");
  };
  show(data.documents);
  dialogForm.querySelector("#expense-search").oninput = async (event) =>
    show((await api("/api/papers?q=" + encodeURIComponent(event.target.value))).documents);
  return new Promise((resolve) => {
    list.onclick = (event) => {
      const button = event.target.closest("[data-paper]");
      if (button) dialogElement.close(button.dataset.paper);
    };
    dialogElement.onclose = () =>
      resolve(["no", ""].includes(dialogElement.returnValue) ? null : dialogElement.returnValue);
    dialogElement.returnValue = "";
    dialogElement.showModal();
  });
}

function bindSettings() {
  const settings = $("#expense-settings");
  bindCardRead(settings, "identity", (read) => {
    // « NOM Prénom », comme sur la fiche (form.name serait le nom du formulaire, pas le champ)
    if (read.name) settings.elements.namedItem("name").value = read.name;
    settings.closest("details").open = true;
  });
  settings.onsubmit = async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    const values = Object.fromEntries(form);
    values.sign = form.has("sign");
    await api("/api/expenses/settings", { method: "PUT", json: values }).catch((error) => toast(error.message, true));
    toast(t("Réglages enregistrés"));
  };
  $("#expense-draft").onsubmit = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.target));
    await api("/api/expenses/draft", { method: "PATCH", json: values }).catch((error) => toast(error.message, true));
    toast(t("Fiche enregistrée"));
  };
}

function bindInvoices() {
  content.querySelectorAll(".expense-invoice").forEach((card) => {
    card.onclick = async (event) => {
      if (event.target.closest("[data-line-remove]")) return event.target.closest("tr").remove();
      if (event.target.closest("[data-line-add]")) {
        card.querySelector("tbody").insertAdjacentHTML("beforeend", lineHtml({ label: "", ht: 0, rate: 20, tva: 0 }));
        return;
      }
      if (event.target.closest("[data-invoice-remove]")) {
        await api(`/api/expenses/invoices/${encodeURIComponent(card.dataset.invoice)}`, { method: "DELETE" });
        return showExpenses();
      }
      if (!event.target.closest("[data-invoice-save]")) return;
      try {
        await api("/api/expenses/draft", { method: "PATCH", json: { invoices: [readInvoice(card)] } });
        toast(t("Facture enregistrée"));
        showExpenses();
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
}

function bindAdd() {
  $("#expense-file").onchange = async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    toast(t("Lecture de la facture…"));
    await api("/api/expenses/upload", { method: "POST", body: form }).catch((error) => toast(error.message, true));
    showExpenses();
  };
  $("#expense-pick").onclick = async () => {
    const paper = await pickPaper();
    if (!paper) return;
    toast(t("Lecture de la facture…"));
    await api("/api/expenses/invoices", { method: "POST", json: { paper } }).catch((error) =>
      toast(error.message, true),
    );
    showExpenses();
  };
}

export function bindGenerate(state, again) {
  const button = $("#expense-generate");
  if (!button) return;
  button.onclick = async () => {
    button.disabled = true;
    const withKm = $("#expense-with-km") ? $("#expense-with-km").checked : !state.draft.invoices.length;
    try {
      const found = await api("/api/expenses/generate", { method: "POST", json: { with_mileage: withKm } });
      toast(t`Fiche ${found.number} rangée dans Papiers`);
      location.hash = `#/papiers?doc=${encodeURIComponent(found.document)}`;
    } catch (error) {
      toast(error.message, true);
      again();
    }
  };
}

function render(state) {
  content.innerHTML =
    expenseHeader("frais") +
    `<div id="expenses-page">${settingsHtml(state.settings)}${draftHtml(state)}${generateHtml(state)}${historyHtml(state.history)}</div>`;
  bindSettings();
  loadMySignature($("#my-signature"));
  bindInvoices();
  bindAdd();
  bindGenerate(state, showExpenses);
}

export async function showExpenses() {
  if (!$("#expenses-page")) content.innerHTML = expenseHeader("frais") + loadingHtml(3);
  render(await api("/api/expenses"));
}
