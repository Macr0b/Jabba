// Sous les onglets d'un écran : ce que fait l'onglet (une ligne) et ses boutons. Les actions d'un onglet
// vivent avec lui, sous les onglets, et pas dans l'en-tête de l'écran (qui reste le même d'un onglet à l'autre).
//
// Sommaire :
//   partagé : tabToolbarHtml(note, actions)

/** `note` : texte déjà échappé (ou vide) ; `actions` : le HTML des boutons (ou vide). */
export function tabToolbarHtml(note, actions = "") {
  if (!note && !actions) return "";
  return `<div class="tab-toolbar">${note ? `<p class="note">${note}</p>` : "<span></span>"}${
    actions ? `<div class="actions">${actions}</div>` : ""
  }</div>`;
}
