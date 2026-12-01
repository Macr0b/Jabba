// Mémoire d'atelier : les onglets (Machines, Stock, Prêts) et l'étiquette à QR code à imprimer.
//
// Sommaire :
//   partagé : workshopTabsHtml(active), printLabel(kind, id, title, subtitle)
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { toast } from "./dialogs.js";

const TABS = [
  ["machines", "#/atelier", t("Machines")],
  ["stock", "#/atelier?vue=stock", t("Stock")],
  ["loans", "#/atelier?vue=prets", t("Prêts")],
];

/** L'en-tête commun : titre et onglets ; `active` : machines, stock ou loans. `badge` : à racheter. */
export function workshopTabsHtml(active, badge = 0) {
  const links = TABS.map(
    ([key, href, label]) =>
      `<a href="${href}"${key === active ? ' aria-current="page"' : ""}>${escapeHtml(label)}${
        key === "stock" && badge ? ` <span class="counter">${badge}</span>` : ""
      }</a>`,
  ).join("");
  return `<nav class="subtabs workshop-tabs" aria-label="${escapeHtml(t("Mémoire d'atelier"))}">${links}</nav>`;
}

/** Ouvre une étiquette à imprimer : le QR code mène à la fiche (machine ou article) dans Jabba. */
export function printLabel(kind, id, title, subtitle = "") {
  const printWindow = window.open("", "_blank");
  if (!printWindow) return toast(t("Autorise les fenêtres pour imprimer."), true);
  const source = `${location.origin}/api/workshop/qr.svg?${kind}=${encodeURIComponent(id)}`;
  printWindow.document.write(
    `<title>${escapeHtml(title)}</title><body style="font-family:-apple-system,sans-serif;text-align:center;padding:24px"><div style="display:inline-block;border:1px dashed #999;padding:16px 20px"><img src="${source}" width="180" height="180"><p style="font-size:20px;margin:8px 0 0"><b>${escapeHtml(title)}</b></p>${subtitle ? `<p style="margin:4px 0 0">${escapeHtml(subtitle)}</p>` : ""}</div></body>`,
  );
  printWindow.document.close();
  // Impression dès que le QR code est affiché (lancée d'ici : aucun script dans la page imprimée).
  const qrImage = printWindow.document.querySelector("img");
  if (qrImage.complete) printWindow.print();
  else qrImage.onload = () => printWindow.print();
}
