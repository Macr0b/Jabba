// Mémoire d'atelier : les onglets (Mes outils, Machines, Stock, Prêts, Inventaire) et les étiquettes à QR code à imprimer.
//
// Sommaire :
//   partagé : workshopTabsHtml(active), workshopTopHtml(active, badge, note, actions), printLabel(kind, id, title,
//             subtitle), printLabels(labels)
import { escapeHtml } from "../core/dom.js";
import { tabToolbarHtml } from "./tab_toolbar.js";
import { t } from "../core/i18n.js";
import { toast } from "./dialogs.js";

const TABS = [
  ["tools", "#/atelier", t("Mes outils")],
  ["machines", "#/atelier?vue=machines", t("Machines")],
  ["stock", "#/atelier?vue=stock", t("Stock")],
  ["loans", "#/atelier?vue=prets", t("Prêts")],
  ["inventory", "#/atelier?vue=inventaire", t("Inventaire")],
];

/** L'en-tête commun : titre et onglets ; `active` : tools, machines, stock, loans ou inventory. `badge` : à racheter. */
export function workshopTabsHtml(active, badge = 0) {
  const links = TABS.map(
    ([key, href, label]) =>
      `<a href="${href}"${key === active ? ' aria-current="page"' : ""}>${escapeHtml(label)}${
        key === "stock" && badge ? ` <span class="counter">${badge}</span>` : ""
      }</a>`,
  ).join("");
  return `<nav class="subtabs workshop-tabs" aria-label="${escapeHtml(t("Mémoire d'atelier"))}">${links}</nav>`;
}

/**
 * Le haut d'un onglet de l'atelier : le même en-tête partout, les onglets, puis ce que fait l'onglet et ses
 * boutons (`note` déjà traduite, échappée ici ; `actions` : HTML).
 */
export function workshopTopHtml(active, badge, note, actions = "") {
  return `<div class="header"><div><h1>${escapeHtml(t("Mémoire d'atelier"))}</h1><p class="subtitle">${escapeHtml(
    t("Les outils, les machines, le stock et les prêts de l'atelier."),
  )}</p></div></div>
    ${workshopTabsHtml(active, badge)}${tabToolbarHtml(escapeHtml(note), actions)}`;
}

/** Une étiquette à imprimer : le QR code mène à la fiche (machine, article ou emplacement) dans Jabba. */
export function printLabel(kind, id, title, subtitle = "") {
  printLabels([{ kind, id, title, subtitle }]);
}

/** Une planche d'étiquettes (toutes celles d'un bac, ou les articles affichés), imprimée d'un coup. */
export function printLabels(labels) {
  if (!labels.length) return toast(t("Aucune étiquette à imprimer."), true);
  const printWindow = window.open("", "_blank");
  if (!printWindow) return toast(t("Autorise les fenêtres pour imprimer."), true);
  const cards = labels
    .map(
      (label) =>
        `<div style="display:inline-block;vertical-align:top;width:200px;margin:6px;border:1px dashed #999;padding:12px;break-inside:avoid"><img src="${location.origin}/api/workshop/qr.svg?${label.kind}=${encodeURIComponent(label.id)}" width="150" height="150"><p style="font-size:16px;margin:6px 0 0"><b>${escapeHtml(label.title)}</b></p>${label.subtitle ? `<p style="font-size:12px;margin:2px 0 0">${escapeHtml(label.subtitle)}</p>` : ""}</div>`,
    )
    .join("");
  printWindow.document.write(
    `<title>${escapeHtml(labels.length === 1 ? labels[0].title : t("Étiquettes"))}</title><body style="font-family:-apple-system,sans-serif;text-align:center;padding:12px">${cards}</body>`,
  );
  printWindow.document.close();
  // Impression quand tous les QR codes sont affichés (lancée d'ici : aucun script dans la page imprimée).
  const images = [...printWindow.document.querySelectorAll("img")];
  Promise.all(
    images.map((image) => (image.complete ? null : new Promise((done) => (image.onload = image.onerror = done)))),
  ).then(() => printWindow.print());
}
