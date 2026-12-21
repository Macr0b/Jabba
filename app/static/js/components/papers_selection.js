// Papiers : choisir plusieurs documents, puis agir sur tous d'un coup — la barre d'actions d'une messagerie et le
// « bulk edit » de Paperless-ngx : ajouter ou retirer une étiquette, changer l'expéditeur ou le type,
// marquer vérifié, supprimer (corbeille), ou fusionner en un seul document (dans l'ordre des touchers).
// Tout tient sur une ligne, même au téléphone : une liste « Changer… », « Fusionner » et « Supprimer ».
// Serveur : services/papers_bulk.py, services/papers_pdf.py.
//
// Sommaire :
//   partagé : selectionHtml(selected, selecting, data), bindSelection(selected, state, refresh, data)
//   interne : actionsHtml, bulk, merge
import { confirmAction, toast } from "./dialogs.js";
import { copyTo, fileInto } from "./papers_doc_tools.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

/** Une seule liste « Changer… » (comme le menu d'actions d'une messagerie) : une famille par action, une ligne par choix. */
function actionsHtml(data) {
  const group = (action, label, list, none) =>
    `<optgroup label="${escapeHtml(label)}">${none ? `<option value="${action}:">${escapeHtml(none)}</option>` : ""}${list
      .map((entry) => `<option value="${action}:${entry.id}">${escapeHtml(entry.name)}</option>`)
      .join("")}</optgroup>`;
  return `<select data-bulk aria-label="${escapeHtml(t("Changer les documents choisis"))}"><option value="" selected disabled>${escapeHtml(t("Changer…"))}</option>
      <option value="folder:">${escapeHtml(t("Ranger dans…"))}</option>
      <option value="copy:">${escapeHtml(t("Copier vers…"))}</option>
      <option value="checked:">${escapeHtml(t("Marquer vérifié"))}</option>
      ${group("add_tag", t("Ajouter l'étiquette"), data.tags)}${group("remove_tag", t("Retirer l'étiquette"), data.tags)}
      ${group("correspondent", t("Expéditeur"), data.correspondents, t("(aucun)"))}${group("type", t("Type"), data.types, t("(aucun)"))}</select>`;
}

export function selectionHtml(selected, selecting, data) {
  if (!selecting)
    return `<button class="btn btn-small" type="button" id="papers-select">${escapeHtml(t("Sélectionner"))}</button>`;
  const off = selected.length ? "" : " disabled";
  return `<div class="actions papers-selection"><strong>${escapeHtml(t`${selected.length} choisi(s)`)}</strong>
      <button class="btn btn-small" type="button" id="papers-all">${escapeHtml(t("Tout choisir"))}</button>
      <fieldset class="papers-bulk"${off}>${actionsHtml(data)}
        <button class="btn btn-small" type="button" id="papers-merge"${selected.length < 2 ? " disabled" : ""}>${escapeHtml(t("Fusionner"))}</button>
        <button class="btn btn-small btn-danger" type="button" data-bulk-button="delete">${escapeHtml(t("Supprimer"))}</button></fieldset>
      <button class="btn btn-small" type="button" id="papers-select">${escapeHtml(t("Terminé"))}</button></div>`;
}

async function bulk(selected, action, value, refresh) {
  if (action === "delete") {
    const ok = await confirmAction({
      title: t`Supprimer ${selected.length} document(s) ?`,
      text: t("Ils partent dans la corbeille (30 jours), d'où tu peux les remettre."),
      confirmLabel: t("Supprimer"),
      danger: true,
    });
    if (!ok) return;
  }
  try {
    const answer = await api("/api/papers/bulk", { method: "POST", json: { ids: [...selected], action, value } });
    toast(t`${answer.changed} document(s) modifié(s)`);
    if (action === "delete") selected.length = 0;
    refresh();
  } catch (error) {
    toast(error.message, true);
  }
}

async function merge(selected, state, button) {
  button.disabled = true;
  try {
    const document = await api("/api/papers/merge", { method: "POST", json: { ids: [...selected] } });
    state.selecting = false;
    selected.length = 0;
    location.hash = `#/papiers?doc=${encodeURIComponent(document.id)}`;
  } catch (error) {
    toast(error.message, true);
    button.disabled = false;
  }
}

export function bindSelection(selected, state, refresh, data) {
  $("#papers-select").onclick = () => {
    state.selecting = !state.selecting;
    selected.length = 0;
    refresh();
  };
  document.querySelectorAll("[data-pick]").forEach((card) => {
    card.onclick = (event) => {
      event.preventDefault();
      const index = selected.indexOf(card.dataset.pick);
      if (index >= 0) selected.splice(index, 1);
      else selected.push(card.dataset.pick);
      refresh();
    };
  });
  const all = $("#papers-all");
  if (all)
    all.onclick = () => {
      for (const doc of data.documents) if (!selected.includes(doc.id)) selected.push(doc.id);
      refresh();
    };
  const change = document.querySelector("[data-bulk]");
  if (change)
    change.onchange = () => {
      const [action, value] = change.value.split(":");
      change.value = "";
      if (action === "folder") return fileInto([...selected], "", refresh);
      if (action === "copy") return copyTo([...selected]);
      bulk(selected, action, value || null, refresh);
    };
  document.querySelectorAll("[data-bulk-button]").forEach((button) => {
    button.onclick = () => bulk(selected, button.dataset.bulkButton, null, refresh);
  });
  const fuse = $("#papers-merge");
  if (fuse) fuse.onclick = () => merge(selected, state, fuse);
}
