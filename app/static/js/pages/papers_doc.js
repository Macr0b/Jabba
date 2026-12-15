// Papiers : la fiche d'un document. Son aperçu (toucher pour ouvrir l'original), ce que Jabba a deviné
// (date, expéditeur, type, étiquettes) à corriger d'un geste, « Enregistrer » le marque vérifié,
// ses champs à toi, son texte lu, « Partager », « Découper », « Relire le texte » et « Supprimer »
// (corbeille, 30 jours). Serveur : services/papers.py.
//
// Sommaire :
//   partagé : showPaper(id)
//   interne : optionsHtml, docHtml, bindDoc
import { confirmAction, toast } from "../components/dialogs.js";
import { bindVisibility, loadDeadlines, loadSimilar, visibilityHtml } from "../components/papers_doc_extras.js";
import { bindDocTools, docFieldsHtml, docToolsHtml, readDocFields } from "../components/papers_doc_tools.js";
import { openDocument } from "../components/viewer.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

function optionsHtml(list, selected) {
  return `<option value="">—</option>${list
    .map(
      (entry) =>
        `<option value="${entry.id}"${entry.id === selected ? " selected" : ""}>${escapeHtml(entry.name)}</option>`,
    )
    .join("")}`;
}

function docHtml(doc, data) {
  const file = `/api/papers/${encodeURIComponent(doc.id)}/file`;
  const tags = data.tags
    .map(
      (tag) =>
        `<label class="checkbox"><input type="checkbox" name="tags" value="${tag.id}"${doc.tags.includes(tag.id) ? " checked" : ""}> <span class="stock-chip cat-${tag.color}">${escapeHtml(tag.name)}</span></label>`,
    )
    .join("");
  const status = {
    pending: t("Lecture en cours…"),
    error: t`Lecture impossible : ${doc.error}`,
    ready: doc.ocr ? t`${doc.pages} page(s), texte reconnu sur l'image` : t`${doc.pages} page(s)`,
  }[doc.status];
  return t`<a hidden data-parent href="#/papiers">Papiers</a>
    <div class="paper-detail">
      <a class="paper-thumb big" href="${file}" target="_blank" rel="noopener" data-open-doc>${doc.status === "ready" ? `<img src="/api/papers/${encodeURIComponent(doc.id)}/thumb?v=${escapeHtml((doc.sha256 || "").slice(0, 12))}" alt="${escapeHtml(t("Ouvrir le document"))}" data-drop-if-missing>` : ""}</a>
      <div>
        <h1>${escapeHtml(doc.title)}</h1>
        <p class="subtitle">n° ${doc.asn} · ${escapeHtml(status)}${doc.inbox ? ` · <span class="badge p-warn">${escapeHtml(t("À vérifier"))}</span>` : ""}</p>
        <div class="actions"><a class="btn btn-primary" href="${file}" target="_blank" rel="noopener" data-open-doc>Ouvrir</a>
          <a class="btn" href="${file}" download="${escapeHtml(doc.name)}">Télécharger</a>
          ${doc.archive ? t`<a class="btn" href="${file}?cherchable=1" target="_blank" rel="noopener" data-open-doc>PDF cherchable</a>` : ""}
          ${visibilityHtml(doc)}${docToolsHtml(doc)}</div>
        <section id="paper-deadlines" class="paper-deadlines"></section>
        <form class="workshop-form" id="paper-form">
          <label class="field large"><span>Titre</span><input name="title" required maxlength="200" value="${escapeHtml(doc.title)}"></label>
          <label class="field"><span>Date du document</span><input name="date" type="date" value="${escapeHtml(doc.date)}"></label>
          <label class="field"><span>Expéditeur</span><select name="correspondent">${optionsHtml(data.correspondents, doc.correspondent)}</select></label>
          <label class="field"><span>Type</span><select name="type">${optionsHtml(data.types, doc.type)}</select></label>
          ${docFieldsHtml(doc, data)}
          <fieldset class="large"><legend>Étiquettes</legend>${tags || `<span class="note">${t("Aucune : ajoute-en dans « Réglages ».")}</span>`}</fieldset>
          <label class="field large"><span>Note</span><textarea name="note" rows="2" maxlength="1000">${escapeHtml(doc.note)}</textarea></label>
          <div class="actions"><button class="btn btn-primary" type="submit">${doc.inbox ? t("Enregistrer et marquer vérifié") : t("Enregistrer")}</button></div>
        </form>
        <p class="note"><code>${escapeHtml(doc.path)}</code></p>
        <details><summary>Le texte lu</summary><pre class="paper-text">${escapeHtml(doc.text || t("(rien de lu)"))}</pre></details>
        <section id="paper-similar"></section>
      </div></div>`;
}

function bindDoc(doc) {
  const refresh = () => showPaper(doc.id).catch(showError);
  $("#paper-form").onsubmit = async (event) => {
    event.preventDefault();
    const form = event.target;
    const fields = Object.fromEntries(new FormData(form));
    fields.tags = [...form.querySelectorAll("[name=tags]:checked")].map((box) => box.value);
    fields.fields = readDocFields(form);
    try {
      await api(`/api/papers/${encodeURIComponent(doc.id)}`, { method: "PATCH", json: fields });
      toast(t("Enregistré"));
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  bindDocTools(doc, refresh);
  bindVisibility(doc, refresh);
  // « Ouvrir » : dans la visionneuse de Jabba (avec « Fermer »), pas dans une fenêtre sans retour
  content.querySelectorAll("[data-open-doc]").forEach((link) => {
    link.onclick = (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey) return; // ⌘-clic : à part, comme d'habitude
      event.preventDefault();
      openDocument({ url: link.getAttribute("href"), name: doc.title, download: doc.name });
    };
  });
  loadSimilar(doc);
  loadDeadlines(doc, refresh);
  $("#paper-reprocess").onclick = () =>
    api(`/api/papers/${encodeURIComponent(doc.id)}/reprocess`, { method: "POST" }).then(() => {
      toast(t("Relecture en cours"));
      setTimeout(refresh, 3000);
    }, showError);
  $("#paper-delete").onclick = async () => {
    const ok = await confirmAction({
      title: t`Supprimer ${doc.title} ?`,
      text: t("Le fichier part dans la corbeille (30 jours), d'où tu peux le remettre."),
      confirmLabel: t("Supprimer"),
      danger: true,
    });
    if (!ok) return;
    await api(`/api/papers/${encodeURIComponent(doc.id)}`, { method: "DELETE" }).catch(showError);
    location.hash = "#/papiers";
  };
}

export async function showPaper(id) {
  const [doc, data] = await Promise.all([api("/api/papers/" + encodeURIComponent(id)), api("/api/papers")]);
  content.innerHTML = docHtml(doc, data);
  bindDoc(doc);
  if (doc.status === "pending") setTimeout(() => location.hash.includes(id) && showPaper(id).catch(() => {}), 4000);
}
