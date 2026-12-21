// Écran « À imprimer » (#/imprimer), ouvert depuis Photos : des sélections de photos à faire tirer, sans
// dossier de copies. Les photos restent dans leurs dossiers ; une sélection retient lesquelles et combien de
// tirages (de 1 à 99). Le jour venu, « Copier sur une clé » met la sélection dans son propre dossier de la clé,
// en JPEG, prête pour la borne. Une photo rangée ailleurs est retrouvée ; une photo partie à la corbeille est
// signalée. Données : services/photos_print.py.
//
// Sommaire :
//   partagé : pages.imprimer (écran ; ?liste=<id> : une sélection)
//   interne : thumb, summaryText, listCardHtml, showLists, newSelection, itemHtml, selectionHeaderHtml, showSelection,
//             bindItems, changeCopies, addPhotos, selectionMenu
import { confirmAction, toast } from "../components/dialogs.js";
import { bindMenus, menuHtml } from "../components/card_menu.js";
import { openKeyCopy } from "../components/key_copy.js";
import { pickPhotos } from "../components/photos_print_picker.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";

const thumb = (path) => `/api/photos/thumb?path=${encodeURIComponent(path)}`;

// « 12 photo(s) · 15 tirage(s) », et les introuvables s'il y en a.
function summaryText(entry) {
  const text = t`${entry.count} photo(s) · ${entry.prints} tirage(s)`;
  return entry.missing ? text + " · " + t`${entry.missing} introuvable(s)` : text;
}

function listCardHtml(entry) {
  const cover = entry.cover
    ? `<img loading="lazy" alt="" src="${thumb(entry.cover)}">`
    : `<span class="print-cover-empty" aria-hidden="true">🖼</span>`;
  return `<li><a class="card print-list-card" href="#/imprimer?liste=${encodeURIComponent(entry.id)}">
    <span class="print-cover">${cover}</span>
    <span><strong>${escapeHtml(entry.name)}</strong><span class="note">${escapeHtml(summaryText(entry))}</span></span></a></li>`;
}

async function showLists() {
  const { lists } = await api("/api/photos/print");
  const parent = t`<a hidden data-parent href="#/photos">Photos</a>`;
  const intro = t("Des sélections de photos à faire tirer. Les photos restent dans leurs dossiers : rien n'est copié.");
  if (!lists.length) {
    content.innerHTML =
      parent +
      t`<div class="header"><div><h1>À imprimer</h1><p class="subtitle">${intro}</p></div></div>
      <section class="card pad"><h2>Prépare tes tirages</h2>
        <p class="note">Une sélection par envoi (« Album de mamie », « Cadres du salon »…), le nombre de tirages pour chaque photo, puis une clé USB pour la borne.</p>
        <div class="actions"><button class="btn btn-primary" type="button" id="print-new">Nouvelle sélection</button></div></section>`;
  } else {
    content.innerHTML =
      parent +
      t`<div class="header"><div><h1>À imprimer</h1><p class="subtitle">${intro}</p></div>
        <div class="actions"><button class="btn btn-primary" type="button" id="print-new">Nouvelle sélection</button></div></div>
      <ul class="print-lists">${lists.map(listCardHtml).join("")}</ul>`;
  }
  $("#print-new").onclick = newSelection;
}

async function newSelection() {
  const name = await confirmAction({ title: t("Nouvelle sélection"), field: "", confirmLabel: t("Créer") });
  if (!name) return;
  try {
    const created = await api("/api/photos/print", { method: "POST", json: { name } });
    location.hash = `#/imprimer?liste=${encodeURIComponent(created.id)}`;
  } catch (error) {
    toast(error.message, true);
  }
}

function itemHtml(item) {
  const name = item.path.split("/").pop();
  const folder = item.path.includes("/") ? item.path.replace(/\/[^/]*$/, "").replaceAll("/", " › ") : t("Photos");
  const picture = item.missing
    ? t`<span class="print-missing">Introuvable : partie à la corbeille ?</span>`
    : `<img loading="lazy" alt="" src="${thumb(item.path)}">`;
  return t`<li class="card print-item${item.missing ? " missing" : ""}" data-path="${escapeHtml(item.path)}">
    <span class="print-thumb">${picture}</span>
    <span class="print-name">${escapeHtml(name)}</span><span class="note">${escapeHtml(folder)}</span>
    <span class="print-copies" role="group" aria-label="${escapeHtml(t`Tirages de ${name}`)}">
      <button class="btn btn-small" type="button" data-less aria-label="Un tirage de moins"${item.copies <= 1 ? " disabled" : ""}>−</button>
      <output>${item.copies}</output>
      <button class="btn btn-small" type="button" data-more aria-label="Un tirage de plus"${item.copies >= 99 ? " disabled" : ""}>+</button>
    </span>
    <button class="btn btn-small" type="button" data-remove>Retirer</button></li>`;
}

function selectionHeaderHtml(entry) {
  const menu = menuHtml("print-menu", t("Autres actions"), [
    { action: "rename", text: t("Renommer") },
    { action: "delete", text: t("Supprimer la sélection"), danger: true },
  ]);
  const buttons = entry.items.length
    ? t`<button class="btn" type="button" id="print-key">Copier sur une clé</button><button class="btn btn-primary" type="button" id="print-add">Ajouter des photos</button>`
    : "";
  return t`<a hidden data-parent href="#/imprimer">À imprimer</a>
    <div class="header"><div><h1>${escapeHtml(entry.name)}</h1><p class="subtitle">${escapeHtml(summaryText(entry))}</p></div>
      <div class="actions print-actions">${buttons}${menu}</div></div>`;
}

async function showSelection(id) {
  const entry = await api(`/api/photos/print/${encodeURIComponent(id)}`);
  const body = entry.items.length
    ? `<ul class="print-grid">${entry.items.map(itemHtml).join("")}</ul>`
    : t`<section class="card pad"><h2>Ajoute les photos à faire tirer</h2>
        <p class="note">Parcours tes dossiers et coche les photos. Elles ne bougent pas : la sélection retient seulement lesquelles.</p>
        <div class="actions"><button class="btn btn-primary" type="button" id="print-add">Ajouter des photos</button></div></section>`;
  content.innerHTML = selectionHeaderHtml(entry) + body;
  const reload = () => showSelection(id);
  $("#print-add").onclick = () => addPhotos(entry, reload);
  const key = $("#print-key");
  if (key) key.onclick = () => openKeyCopy([], { id: entry.id, name: entry.name });
  bindMenus(content.querySelector(".print-actions"), (action) => selectionMenu(action, entry, reload));
  bindItems(entry, reload);
}

function bindItems(entry, reload) {
  content.querySelectorAll(".print-item").forEach((card) => {
    const path = card.dataset.path;
    const item = entry.items.find((value) => value.path === path);
    card.querySelector("[data-less]").onclick = () => changeCopies(entry, item, item.copies - 1, reload);
    card.querySelector("[data-more]").onclick = () => changeCopies(entry, item, item.copies + 1, reload);
    card.querySelector("[data-remove]").onclick = async () => {
      try {
        await api(`/api/photos/print/${encodeURIComponent(entry.id)}/photos`, { method: "DELETE", json: { path } });
        reload();
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
}

async function changeCopies(entry, item, copies, reload) {
  try {
    await api(`/api/photos/print/${encodeURIComponent(entry.id)}/photos`, {
      method: "PATCH",
      json: { path: item.path, copies },
    });
    reload();
  } catch (error) {
    toast(error.message, true);
  }
}

async function addPhotos(entry, reload) {
  const paths = await pickPhotos(t`Ajouter à « ${entry.name} »`);
  if (!paths.length) return;
  try {
    const result = await api(`/api/photos/print/${encodeURIComponent(entry.id)}/photos`, {
      method: "POST",
      json: { paths },
    });
    toast(t`${result.added} photo(s) ajoutée(s)`);
    reload();
  } catch (error) {
    toast(error.message, true);
  }
}

async function selectionMenu(action, entry, reload) {
  const url = `/api/photos/print/${encodeURIComponent(entry.id)}`;
  try {
    if (action === "rename") {
      const name = await confirmAction({
        title: t("Renommer la sélection"),
        field: entry.name,
        confirmLabel: t("Renommer"),
      });
      if (!name) return;
      await api(url, { method: "PATCH", json: { name } });
      reload();
    } else if (action === "delete") {
      const ok = await confirmAction({
        title: t`Supprimer « ${entry.name} » ?`,
        text: t("Seule la sélection disparaît : les photos restent dans leurs dossiers."),
        confirmLabel: t("Supprimer"),
        danger: true,
      });
      if (!ok) return;
      await api(url, { method: "DELETE" });
      location.hash = "#/imprimer";
    }
  } catch (error) {
    toast(error.message, true);
  }
}

pages.imprimer = async (params) => {
  content.innerHTML = t`<div class="header"><div><h1>À imprimer</h1></div></div>${loadingHtml(3)}`;
  const id = params?.get("liste");
  if (id) await showSelection(id);
  else await showLists();
};
