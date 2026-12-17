// Écran Journal : ce qui s'est passé sur le serveur.
//
// Sommaire :
//   partagé : activityLine, pages.journal (écran)
//   interne : FAMILIES, WORRY
import { api } from "../core/api.js";
import { content, escapeHtml } from "../core/dom.js";
import { formatWhen } from "../core/format.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";
import { t } from "../core/i18n.js";

// ------------------------------------------------------------ journal
const FAMILIES = {
  tool: t("Outil"),
  admin: t("Admin"),
  disk: t("Disque"),
  power: t("Courant"),
  file: t("Fichier"),
  app: t("Appli"),
  alert: t("Alerte"),
  backups: t("Sauvegardes"),
  cloud: t("Nextcloud"),
  system: t("Système"),
};
// Ce qui inquiète, quelle que soit la famille : en rouge dans le journal.
const WORRY = /refus|raté|échou|échec|bloqu|suppression massive|inconnu|panne|plante/i;
export const activityLine = (
  event,
) => `<div class="event f-${escapeHtml(event.family)}${WORRY.test(event.text) ? " worry" : ""}">
    <span class="family">${FAMILIES[event.family] || t("Système")}</span>
    <span class="event-text">${escapeHtml(event.text)}${event.who ? ` <span class="note">· ${escapeHtml(event.who)}</span>` : ""}</span>
    <span class="note event-when">${formatWhen(new Date(event.t * 1000).toISOString())}</span></div>`;

pages.journal = async (params) => {
  const family = params.get("famille") || "";
  content.innerHTML = t`<div class="header"><div><h1>Journal</h1></div></div>${loadingHtml(5)}`;
  const events = await api("/api/log?n=300" + (family ? "&family=" + encodeURIComponent(family) : ""));
  content.innerHTML = t`
    <div class="header"><div><h1>Journal</h1><p class="subtitle">Ce qui s'est passé sur le serveur</p></div>
      <div class="actions"><a class="btn" href="#/systeme">← Système</a></div></div>
    <div class="filters">${[["", t("Tout")], ...Object.entries(FAMILIES)].map(([key, value]) => `<a class="filter${key === family ? " active" : ""}" href="#/journal${key ? "?famille=" + key : ""}">${value}</a>`).join("")}</div>
    <section class="card pad log">${events.length ? events.map(activityLine).join("") : t('<p class="note">Rien pour l\'instant.</p>')}</section>`;
};
