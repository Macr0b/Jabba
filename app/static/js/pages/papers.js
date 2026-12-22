// Écran Papiers : tes documents lus, rangés et retrouvés (à la Paperless-ngx).
// Déposer (glisser des fichiers, ou le bouton), chercher par n'importe quel mot (même dans un scan),
// filtrer par expéditeur, type, étiquette ou « À vérifier », et une carte par document avec son aperçu.
// Fiche d'un document : pages/papers_doc.js ; expéditeurs, types et étiquettes : components/papers_lists.js.
// Outil de l'appli, à activer dans l'Établi. Données sur le serveur (services/papers.py).
//
// Sommaire :
//   partagé : pages.papiers (écran ; ?doc=… : la fiche d'un document ; ?numeriser : le scanner ; ?signer=… : remplir et signer ;
//             ?onglet=frais / km : notes de frais, frais kilométriques), chipsHtml
//   interne : entityName, view, setupHtml, filtersHtml, snippetHtml, cardHtml, pageHtml, sendFiles, bind, bindDrop, keepFresh
import { toast } from "../components/dialogs.js";
import { pickFolder } from "../components/folder_picker.js";
import { bindPaperLists, paperListsHtml } from "../components/papers_lists.js";
import { bindPaperMail, paperMailHtml } from "../components/papers_mail.js";
import { bindPaperRules, paperRulesHtml } from "../components/papers_rules.js";
import { bindStorage, storageHtml } from "../components/papers_storage.js";
import { bindSelection, selectionHtml } from "../components/papers_selection.js";
import { bindViews, viewsHtml } from "../components/papers_views.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDay } from "../core/format.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";
import { showPaper } from "./papers_doc.js";
import { showScanner } from "./papers_scan.js";
import { showSigner } from "./papers_sign.js";
import { showExpenses } from "./papers_expenses.js";
import { showMileage } from "./papers_mileage.js";
import { tabsHtml } from "../components/papers_tabs.js";
import { tabToolbarHtml } from "../components/tab_toolbar.js";
import { icon } from "../core/icons.js";

// La recherche et les filtres (gardés pendant la visite).
const view = { q: "", correspondent: "", type: "", tag: "", inbox: false };
// Sélection pour fusionner : les documents choisis, dans l'ordre des touchers.
const selection = { selecting: false };
const selected = [];
// Le panneau « Réglages » reste ouvert d'un rafraîchissement à l'autre (ajouter plusieurs règles d'affilée).
let settingsOpen = false;

const entityName = (list, id) => list.find((entry) => entry.id === id)?.name || "";

/** Les étiquettes d'un document, en pastilles de leur couleur. */
export function chipsHtml(data, ids) {
  return ids
    .map((id) => data.tags.find((tag) => tag.id === id))
    .filter(Boolean)
    .map((tag) => `<span class="stock-chip cat-${tag.color}">${escapeHtml(tag.name)}</span>`)
    .join("");
}

function setupHtml() {
  return t`<section class="card pad"><h2>Où ranger tes papiers ?</h2>
      <p class="note">Jabba range chaque document dans ce dossier, par année, et y crée « À classer » : tout fichier qu'on y pose (depuis le scanner, Nextcloud ou Fichiers) entre tout seul.</p>
      <div class="actions"><button class="btn btn-primary" type="button" data-root="/Mes dossiers/Papiers">Utiliser « Mes dossiers › Papiers »</button>
        <button class="btn" type="button" id="choose-root">Choisir un autre dossier</button></div></section>`;
}

function filtersHtml(data) {
  const select = (key, label, list) =>
    `<label>${escapeHtml(label)} <select data-filter="${key}"><option value="">${escapeHtml(t("Tous"))}</option>${list
      .map(
        (entry) =>
          `<option value="${entry.id}"${view[key] === entry.id ? " selected" : ""}>${escapeHtml(entry.name)}</option>`,
      )
      .join("")}</select></label>`;
  return `${viewsHtml(data, view)}<div class="papers-filters">
      <input type="search" id="papers-search" value="${escapeHtml(view.q)}" placeholder="${escapeHtml(t("Un mot du document : edf, assurance, 2024…"))}" aria-label="${escapeHtml(t("Chercher dans les papiers"))}">
      <button class="stock-chip cat-orange" type="button" id="papers-inbox" aria-pressed="${view.inbox}">${escapeHtml(t`À vérifier (${data.counts.inbox})`)}</button>
      ${select("correspondent", t("Expéditeur"), data.correspondents)}${select("type", t("Type"), data.types)}${select("tag", t("Étiquette"), data.tags)}
      ${selectionHtml(selected, selection.selecting, data)}
    </div>`;
}

/** Le passage où sont les mots cherchés, mots surlignés (comme Paperless). */
function snippetHtml(parts) {
  if (!parts || !parts.length) return "";
  const text = parts.map(([words, hit]) => (hit ? `<mark>${escapeHtml(words)}</mark>` : escapeHtml(words))).join("");
  return `<span class="paper-snippet">${text}</span>`;
}

function cardHtml(doc, data) {
  const facts = [
    doc.date && formatDay(doc.date),
    entityName(data.correspondents, doc.correspondent),
    entityName(data.types, doc.type),
  ];
  const status =
    doc.status === "pending"
      ? `<span class="badge p-blue">${escapeHtml(t("Lecture…"))}</span>`
      : doc.status === "error"
        ? `<span class="badge p-red">${escapeHtml(t("Illisible"))}</span>`
        : doc.inbox
          ? `<span class="badge p-warn">${escapeHtml(t("À vérifier"))}</span>`
          : "";
  const order = selected.indexOf(doc.id) + 1;
  const pick = selection.selecting ? ` data-pick="${escapeHtml(doc.id)}" aria-pressed="${order > 0}"` : "";
  return `<a class="paper-card${order ? " picked" : ""}" href="#/papiers?doc=${encodeURIComponent(doc.id)}"${pick}>${order ? `<span class="pick-order">${order}</span>` : ""}
      <span class="paper-thumb">${doc.status === "ready" ? `<img src="/api/papers/${encodeURIComponent(doc.id)}/thumb?v=${escapeHtml((doc.sha256 || "").slice(0, 12))}" alt="" loading="lazy" data-drop-if-missing>` : ""}</span>
      <strong>${escapeHtml(doc.title)}</strong>${status}
      <span class="note">${escapeHtml(facts.filter(Boolean).join(" · "))} · n° ${doc.asn}</span>
      ${snippetHtml(doc.snippet)}
      <span class="stock-chips">${chipsHtml(data, doc.tags)}</span></a>`;
}

function pageHtml(data) {
  const header = t`<div class="header" id="papers-page"><div><h1>Papiers</h1><p class="subtitle">Tes documents, tes notes de frais et tes frais kilométriques.</p></div></div>`;
  const actions = t`<button class="btn" type="button" id="papers-lists" aria-expanded="${settingsOpen}">${icon("settings", 18)}Réglages</button>
        ${data.ready ? t`<a class="btn" href="#/papiers?numeriser">${icon("camera", 18)}Numériser</a>` : ""}
        <label class="btn btn-primary">Déposer des papiers<input type="file" id="papers-files" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,application/pdf,image/*" hidden></label>`;
  const note = escapeHtml(
    t("Dépose un PDF ou une photo : Jabba le lit, le date, le range, et tu le retrouves par n'importe quel mot."),
  );
  if (!data.ready) return header + setupHtml(); // déposer ou régler n'a de sens qu'une fois le dossier choisi
  const tabs = tabsHtml("documents") + tabToolbarHtml(note, actions);
  const cards = data.documents.map((doc) => cardHtml(doc, data)).join("");
  const empty = data.counts.all
    ? t`<p class="note">Aucun document ne correspond.</p>`
    : t`<p class="note">Pas encore de papier. Glisse des fichiers ici, ou pose-les dans « ${escapeHtml(data.root)}/À classer ».</p>`;
  return `${header}${tabs}<div id="papers-lists-panel"${settingsOpen ? "" : " hidden"}>${paperListsHtml(data)}${paperRulesHtml(data)}${paperMailHtml(data.mail || [], data.tags)}${storageHtml(data)}</div>
    <div class="papers-drop" id="papers-drop">${filtersHtml(data)}
      <div class="papers-grid">${cards || empty}</div>
      <p class="note">${escapeHtml(t`Rangés dans ${data.root} · ${data.counts.all} documents`)}</p></div>`;
}

async function sendFiles(files) {
  const form = new FormData();
  [...files].forEach((file) => form.append("files", file));
  try {
    const result = await api("/api/papers/upload", { method: "POST", body: form });
    if (result.added.length) toast(t`${result.added.length} papier(s) déposé(s) : lecture en cours`);
    result.refused.forEach((reason) => toast(reason, true));
  } catch (error) {
    toast(error.message, true);
  }
  pages.papiers(new URLSearchParams()).catch(showError);
}

/** Glisser des fichiers n'importe où dans la liste. */
function bindDrop() {
  const zone = $("#papers-drop");
  if (!zone) return;
  zone.ondragover = (event) => {
    event.preventDefault();
    zone.classList.add("over");
  };
  zone.ondragleave = () => zone.classList.remove("over");
  zone.ondrop = (event) => {
    event.preventDefault();
    zone.classList.remove("over");
    if (event.dataTransfer.files.length) sendFiles(event.dataTransfer.files);
  };
}

// Aperçu introuvable (pas encore fait, fichier parti) : l'image est retirée plutôt qu'une icône cassée.
// Écouté ici plutôt qu'avec onerror="…", que la politique de sécurité de la page bloque.
document.addEventListener(
  "error",
  (event) => {
    if (event.target.tagName === "IMG" && event.target.hasAttribute("data-drop-if-missing")) event.target.remove();
  },
  true,
);

function bind(data) {
  const refresh = () => pages.papiers(new URLSearchParams()).catch(showError);
  const files = $("#papers-files");
  if (files) files.onchange = (event) => sendFiles(event.target.files);
  const setRoot = (path) =>
    api("/api/papers/root", { method: "PUT", json: { path } }).then(refresh, (error) => toast(error.message, true));
  content.querySelectorAll("[data-root]").forEach((button) => (button.onclick = () => setRoot(button.dataset.root)));
  const choose = $("#choose-root");
  if (choose)
    choose.onclick = async () => {
      const path = await pickFolder({ title: t("Le dossier de tes papiers"), confirmLabel: t("Choisir ce dossier") });
      if (path) setRoot(path);
    };
  const lists = $("#papers-lists");
  if (lists)
    lists.onclick = () => {
      const panel = $("#papers-lists-panel");
      settingsOpen = !settingsOpen;
      if (panel) panel.hidden = !settingsOpen;
      $("#papers-lists").setAttribute("aria-expanded", String(settingsOpen));
    };
  bindPaperLists(data, refresh);
  bindPaperMail(refresh);
  bindPaperRules(refresh);
  bindStorage(refresh);
  bindDrop();
  if ($("#papers-select")) {
    bindViews(data, view, refresh);
    bindSelection(selected, selection, refresh, data);
  }
  const search = $("#papers-search");
  if (!search) return;
  let timer;
  search.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      view.q = search.value;
      refresh();
    }, 300);
  };
  $("#papers-inbox").onclick = () => {
    view.inbox = !view.inbox;
    refresh();
  };
  content.querySelectorAll("[data-filter]").forEach((select) => {
    select.onchange = () => {
      view[select.dataset.filter] = select.value;
      refresh();
    };
  });
}

/** Tant que des documents sont en cours de lecture, la liste se relit toute seule. */
function keepFresh(data) {
  if (!data.documents.some((doc) => doc.status === "pending")) return;
  setTimeout(() => {
    if ($("#papers-page") && !content.contains(document.activeElement))
      pages.papiers(new URLSearchParams()).catch(() => {});
  }, 4000);
}

pages.papiers = async (params) => {
  if (params.get("doc")) return showPaper(params.get("doc"));
  if (params.has("numeriser")) return showScanner();
  if (params.get("signer")) return showSigner(params.get("signer"));
  const expenseTab = { frais: showExpenses, km: showMileage }[params.get("onglet")];
  // sans dossier des papiers, les frais n'ont rien où ranger : on montre le réglage de Documents
  if (expenseTab)
    return expenseTab().catch((error) =>
      error.status === 409 ? pages.papiers(new URLSearchParams()) : Promise.reject(error),
    );
  if (!$("#papers-page")) content.innerHTML = t`<div class="header"><div><h1>Papiers</h1></div></div>${loadingHtml()}`;
  const query = new URLSearchParams(
    Object.entries(view)
      .filter(([, value]) => value)
      .map(([key, value]) => [key, String(value)]),
  );
  const data = await api("/api/papers?" + query);
  const focused = document.activeElement?.id;
  content.innerHTML = pageHtml(data);
  bind(data);
  if (focused === "papers-search") {
    const search = $("#papers-search");
    search.focus();
    search.setSelectionRange(search.value.length, search.value.length);
  }
  keepFresh(data);
};
