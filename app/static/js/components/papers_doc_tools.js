// Papiers, fiche d'un document : ses champs à toi (montant, échéance…), « Partager » (la feuille de partage
// du téléphone, comme Adobe Scan ; sinon le téléchargement) et « Découper » (des morceaux de pages qui
// deviennent des documents). Serveur : services/papers.py, services/papers_pdf.py.
//
// Sommaire :
//   partagé : docFieldsHtml(doc, data), readDocFields(form), docToolsHtml(doc), bindDocTools(doc)
//   interne : INPUT_TYPES, share, split
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const INPUT_TYPES = { text: "text", number: "text", money: "text", date: "date" };

export function docFieldsHtml(doc, data) {
  return data.fields
    .map((field) => {
      const value = (doc.fields || {})[field.id] || "";
      const mode = field.kind === "number" || field.kind === "money" ? ' inputmode="decimal"' : "";
      const unit = field.kind === "money" ? " (€)" : "";
      return `<label class="field"><span>${escapeHtml(field.name + unit)}</span>
        <input type="${INPUT_TYPES[field.kind]}" data-doc-field="${field.id}" value="${escapeHtml(value)}"${mode} maxlength="200"></label>`;
    })
    .join("");
}

export function readDocFields(form) {
  const fields = {};
  form.querySelectorAll("[data-doc-field]").forEach((input) => (fields[input.dataset.docField] = input.value));
  return fields;
}

export function docToolsHtml(doc) {
  const split =
    doc.name.toLowerCase().endsWith(".pdf") && doc.pages > 1
      ? t`<details class="paper-split"><summary>Découper en plusieurs documents</summary>
          <form class="inline-form" id="paper-split"><input name="ranges" required placeholder="1-2, 3, 4-${doc.pages}" aria-label="Morceaux de pages">
            <button class="btn" type="submit">Découper</button></form>
          <p class="note">Chaque morceau devient un document ; celui-ci reste, à supprimer si tu veux.</p></details>`
      : "";
  return `<button class="btn" type="button" id="paper-share">${escapeHtml(t("Partager"))}</button>${split}`;
}

async function share(doc) {
  const url = `/api/papers/${encodeURIComponent(doc.id)}/file`;
  try {
    const blob = await (await fetch(url, { credentials: "same-origin" })).blob();
    const file = new File([blob], doc.name, { type: blob.type });
    if (navigator.canShare?.({ files: [file] })) {
      await navigator.share({ files: [file], title: doc.title });
      return;
    }
  } catch (error) {
    if (error.name === "AbortError") return; // partage annulé
  }
  const link = Object.assign(document.createElement("a"), { href: url, download: doc.name });
  link.click();
  toast(t("Ce navigateur ne sait pas partager un fichier : il est téléchargé."));
}

async function split(doc, form) {
  try {
    const created = await api(`/api/papers/${encodeURIComponent(doc.id)}/split`, {
      method: "POST",
      json: { ranges: form.elements.ranges.value },
    });
    toast(t`${created.length} document(s) créé(s)`);
    location.hash = "#/papiers";
  } catch (error) {
    toast(error.message, true);
  }
}

export function bindDocTools(doc) {
  $("#paper-share").onclick = () => share(doc);
  const form = $("#paper-split");
  if (form)
    form.onsubmit = (event) => {
      event.preventDefault();
      split(doc, form);
    };
}
