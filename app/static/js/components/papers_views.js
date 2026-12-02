// Papiers : les vues enregistrées (une recherche et ses filtres, rappelés d'un toucher) et la sélection
// de plusieurs documents pour les fusionner en un seul (comme Paperless-ngx). Serveur : services/papers.py,
// services/papers_pdf.py.
//
// Sommaire :
//   partagé : viewsHtml(data, view), bindViews(data, view, refresh), selectionHtml(selected, selecting),
//             bindSelection(selected, state, refresh)
//   interne : filtering
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const filtering = (view) => Boolean(view.q || view.correspondent || view.type || view.tag || view.inbox);

export function viewsHtml(data, view) {
  const chips = data.views
    .map(
      (saved) =>
        `<button class="stock-chip cat-blue" type="button" data-view="${saved.id}">${escapeHtml(saved.name)}</button>` +
        `<button class="btn btn-small" type="button" data-view-remove="${saved.id}" aria-label="${escapeHtml(t`Retirer la vue ${saved.name}`)}">×</button>`,
    )
    .join("");
  const save = filtering(view)
    ? `<button class="btn btn-small" type="button" id="view-save">${escapeHtml(t("Enregistrer cette vue"))}</button>`
    : "";
  return chips || save ? `<div class="stock-chips papers-views">${chips}${save}</div>` : "";
}

export function bindViews(data, view, refresh) {
  document.querySelectorAll("[data-view]").forEach((button) => {
    button.onclick = () => {
      const saved = data.views.find((entry) => entry.id === button.dataset.view);
      Object.assign(view, { q: saved.q, correspondent: "", type: "", tag: "", inbox: false }, saved.filters);
      refresh();
    };
  });
  document.querySelectorAll("[data-view-remove]").forEach((button) => {
    button.onclick = () =>
      api(`/api/papers/lists/views/${button.dataset.viewRemove}`, { method: "DELETE" }).then(refresh, (error) =>
        toast(error.message, true),
      );
  });
  const save = $("#view-save");
  if (save)
    save.onclick = async () => {
      const name = window.prompt(t("Nom de la vue (par exemple : Factures de l'année)"));
      if (!name) return;
      const { q, ...filters } = view;
      api("/api/papers/lists/views", { method: "POST", json: { name, q, filters } }).then(refresh, (error) =>
        toast(error.message, true),
      );
    };
}

export function selectionHtml(selected, selecting) {
  if (!selecting)
    return `<button class="btn btn-small" type="button" id="papers-select">${escapeHtml(t("Sélectionner"))}</button>`;
  return `<div class="actions papers-selection"><span class="note">${escapeHtml(t`${selected.length} choisi(s), dans l'ordre des touchers`)}</span>
      <button class="btn btn-small btn-primary" type="button" id="papers-merge"${selected.length < 2 ? " disabled" : ""}>${escapeHtml(t("Fusionner en un seul document"))}</button>
      <button class="btn btn-small" type="button" id="papers-select">${escapeHtml(t("Annuler"))}</button></div>`;
}

export function bindSelection(selected, state, refresh) {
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
  const merge = $("#papers-merge");
  if (merge)
    merge.onclick = async () => {
      merge.disabled = true;
      try {
        const document = await api("/api/papers/merge", { method: "POST", json: { ids: [...selected] } });
        state.selecting = false;
        selected.length = 0;
        location.hash = `#/papiers?doc=${encodeURIComponent(document.id)}`;
      } catch (error) {
        toast(error.message, true);
        merge.disabled = false;
      }
    };
}
