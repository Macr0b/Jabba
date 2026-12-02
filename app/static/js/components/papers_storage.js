// Papiers, réglages : où ranger chaque fichier (un modèle comme « {annee}/{expediteur}/{titre} », les
// chemins de stockage de Paperless-ngx), la page intercalaire (scanner une pile d'un coup) et « Tout
// exporter » (la porte de sortie et la sauvegarde lisible).
// Serveur : services/papers_paths.py, services/papers_separator.py, services/papers_export.py.
//
// Sommaire :
//   partagé : storageHtml(data), bindStorage(refresh)
//   interne : EXAMPLES
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const EXAMPLES = ["{annee}/{nom}", "{annee}/{expediteur}/{titre}", "{expediteur}/{type}/{annee}-{mois} {titre}"];

export function storageHtml(data) {
  const examples = EXAMPLES.map(
    (example) =>
      `<button class="stock-chip" type="button" data-template="${escapeHtml(example)}">${escapeHtml(example)}</button>`,
  ).join("");
  return t`<section class="card pad paper-list"><h2>Rangement des fichiers</h2>
      <p class="note">Où chaque document est rangé dans « ${escapeHtml(data.root)} ». Possibles : {annee}, {mois}, {jour}, {expediteur}, {type}, {titre}, {numero}, {nom} (le nom d'origine). Le fichier suit quand tu corriges un document.</p>
      <form class="inline-form" id="template-form"><input name="template" required maxlength="200" value="${escapeHtml(data.path_template)}" aria-label="Modèle de rangement">
        <button class="btn" type="submit">Enregistrer et tout ranger</button></form>
      <div class="stock-chips">${examples}</div></section>
    <section class="card pad paper-list"><h2>Scanner une pile d'un coup</h2>
      <p class="note">Imprime la page intercalaire, glisse-la entre chaque document, puis scanne toute la pile en un seul PDF (dans « À classer » ou en le déposant) : Jabba en fait un document par morceau et met le gros scan à la corbeille.</p>
      <a class="btn" href="/api/papers/separator" target="_blank" rel="noopener">Page intercalaire à imprimer</a></section>
    <section class="card pad paper-list"><h2>Tout exporter</h2>
      <p class="note">Un .zip avec chaque document original, un tableau (papiers.csv, pour Excel ou Numbers) et toutes les infos, texte lu compris (papiers.json) : ta sauvegarde, lisible partout, et de quoi partir ailleurs.</p>
      <a class="btn" href="/api/papers/export" download>Télécharger le .zip</a></section>`;
}

export function bindStorage(refresh) {
  const form = $("#template-form");
  if (!form) return;
  form.onsubmit = async (event) => {
    event.preventDefault();
    try {
      const answer = await api("/api/papers/template", {
        method: "PUT",
        json: { template: form.elements.template.value },
      });
      toast(t`Rangé : ${answer.moved} fichier(s) déplacé(s)`);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  document.querySelectorAll("[data-template]").forEach((chip) => {
    chip.onclick = () => {
      form.elements.template.value = chip.dataset.template;
      form.elements.template.focus();
    };
  });
}
