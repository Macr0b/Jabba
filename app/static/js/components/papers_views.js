// Papiers : les vues enregistrées (une recherche et ses filtres, rappelés d'un toucher), comme Paperless-ngx.
// Serveur : services/papers.py.
//
// Sommaire :
//   partagé : viewsHtml(data, view), bindViews(data, view, refresh)
//   interne : filtering
import { confirmAction, toast } from "./dialogs.js";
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
      const name = await confirmAction({
        title: t("Enregistrer la vue"),
        text: t("Son nom, par exemple : Factures de l'année."),
        field: "",
        confirmLabel: t("Enregistrer"),
      });
      if (!name) return;
      const { q, ...filters } = view;
      api("/api/papers/lists/views", { method: "POST", json: { name, q, filters } }).then(refresh, (error) =>
        toast(error.message, true),
      );
    };
}
