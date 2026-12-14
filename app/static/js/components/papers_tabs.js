// Les onglets de Papiers : Documents, Notes de frais, Frais kilométriques. Un onglet de plus : une ligne dans
// TABS et son écran (pages/papers.js lit « ?onglet= »).
//
// Sommaire :
//   partagé : TABS, tabsHtml(active)
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

export const TABS = () => [
  { id: "documents", label: t("Documents"), href: "#/papiers" },
  { id: "frais", label: t("Notes de frais"), href: "#/papiers?onglet=frais" },
  { id: "km", label: t("Frais kilométriques"), href: "#/papiers?onglet=km" },
];

export function tabsHtml(active) {
  return `<nav class="papers-tabs" aria-label="${escapeHtml(t("Onglets de Papiers"))}">${TABS()
    .map(
      (tab) =>
        `<a href="${tab.href}" class="papers-tab${tab.id === active ? " active" : ""}"${tab.id === active ? ' aria-current="page"' : ""}>${escapeHtml(tab.label)}</a>`,
    )
    .join("")}</nav>`;
}
