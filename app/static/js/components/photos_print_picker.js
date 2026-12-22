// « Ajouter des photos » à une sélection à imprimer (pages/photos_print.js) : on parcourt les dossiers de
// Photos, on coche les photos (le choix tient d'un dossier à l'autre), puis « Ajouter ». La liste vient de
// l'index de Photos (services/photos_print.py) : parcourir ne réveille pas le disque, seuls les aperçus le font.
//
// Sommaire :
//   partagé : pickPhotos
//   interne : SHOWN, parentOf, crumbsHtml, photoHtml, pickerHtml, bindPicker
import { dialogElement, dialogForm, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const SHOWN = 300; // photos montrées par dossier (les plus récentes)

const parentOf = (folder) => (folder.includes("/") ? folder.replace(/\/[^/]*$/, "") : "");

function crumbsHtml(folder) {
  const parts = folder ? folder.split("/") : [];
  return t`<p class="chosen-path"><span class="note">Dans :</span> <strong>${escapeHtml([t("Photos"), ...parts].join(" › "))}</strong></p>`;
}

// Une photo à cocher ; déjà tirée, elle le dit (« imprimée le 12/11 ») pour ne pas la refaire sans le savoir.
function photoHtml(path, chosen, printed) {
  const name = path.split("/").pop();
  const day = printed[path] ? new Date(printed[path] * 1000).toLocaleDateString("fr-FR") : "";
  const badge = day ? t`<span class="print-pick-done">imprimée le ${day}</span>` : "";
  return `<label class="print-pick"><input type="checkbox" value="${escapeHtml(path)}"${chosen.has(path) ? " checked" : ""}>
    <img loading="lazy" alt="" src="/api/photos/thumb?path=${encodeURIComponent(path)}">${badge}<span class="print-pick-name">${escapeHtml(name)}</span></label>`;
}

function pickerHtml(title, listing, chosen) {
  const folders = listing.folders
    .map(
      (name) =>
        `<button class="folder-row" type="button" data-go="${escapeHtml(listing.folder ? listing.folder + "/" + name : name)}" role="listitem"><span class="ic-folder" aria-hidden="true"></span>${escapeHtml(name)}<span aria-hidden="true">›</span></button>`,
    )
    .join("");
  const shown = listing.photos.slice(0, SHOWN);
  return t`<h2>${escapeHtml(title)}</h2>${crumbsHtml(listing.folder)}
    <div class="folder-list" role="list">
      ${listing.folder ? t('<button class="folder-row" type="button" data-go=".." role="listitem">↑ Dossier parent</button>') : ""}${folders}
    </div>
    ${shown.length ? `<div class="print-pick-grid">${shown.map((path) => photoHtml(path, chosen, listing.printed || {})).join("")}</div>` : t('<p class="note">Pas de photo directement dans ce dossier.</p>')}
    ${listing.photos.length > SHOWN ? t`<p class="note">Les ${SHOWN} plus récentes sont montrées : range les autres dans des sous-dossiers pour les voir.</p>` : ""}
    <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button>
    <button class="btn btn-primary" value="yes" type="submit" data-pick-add${chosen.size ? "" : " disabled"}>${escapeHtml(t`Ajouter (${chosen.size})`)}</button></div>`;
}

function bindPicker(chosen, go) {
  dialogForm.querySelectorAll("[data-go]").forEach((button) => {
    button.onclick = () => go(button.dataset.go);
  });
  dialogForm.querySelectorAll(".print-pick input").forEach((box) => {
    box.onchange = () => {
      if (box.checked) chosen.add(box.value);
      else chosen.delete(box.value);
      const add = dialogForm.querySelector("[data-pick-add]");
      add.disabled = !chosen.size;
      add.textContent = t`Ajouter (${chosen.size})`;
    };
  });
}

/** Renvoie les photos cochées (chemins dans le dossier Photos), ou [] si on annule. */
export function pickPhotos(title) {
  return new Promise((resolve) => {
    const chosen = new Set();
    let confirmed = false;
    let current = "";
    async function go(folder) {
      current = folder === ".." ? parentOf(current) : folder;
      try {
        const listing = await api("/api/photos/print/browse?folder=" + encodeURIComponent(current));
        dialogForm.innerHTML = pickerHtml(title, listing, chosen);
        bindPicker(chosen, go);
      } catch (error) {
        toast(error.message, true);
      }
    }
    dialogForm.onsubmit = (event) => {
      confirmed = event.submitter?.value === "yes";
    };
    dialogElement.onclose = () => {
      dialogForm.onsubmit = null;
      resolve(confirmed ? [...chosen] : []);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
    go("");
  });
}
