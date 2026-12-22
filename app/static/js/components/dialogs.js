// Messages en bas de l'écran (toast) et fenêtres de dialogue (confirmer, choisir dans un menu).
//
// Sommaire :
//   partagé : toast, dialogElement, dialogForm, confirmAction, chooseFromMenu
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

// action (facultatif) : {label, run} → un bouton dans le message, par exemple « Annuler ».
export function toast(text, isError = false, action = null) {
  const element = document.createElement("div");
  element.className = "toast" + (isError ? " err" : "") + (action ? " with-action" : "");
  element.setAttribute("role", isError ? "alert" : "status");
  const message = document.createElement("span");
  message.textContent = text;
  element.appendChild(message);
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-action";
    button.textContent = action.label;
    button.onclick = () => {
      element.remove();
      action.run();
    };
    element.appendChild(button);
  }
  $("#toasts").appendChild(element);
  setTimeout(() => element.remove(), isError ? 7000 : action ? 10000 : 3500);
}

export const dialogElement = $("#dialog");
// Échap ferme la fenêtre, même quand un champ de recherche la garde pour lui (fenêtre d'appli sur ordinateur).
dialogElement.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && dialogElement.open) {
    event.preventDefault();
    event.stopPropagation(); // la touche est pour la fenêtre, pas pour l'écran derrière (sélection, menus…)
    dialogElement.close();
  }
});
export const dialogForm = $("#dialog-form");
export function confirmAction({ title, text = "", field = null, confirmLabel = "OK", danger = false }) {
  return new Promise((resolve) => {
    dialogForm.innerHTML = t`<h2>${escapeHtml(title)}</h2>${text ? `<p>${escapeHtml(text)}</p>` : ""}
      ${field !== null ? `<input type="text" name="field" value="${escapeHtml(field)}" aria-label="${escapeHtml(title)}" autocomplete="off" autocapitalize="off">` : ""}
      <div class="actions"><button class="btn" value="no" type="submit">Annuler</button>
      <button class="btn ${danger ? "btn-danger" : "btn-primary"}" value="yes" type="submit">${escapeHtml(confirmLabel)}</button></div>`;
    dialogElement.onclose = () => {
      const ok = dialogElement.returnValue === "yes";
      const value = field !== null ? dialogForm.field.value.trim() : true;
      resolve(ok ? value : null);
    };
    dialogElement.showModal();
    if (field !== null) {
      const item = dialogForm.field;
      item.focus();
      const value = item.value.lastIndexOf(".");
      item.setSelectionRange(0, value > 0 ? value : item.value.length);
    }
  });
}
export function chooseFromMenu(title, choices) {
  return new Promise((resolve) => {
    dialogForm.innerHTML = t`<h2>${escapeHtml(title)}</h2><div class="menu-actions">${choices
      .map(
        (item, index) =>
          `<button class="btn ${item.danger ? "btn-danger" : ""}" value="${index}" type="submit">${escapeHtml(item.text)}</button>`,
      )
      .join("")}</div><div class="actions"><button class="btn" value="" type="submit">Fermer</button></div>`;
    dialogElement.onclose = () =>
      resolve(dialogElement.returnValue === "" ? null : choices[+dialogElement.returnValue]);
    dialogElement.returnValue = "";
    dialogElement.showModal();
  });
}
