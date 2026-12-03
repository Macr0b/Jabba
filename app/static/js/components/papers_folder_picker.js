// Papiers : « Ranger dans… », le choix d'un dossier des papiers, comme le choix de dossier de l'iPhone et le
// « Déplacer vers » des applis de scanner : les derniers dossiers en premier, l'arbre (Admin › Comptabilité ›
// Énergie…), « Nouveau dossier ici » pour en créer un sur le moment, et « Rangement automatique » pour
// laisser faire le modèle. Serveur : services/papers_folders.py.
//
// Sommaire :
//   partagé : pickPaperFolder({ title, current }) → le dossier choisi ("" : automatique), ou null (annulé)
//   interne : rowHtml, pickerHtml
import { dialogElement, dialogForm, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function rowHtml(path, selected) {
  const depth = path.split("/").length - 1;
  const name = path.split("/").pop();
  return `<button class="folder-row${path === selected ? " chosen" : ""}" type="button" data-folder="${escapeHtml(path)}" role="listitem" style="padding-left:${12 + depth * 18}px" aria-pressed="${path === selected}"><span class="ic-folder" aria-hidden="true"></span>${escapeHtml(name)}</button>`;
}

function pickerHtml(title, data, selected) {
  const recent = data.recent.length
    ? `<div class="stock-chips">${data.recent
        .map(
          (path) =>
            `<button class="stock-chip" type="button" data-folder="${escapeHtml(path)}">${escapeHtml(path.replaceAll("/", " › "))}</button>`,
        )
        .join("")}</div>`
    : "";
  const where = selected ? selected.replaceAll("/", " › ") : t("Rangement automatique (le modèle)");
  return t`<h2>${escapeHtml(title)}</h2>${recent}
    <p class="chosen-path"><span class="note">Choisi :</span> <strong>${escapeHtml(where)}</strong></p>
    <div class="folder-list" role="list">
      <button class="folder-row${selected ? "" : " chosen"}" type="button" data-folder="" role="listitem">Rangement automatique (le modèle)</button>
      ${data.folders.map((path) => rowHtml(path, selected)).join("")}
    </div>
    <div class="inline-form"><input id="new-paper-folder" maxlength="80" placeholder="Nouveau dossier ${selected ? "dans " + escapeHtml(selected.split("/").pop()) : "ici"}" aria-label="Nom du nouveau dossier">
      <button class="btn" type="button" id="create-paper-folder">Créer</button></div>
    <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button>
      <button class="btn btn-primary" value="yes" type="submit">Ranger ici</button></div>`;
}

export function pickPaperFolder({ title = t("Ranger dans…"), current = "" } = {}) {
  return new Promise((resolve) => {
    let selected = current || "";
    let data = { folders: [], recent: [] };
    let answer = null;

    const render = () => {
      dialogForm.innerHTML = pickerHtml(title, data, selected);
      dialogForm.querySelectorAll("[data-folder]").forEach((button) => {
        button.onclick = () => {
          selected = button.dataset.folder;
          render();
        };
      });
      const input = dialogForm.querySelector("#new-paper-folder");
      const create = async () => {
        if (!input.value.trim()) return input.focus();
        try {
          const made = await api("/api/papers/folders", {
            method: "POST",
            json: { parent: selected, name: input.value },
          });
          data = await api("/api/papers/folders");
          selected = made.folder;
          render();
        } catch (error) {
          toast(error.message, true);
        }
      };
      dialogForm.querySelector("#create-paper-folder").onclick = create;
      input.onkeydown = (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          create();
        }
      };
    };

    dialogForm.onsubmit = (event) => {
      if (event.submitter && event.submitter.value === "yes") answer = selected;
    };
    dialogElement.onclose = () => {
      dialogForm.onsubmit = null;
      resolve(answer);
    };
    dialogElement.returnValue = "";
    dialogForm.innerHTML = t`<h2>${escapeHtml(title)}</h2><p class="note">Chargement des dossiers…</p>`;
    dialogElement.showModal();
    api("/api/papers/folders").then(
      (tree) => {
        data = tree;
        render();
      },
      (error) => {
        toast(error.message, true);
        dialogElement.close("no");
      },
    );
  });
}
