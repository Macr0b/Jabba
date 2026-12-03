// Fiche d'un article du stock : ses pièces jointes (photos, notices, factures), rangées dans Fichiers.
// Le dossier de l'atelier se choisit une fois ; chaque article y a ensuite le sien, créé tout seul
// (« 000-012 Perceuse sans fil »). Les photos s'affichent en vignettes et s'ouvrent dans la visionneuse.
//
// Sommaire :
//   partagé : attachmentsHtml(item), bindAttachments(item, root, refresh)
//   interne : folderName, listAttachments, ensureFolder
import { toast } from "./dialogs.js";
import { pickFolder } from "./folder_picker.js";
import { uploadFiles } from "./upload_queue.js";
import { entryIcon, kindOf, openViewer } from "./viewer.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

/** Le nom du dossier d'un article : son numéro et son nom, sans caractère interdit. */
const folderName = (item) => `${item.asset} ${item.name}`.replace(/[\\/:*?"<>|]+/g, " ").trim();

export function attachmentsHtml(item) {
  return t`<section class="card pad"><div class="title-with-action"><h2>Photos et documents</h2>
      <span class="actions">${item.folder ? `<a class="btn btn-small" href="#/fichiers?chemin=${encodeURIComponent(item.folder)}">${t("Ouvrir le dossier")}</a>` : ""}
        <label class="btn btn-small">Ajouter<input type="file" id="attach-files" multiple hidden></label></span></div>
      <div id="attachments">${item.folder ? `<p class="note">${t("Chargement…")}</p>` : `<p class="note">${t("Photos, notices, factures : elles se rangent dans tes fichiers, dans un dossier à son nom.")}</p>`}</div>
    </section>`;
}

async function listAttachments(item) {
  const box = $("#attachments");
  if (!item.folder || !box) return;
  try {
    const listing = await api(`/api/files?path=${encodeURIComponent(item.folder)}&visit=0`);
    const files = listing.items.filter((entry) => !entry.folder);
    box.innerHTML = files.length
      ? `<ul class="attachments">${files
          .map(
            (entry, index) =>
              `<li><button class="attachment" type="button" data-open="${index}">${entryIcon(entry)}<span>${escapeHtml(entry.name)}</span></button></li>`,
          )
          .join("")}</ul>`
      : `<p class="note">${t("Le dossier est vide.")}</p>`;
    box.querySelectorAll("[data-open]").forEach((button) => {
      const entry = files[+button.dataset.open];
      button.onclick = () =>
        kindOf(entry.name)
          ? openViewer(files, +button.dataset.open)
          : (location.hash = `#/fichiers?chemin=${encodeURIComponent(item.folder)}`);
    });
  } catch {
    box.innerHTML = `<p class="note">${t("Le dossier n'est plus là : ajoute un fichier pour le recréer.")}</p>`;
  }
}

/** Le dossier de l'article, créé au besoin (le dossier de l'atelier se choisit la première fois). */
async function ensureFolder(item, root) {
  if (item.folder) {
    await api("/api/files/folder", { method: "POST", json: { path: item.folder } }).catch(() => {});
    return item.folder;
  }
  let base = root;
  if (!base) {
    base = await pickFolder({
      title: t("Où ranger les photos et documents de l'atelier ?"),
      confirmLabel: t("Choisir ce dossier"),
    });
    if (!base) return null;
    await api("/api/workshop/stock/attachments-root", { method: "PUT", json: { path: base } });
  }
  const folder = `${base.replace(/\/$/, "")}/${folderName(item)}`;
  await api("/api/files/folder", { method: "POST", json: { path: folder } }).catch(() => {}); // déjà là : très bien
  await api(`/api/workshop/stock/items/${encodeURIComponent(item.id)}`, { method: "PATCH", json: { folder } });
  item.folder = folder;
  return folder;
}

export function bindAttachments(item, root, refresh) {
  listAttachments(item);
  const input = $("#attach-files");
  input.onchange = async () => {
    const files = [...input.files];
    input.value = "";
    if (!files.length) return;
    try {
      const folder = await ensureFolder(item, root);
      if (folder) uploadFiles(folder, files, refresh);
    } catch (error) {
      toast(error.message, true);
    }
  };
}
