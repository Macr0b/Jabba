// Papiers, fiche d'un document : ses champs à toi (montant, échéance…), « Partager » (la feuille de partage
// du téléphone, comme une appli de scanner ; sinon le téléchargement), « Tourner » (toutes les pages ou certaines)
// et « Découper » (des morceaux de pages qui deviennent des documents). Serveur : services/papers.py, services/papers_pdf.py.
//
// Sommaire :
//   partagé : docFieldsHtml(doc, data), readDocFields(form), docToolsHtml(doc), bindDocTools(doc, refresh),
//             fileInto(ids, current, refresh), copyTo(ids)
//   interne : INPUT_TYPES, formatsHtml, rotateHtml, share, split, rotate
import { toast } from "./dialogs.js";
import { pickFolder } from "./folder_picker.js";
import { pickPaperFolder } from "./papers_folder_picker.js";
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

/** Télécharger autrement : un PDF léger (pour un courriel) ou les pages en images JPEG. */
function formatsHtml(doc) {
  const base = `/api/papers/${encodeURIComponent(doc.id)}/download?as=`;
  return t`<details class="paper-split"><summary>Télécharger en…</summary><div class="actions">
      <a class="btn btn-small" href="${base}light" download>PDF léger (courriel)</a>
      <a class="btn btn-small" href="${base}jpeg" download>Images JPEG</a></div></details>`;
}

function rotateHtml(doc) {
  const several = doc.name.toLowerCase().endsWith(".pdf") && doc.pages > 1;
  const pages = several
    ? t`<input name="pages" placeholder="toutes, ou 2, 4-5" aria-label="Pages à tourner (vide : toutes)">`
    : "";
  return t`<details class="paper-split"><summary>Tourner</summary>
      <form class="inline-form" id="paper-rotate">${pages}
        <button class="btn" type="submit" value="270" aria-label="Tourner d'un quart de tour à gauche">↺</button>
        <button class="btn" type="submit" value="90" aria-label="Tourner d'un quart de tour à droite">↻</button>
        <button class="btn" type="submit" value="180" aria-label="Retourner (demi-tour)">180°</button></form></details>`;
}

export function docToolsHtml(doc) {
  const split =
    doc.name.toLowerCase().endsWith(".pdf") && doc.pages > 1
      ? t`<details class="paper-split"><summary>Découper en plusieurs documents</summary>
          <form class="inline-form" id="paper-split"><input name="ranges" required placeholder="1-2, 3, 4-${doc.pages}" aria-label="Morceaux de pages">
            <button class="btn" type="submit">Découper</button></form>
          <p class="note">Chaque morceau devient un document ; celui-ci reste, à supprimer si tu veux.</p></details>`
      : "";
  const where = doc.folder ? doc.folder.replaceAll("/", " › ") : t("Rangement automatique");
  return `<button class="btn" type="button" id="paper-folder" title="${escapeHtml(t("Ranger dans…"))}">📁 ${escapeHtml(where)}</button>
    <button class="btn" type="button" id="paper-share">${escapeHtml(t("Partager"))}</button>
    ${doc.status === "ready" ? `<a class="btn" href="#/papiers?signer=${encodeURIComponent(doc.id)}">${escapeHtml(t("✍️ Remplir et signer"))}</a>` : ""}
    <details class="paper-more"><summary class="btn">${escapeHtml(t("Plus…"))}</summary>
      <div class="paper-more-panel card pad">
        <button class="btn btn-small" type="button" id="paper-copy">${escapeHtml(t("Copier vers…"))}</button>
        ${formatsHtml(doc)}${rotateHtml(doc)}${split}
        <div class="actions"><button class="btn btn-small" type="button" id="paper-reprocess">${escapeHtml(t("Relire le texte"))}</button>
          <button class="btn btn-small btn-danger" type="button" id="paper-delete">${escapeHtml(t("Supprimer"))}</button></div></div></details>`;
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

async function rotate(doc, form, angle) {
  try {
    await api(`/api/papers/${encodeURIComponent(doc.id)}/rotate`, {
      method: "POST",
      json: { angle: Number(angle), pages: form.elements.pages ? form.elements.pages.value : "" },
    });
    toast(t("Tourné : relecture en cours"));
    setTimeout(() => window.dispatchEvent(new Event("hashchange")), 1500);
  } catch (error) {
    toast(error.message, true);
  }
}

/** « Ranger dans… » et « Copier vers… » : pour un document (ici) ou plusieurs (la sélection). */
export async function fileInto(ids, current, refresh) {
  const folder = await pickPaperFolder({ current });
  if (folder === null) return;
  try {
    await api("/api/papers/folder", { method: "POST", json: { ids, folder } });
    toast(folder ? t`Rangé dans ${folder.replaceAll("/", " › ")}` : t("Rangé automatiquement"));
    refresh();
  } catch (error) {
    toast(error.message, true);
  }
}

export async function copyTo(ids) {
  const destination = await pickFolder({ title: t("Copier vers…"), confirmLabel: t("Copier ici") });
  if (!destination) return;
  try {
    const answer = await api("/api/papers/export-to", { method: "POST", json: { ids, destination } });
    toast(t`${answer.copied} copie(s) dans ${destination}`);
  } catch (error) {
    toast(error.message, true);
  }
}

export function bindDocTools(doc, refresh) {
  const more = document.querySelector(".paper-more");
  // « Plus… » se referme quand on touche ailleurs, comme un menu.
  more.ontoggle = () => {
    if (!more.open) return;
    const close = (event) => {
      if (more.contains(event.target)) return;
      more.open = false;
      document.removeEventListener("click", close);
    };
    setTimeout(() => document.addEventListener("click", close));
  };
  $("#paper-folder").onclick = () => fileInto([doc.id], doc.folder || "", refresh);
  $("#paper-copy").onclick = () => copyTo([doc.id]);
  $("#paper-share").onclick = () => share(doc);
  const turn = $("#paper-rotate");
  turn.onsubmit = (event) => {
    event.preventDefault();
    rotate(doc, turn, event.submitter.value);
  };
  const form = $("#paper-split");
  if (form)
    form.onsubmit = (event) => {
      event.preventDefault();
      split(doc, form);
    };
}
