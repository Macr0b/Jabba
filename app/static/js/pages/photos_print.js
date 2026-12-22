// Écran « À imprimer » (#/imprimer), ouvert depuis Photos : des sélections de photos à faire tirer, sans
// dossier de copies. Les photos restent dans leurs dossiers ; une sélection retient lesquelles et combien de
// tirages (de 1 à 99), et au choix un format (10 × 15…) avec son cadrage, sans toucher à l'original. Le jour venu, « Copier sur une clé » met la sélection dans son propre dossier de la clé,
// en JPEG, prête pour la borne. Une photo rangée ailleurs est retrouvée ; une photo partie à la corbeille est
// signalée. Chaque sélection dit où elle en est (en préparation, sur la clé le …, imprimée le …) ; les
// imprimées restent en bas, pour réimprimer. Données : services/photos_print.py.
//
// Sommaire :
//   partagé : pages.imprimer (écran ; ?liste=<id> : une sélection)
//   interne : thumb, statusText, summaryText, listCardHtml, showLists, newSelection, formatHtml, itemHtml,
//             selectionHeaderHtml, showSelection, bindItems, changeItem, addPhotos, selectionMenu, formatAll
import { chooseFromMenu, confirmAction, toast } from "../components/dialogs.js";
import { chooseFrame } from "../components/photos_print_frame.js";
import { bindMenus, menuHtml } from "../components/card_menu.js";
import { openKeyCopy } from "../components/key_copy.js";
import { pickPhotos } from "../components/photos_print_picker.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";

const thumb = (path) => `/api/photos/thumb?path=${encodeURIComponent(path)}`;

// Où en est la sélection : en préparation, sur la clé le …, imprimée le …
function statusText(entry) {
  const day = entry.status_at ? new Date(entry.status_at * 1000).toLocaleDateString("fr-FR") : "";
  if (entry.status === "printed") return t`Imprimée le ${day}`;
  if (entry.status === "copied") return t`Sur la clé le ${day}`;
  return t("En préparation");
}

// « 12 photo(s) · 15 tirage(s) · En préparation », et les introuvables s'il y en a.
function summaryText(entry) {
  const text = t`${entry.count} photo(s) · ${entry.prints} tirage(s)` + " · " + statusText(entry);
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
  const current = lists.filter((entry) => entry.status !== "printed");
  const printed = lists.filter((entry) => entry.status === "printed"); // l'historique, pour réimprimer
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
      <ul class="print-lists">${current.map(listCardHtml).join("")}</ul>
      ${printed.length ? t`<h2 class="section-title">Déjà imprimées</h2><ul class="print-lists">${printed.map(listCardHtml).join("")}</ul>` : ""}`;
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

// Le format du tirage (ou « tel quel »), et « Cadrer » quand un format est choisi.
function formatHtml(item, formats, name) {
  const options = Object.entries(formats)
    .map(
      ([key, format]) =>
        `<option value="${key}"${item.format === key ? " selected" : ""}>${escapeHtml(format.label)}</option>`,
    )
    .join("");
  return t`<span class="print-format"><select data-format aria-label="${escapeHtml(t`Format de ${name}`)}"><option value="">Tel quel</option>${options}</select>
    ${item.format && !item.missing ? t`<button class="btn btn-small" type="button" data-frame>Cadrer</button>` : ""}</span>`;
}

function itemHtml(item, formats) {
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
    ${formatHtml(item, formats, name)}
    <button class="btn btn-small" type="button" data-remove>Retirer</button></li>`;
}

function selectionHeaderHtml(entry) {
  const status =
    entry.status === "printed"
      ? { action: "again", text: t("Réimprimer (remettre en préparation)") }
      : { action: "printed", text: t("Marquer comme imprimée") };
  const menu = menuHtml("print-menu", t("Autres actions"), [
    ...(entry.items.length ? [{ action: "format-all", text: t("Même format pour toutes…") }, status] : []),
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
    ? `<ul class="print-grid">${entry.items.map((item) => itemHtml(item, entry.formats)).join("")}</ul>`
    : t`<section class="card pad"><h2>Ajoute les photos à faire tirer</h2>
        <p class="note">Parcours tes dossiers et coche les photos. Elles ne bougent pas : la sélection retient seulement lesquelles.</p>
        <div class="actions"><button class="btn btn-primary" type="button" id="print-add">Ajouter des photos</button></div></section>`;
  content.innerHTML = selectionHeaderHtml(entry) + body;
  const reload = () => showSelection(id);
  $("#print-add").onclick = () => addPhotos(entry, reload);
  const key = $("#print-key");
  if (key) key.onclick = () => openKeyCopy([], { id: entry.id, name: entry.name }, reload);
  bindMenus(content.querySelector(".print-actions"), (action) => selectionMenu(action, entry, reload));
  bindItems(entry, reload);
}

function bindItems(entry, reload) {
  content.querySelectorAll(".print-item").forEach((card) => {
    const path = card.dataset.path;
    const item = entry.items.find((value) => value.path === path);
    card.querySelector("[data-less]").onclick = () => changeItem(entry, item, { copies: item.copies - 1 }, reload);
    card.querySelector("[data-more]").onclick = () => changeItem(entry, item, { copies: item.copies + 1 }, reload);
    card.querySelector("[data-format]").onchange = (event) =>
      changeItem(entry, item, { format: event.target.value || null, focus: [0.5, 0.5] }, reload);
    const frame = card.querySelector("[data-frame]");
    if (frame)
      frame.onclick = async () => {
        const focus = await chooseFrame(item, entry.formats[item.format]);
        if (focus) changeItem(entry, item, { focus }, reload);
      };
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

async function changeItem(entry, item, fields, reload) {
  try {
    await api(`/api/photos/print/${encodeURIComponent(entry.id)}/photos`, {
      method: "PATCH",
      json: { path: item.path, ...fields },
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
    if (action === "format-all") return await formatAll(entry, reload);
    if (action === "printed" || action === "again") {
      await api(url + "/status", { method: "POST", json: { status: action === "printed" ? "printed" : "preparing" } });
      return reload();
    }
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

// « Même format pour toutes » : un format (ou tel quel) pour toute la sélection ; les cadrages repartent du centre.
async function formatAll(entry, reload) {
  const choices = [{ text: t("Tel quel (pas de recadrage)"), key: null }].concat(
    Object.entries(entry.formats).map(([key, format]) => ({ text: format.label, key })),
  );
  const choice = await chooseFromMenu(t("Format pour toutes les photos"), choices);
  if (!choice) return;
  await api(`/api/photos/print/${encodeURIComponent(entry.id)}/format`, {
    method: "POST",
    json: { format: choice.key },
  });
  reload();
}

pages.imprimer = async (params) => {
  content.innerHTML = t`<div class="header"><div><h1>À imprimer</h1></div></div>${loadingHtml(3)}`;
  const id = params?.get("liste");
  if (id) await showSelection(id);
  else await showLists();
};
