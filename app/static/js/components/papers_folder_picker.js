// Papiers : « Ranger dans… », le choix d'un dossier des papiers, comme le choix de dossier d'un téléphone et le
// « Déplacer vers » des applis de scanner : les derniers dossiers en premier, l'arbre (Admin › Comptabilité ›
// Énergie…), « Nouveau dossier ici » pour en créer un sur le moment, et « Rangement automatique » pour
// laisser faire le modèle. Serveur : services/papers_folders.py.
//
// Sommaire :
//   partagé : pickPaperFolder({ title, current }) → le dossier choisi ("" : automatique), ou null (annulé)
//   interne : children, rowHtml, pickerHtml
import { dialogElement, dialogForm, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const children = (folders, parent) =>
  folders.filter(
    (path) => path.startsWith(parent ? parent + "/" : "") && !path.slice(parent ? parent.length + 1 : 0).includes("/"),
  );

function rowHtml(path) {
  const name = path.split("/").pop();
  return `<button class="folder-row" type="button" data-open="${escapeHtml(path)}" role="listitem"><span class="ic-folder" aria-hidden="true"></span><span class="folder-name">${escapeHtml(name)}</span><span aria-hidden="true">›</span></button>`;
}

/** Comme le choix de dossier d'un téléphone : on entre dans les dossiers (›), on remonte par le chemin,
 * « Nouveau dossier » se crée dans celui où l'on est, « Ranger ici » range dans celui où l'on est. */
function pickerHtml(title, data, current, auto, creating) {
  const recent = data.recent.length
    ? `<div class="stock-chips">${data.recent
        .map(
          (path) =>
            `<button class="stock-chip" type="button" data-open="${escapeHtml(path)}">${escapeHtml(path.replaceAll("/", " › "))}</button>`,
        )
        .join("")}</div>`
    : "";
  const parts = current ? current.split("/") : [];
  const crumbs = [`<button class="link" type="button" data-open="">${t("Papiers")}</button>`]
    .concat(
      parts.map(
        (part, i) =>
          `<button class="link" type="button" data-open="${escapeHtml(parts.slice(0, i + 1).join("/"))}">${escapeHtml(part)}</button>`,
      ),
    )
    .join(" › ");
  const inside = children(data.folders, current);
  return t`<h2>${escapeHtml(title)}</h2>
    <button class="stock-chip" type="button" id="paper-auto" aria-pressed="${auto}">Rangement automatique (le modèle)</button>
    ${recent}
    <p class="chosen-path"><span class="note">Dans :</span> ${crumbs}</p>
    <div class="folder-list" role="list">
      ${current ? `<button class="folder-row" type="button" data-open="${escapeHtml(parts.slice(0, -1).join("/"))}" role="listitem">${t("‹ Dossier parent")}</button>` : ""}
      ${inside.map(rowHtml).join("")}
      ${inside.length ? "" : `<p class="note">${t("Aucun sous-dossier.")}</p>`}
    </div>
    ${creating ? `<div class="inline-form"><input id="new-paper-folder" maxlength="80" placeholder="${escapeHtml(t("Nom du nouveau dossier"))}" aria-label="${escapeHtml(t("Nom du nouveau dossier"))}"><button class="btn btn-primary" type="button" id="create-paper-folder">${t("Créer")}</button></div>` : `<button class="btn" type="button" id="new-folder">${t("＋ Nouveau dossier ici")}</button>`}
    <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button>
      <button class="btn btn-primary" value="yes" type="submit"${auto || current ? "" : " disabled"}>${auto ? t("Ranger automatiquement") : current ? t`Ranger dans ${escapeHtml(parts[parts.length - 1])}` : t("Entre dans un dossier")}</button></div>`;
}

export function pickPaperFolder({ title = t("Ranger dans…"), current = "" } = {}) {
  return new Promise((resolve) => {
    let selected = current || "";
    let data = { folders: [], recent: [] };
    let answer = null;

    let auto = !selected;
    let creating = false;
    const render = () => {
      dialogForm.innerHTML = pickerHtml(title, data, selected, auto, creating);
      dialogForm.querySelectorAll("[data-open]").forEach((button) => {
        button.onclick = () => {
          selected = button.dataset.open;
          auto = false;
          creating = false;
          render();
        };
      });
      dialogForm.querySelector("#paper-auto").onclick = () => {
        auto = !auto;
        render();
      };
      const open = dialogForm.querySelector("#new-folder");
      if (open)
        open.onclick = () => {
          creating = true;
          render();
          dialogForm.querySelector("#new-paper-folder").focus();
        };
      const input = dialogForm.querySelector("#new-paper-folder");
      if (!input) return;
      const create = async () => {
        if (!input.value.trim()) return input.focus();
        try {
          const made = await api("/api/papers/folders", {
            method: "POST",
            json: { parent: selected, name: input.value },
          });
          data = await api("/api/papers/folders");
          selected = made.folder; // on entre dans le dossier créé : « Ranger ici » y range
          auto = false;
          creating = false;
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
      if (event.submitter && event.submitter.value === "yes") answer = auto ? "" : selected;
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
