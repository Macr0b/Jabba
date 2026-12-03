// Papiers, réglages : champs à toi (texte, nombre, montant, date avec rappel) et règles (« quand un document
// arrive et que… alors… »), comme les champs personnalisés et les workflows de Paperless-ngx.
// Serveur : services/papers_rules.py.
//
// Sommaire :
//   partagé : paperRulesHtml(data), bindPaperRules(refresh)
//   interne : KIND_NAMES, SOURCE_NAMES, fieldRowHtml, ruleRowHtml, ruleFormHtml, options, readRule
import { confirmAction, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const KIND_NAMES = { text: t("Texte"), number: t("Nombre"), money: t("Montant"), date: t("Date") };
const SOURCE_NAMES = {
  any: t("d'où qu'il vienne"),
  upload: t("déposé à la main"),
  folder: t("posé dans « À classer »"),
  mail: t("arrivé par courriel"),
  scan: t("numérisé"),
};

const options = (list, selected) =>
  list
    .map(
      (entry) =>
        `<option value="${entry.id}"${entry.id === selected ? " selected" : ""}>${escapeHtml(entry.name)}</option>`,
    )
    .join("");

function fieldRowHtml(field) {
  const remind = field.remind_days ? t` · prévenir ${field.remind_days} j avant` : "";
  return `<li class="setting-row rule-row" data-list-entry="fields/${field.id}"><span><strong>${escapeHtml(field.name)}</strong>
      <span class="note">${escapeHtml(KIND_NAMES[field.kind] + remind)}</span></span>
      <button class="btn btn-small" type="button" data-list-remove aria-label="${escapeHtml(t`Retirer ${field.name}`)}">×</button></li>`;
}

function ruleFormHtml(rule, data) {
  const when = rule?.when || {};
  const then = rule?.then || { tags: [], fields: {} };
  const tags = data.tags
    .map(
      (tag) =>
        `<label class="checkbox"><input type="checkbox" name="tags" value="${tag.id}"${then.tags.includes(tag.id) ? " checked" : ""}> ${escapeHtml(tag.name)}</label>`,
    )
    .join("");
  const fields = data.fields
    .map(
      (field) =>
        `<label class="field"><span>${escapeHtml(field.name)}</span><input data-rule-field="${field.id}" value="${escapeHtml(then.fields[field.id] || "")}"></label>`,
    )
    .join("");
  return t`<form class="workshop-form" data-rule-form="${rule?.id || ""}">
      <label class="field large"><span>Nom de la règle</span><input name="name" required value="${escapeHtml(rule?.name || "")}" placeholder="Factures d'électricité"></label>
      <label class="field"><span>Quand un document est</span><select name="source">${Object.entries(SOURCE_NAMES)
        .map(
          ([value, label]) =>
            `<option value="${value}"${value === (when.source || "any") ? " selected" : ""}>${escapeHtml(label)}</option>`,
        )
        .join("")}</select></label>
      <label class="field"><span>et son texte contient</span><input name="contains" value="${escapeHtml(when.contains || "")}" placeholder="numéro client 1234"></label>
      <label class="field"><span>et son nom de fichier contient</span><input name="filename" value="${escapeHtml(when.filename || "")}"></label>
      <label class="field"><span>et l'expéditeur du courriel contient</span><input name="sender" value="${escapeHtml(when.sender || "")}" placeholder="edf.fr"></label>
      <label class="field large"><span>Alors, titre (modèle)</span><input name="title" value="${escapeHtml(then.title || "")}" placeholder="{expediteur} {type} {mois} {annee}"></label>
      <label class="field large"><span>Ranger dans (dossier, facultatif)</span><input name="folder" maxlength="300" value="${escapeHtml(then.folder || "")}" placeholder="Admin/Comptabilité/Énergie"></label>
      <label class="field"><span>Expéditeur</span><select name="correspondent"><option value="">—</option>${options(data.correspondents, then.correspondent)}</select></label>
      <label class="field"><span>Type</span><select name="type"><option value="">—</option>${options(data.types, then.type)}</select></label>
      ${tags ? `<fieldset class="large"><legend>${t("Étiquettes")}</legend>${tags}</fieldset>` : ""}${fields}
      <div class="actions"><button class="btn btn-primary" type="submit">${rule ? t("Enregistrer") : t("Ajouter la règle")}</button></div></form>`;
}

function ruleRowHtml(rule, data) {
  return `<li class="setting-row rule-row" data-list-entry="rules/${rule.id}"><span><strong>${escapeHtml(rule.name)}</strong></span>
      <span class="actions"><button class="btn btn-small" type="button" data-rule-edit>${t("Modifier")}</button>
        <button class="btn btn-small" type="button" data-list-remove aria-label="${escapeHtml(t`Retirer ${rule.name}`)}">×</button></span>
      <div class="rule-edit" hidden>${ruleFormHtml(rule, data)}</div></li>`;
}

export function paperRulesHtml(data) {
  return t`<section class="card pad paper-list"><h2>Champs à toi</h2>
      <p class="note">Une information de plus sur chaque document : montant, échéance, numéro de contrat… Une date peut te prévenir avant (fin de garantie, contrat à résilier).</p>
      <ul class="workshop-list">${data.fields.map(fieldRowHtml).join("")}</ul>
      <form class="inline-form field-add" id="field-add"><input name="name" required maxlength="80" placeholder="Échéance" aria-label="Nom du champ">
        <select name="kind" aria-label="Type du champ">${Object.entries(KIND_NAMES)
          .map(([value, label]) => `<option value="${value}">${escapeHtml(label)}</option>`)
          .join("")}</select>
        <input name="remind_days" type="number" min="1" max="365" placeholder="prévenir … j avant" aria-label="Prévenir combien de jours avant">
        <button class="btn" type="submit">Ajouter</button></form></section>
    <section class="card pad paper-list"><h2>Règles</h2>
      <p class="note">Elles passent après ce que Jabba devine, dans l'ordre, et ont le dernier mot. Titre : {expediteur}, {type}, {mois}, {annee}, {date}, {titre}.</p>
      <ul class="workshop-list">${data.rules.map((rule) => ruleRowHtml(rule, data)).join("")}</ul>
      <details><summary>Ajouter une règle</summary>${ruleFormHtml(null, data)}</details></section>`;
}

function readRule(form) {
  const value = (name) => form.elements.namedItem(name).value;
  const fields = {};
  form.querySelectorAll("[data-rule-field]").forEach((input) => {
    if (input.value.trim()) fields[input.dataset.ruleField] = input.value.trim();
  });
  return {
    name: value("name"),
    when: {
      source: value("source"),
      contains: value("contains"),
      filename: value("filename"),
      sender: value("sender"),
    },
    then: {
      title: value("title"),
      correspondent: value("correspondent"),
      type: value("type"),
      folder: value("folder"),
      tags: [...form.querySelectorAll("[name=tags]:checked")].map((box) => box.value),
      fields,
    },
  };
}

export function bindPaperRules(refresh) {
  const send = async (url, options) => {
    try {
      await api(url, options);
      toast(t("Enregistré"));
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  const fieldForm = document.getElementById("field-add");
  if (fieldForm)
    fieldForm.onsubmit = (event) => {
      event.preventDefault();
      send("/api/papers/lists/fields", { method: "POST", json: Object.fromEntries(new FormData(fieldForm)) });
    };
  document.querySelectorAll("[data-rule-form]").forEach((form) => {
    form.onsubmit = (event) => {
      event.preventDefault();
      const id = form.dataset.ruleForm;
      send(id ? `/api/papers/lists/rules/${id}` : "/api/papers/lists/rules", {
        method: id ? "PATCH" : "POST",
        json: readRule(form),
      });
    };
  });
  document.querySelectorAll("[data-rule-edit]").forEach((button) => {
    button.onclick = () => {
      const box = button.closest("li").querySelector(".rule-edit");
      box.hidden = !box.hidden;
    };
  });
  document.querySelectorAll("[data-list-entry] [data-list-remove]").forEach((button) => {
    button.onclick = async () => {
      const ok = await confirmAction({ title: t("Retirer ?"), confirmLabel: t("Retirer") });
      if (ok) send(`/api/papers/lists/${button.closest("[data-list-entry]").dataset.listEntry}`, { method: "DELETE" });
    };
  });
}
