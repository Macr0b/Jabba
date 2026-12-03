// Papiers : les expéditeurs, les types et les étiquettes, et les mots qui les font reconnaître tout seuls
// dans un nouveau document (comme les « règles d'association » de Paperless-ngx). Sans mots, Jabba
// cherche le nom lui-même ; en mode « auto », il apprend aussi de tes documents vérifiés.
// Dans un panneau de l'écran, sans fenêtre par-dessus.
//
// Sommaire :
//   partagé : paperListsHtml(data), bindPaperLists(data, refresh)
//   interne : KINDS, MODE_NAMES, rowHtml
import { confirmAction, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const KINDS = [
  ["correspondents", t("Expéditeurs"), t("Électricité, Banque, Mutuelle…")],
  ["types", t("Types"), t("Facture, Contrat, Fiche de paie…")],
  ["tags", t("Étiquettes"), t("Maison, Voiture, Impôts…")],
];
const MODE_NAMES = {
  auto: t("auto : un des mots, et ce que Jabba apprend"),
  any: t("un des mots"),
  all: t("tous les mots"),
  exact: t("la phrase exacte"),
  none: t("jamais tout seul"),
};

function rowHtml(kind, entry) {
  const modes = Object.entries(MODE_NAMES)
    .map(
      ([value, label]) =>
        `<option value="${value}"${value === entry.mode ? " selected" : ""}>${escapeHtml(label)}</option>`,
    )
    .join("");
  return `<li class="setting-row" data-entry="${entry.id}" data-kind="${kind}">
      <input name="name" value="${escapeHtml(entry.name)}" maxlength="80" aria-label="${escapeHtml(t("Nom"))}">
      <input name="match" value="${escapeHtml(entry.match)}" maxlength="200" placeholder="${escapeHtml(t("mots à reconnaître (sinon : le nom)"))}" aria-label="${escapeHtml(t`Mots qui reconnaissent ${entry.name}`)}">
      <select name="mode" aria-label="${escapeHtml(t("Comment"))}">${modes}</select>
      <button class="btn btn-small" type="button" data-remove-entry aria-label="${escapeHtml(t`Retirer ${entry.name}`)}">×</button></li>`;
}

export function paperListsHtml(data) {
  return KINDS.map(
    ([kind, title, example]) => `<section class="card pad paper-list"><h2>${escapeHtml(title)}</h2>
      <ul class="workshop-list">${data[kind].map((entry) => rowHtml(kind, entry)).join("")}</ul>
      <form class="inline-form" data-add-entry="${kind}"><input name="name" required maxlength="80" placeholder="${escapeHtml(example)}" aria-label="${escapeHtml(t`Ajouter : ${title}`)}">
        <button class="btn" type="submit">${t("Ajouter")}</button></form></section>`,
  ).join("");
}

export function bindPaperLists(data, refresh) {
  const send = async (url, options) => {
    try {
      await api(url, options);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  document.querySelectorAll("[data-add-entry]").forEach((form) => {
    form.onsubmit = (event) => {
      event.preventDefault();
      send(`/api/papers/lists/${form.dataset.addEntry}`, {
        method: "POST",
        json: Object.fromEntries(new FormData(form)),
      });
    };
  });
  document.querySelectorAll("[data-entry]").forEach((row) => {
    const url = `/api/papers/lists/${row.dataset.kind}/${row.dataset.entry}`;
    row.querySelectorAll("input, select").forEach((field) => {
      field.onchange = () =>
        api(url, { method: "PATCH", json: { [field.name]: field.value } }).then(
          () => toast(t("Enregistré")),
          (error) => toast(error.message, true),
        );
    });
    row.querySelector("[data-remove-entry]").onclick = async () => {
      const ok = await confirmAction({
        title: t("Retirer ?"),
        text: t("Les documents le perdent, ils ne sont pas supprimés."),
        confirmLabel: t("Retirer"),
      });
      if (ok) send(url, { method: "DELETE" });
    };
  });
}
