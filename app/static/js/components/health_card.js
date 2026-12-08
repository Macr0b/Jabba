// Accueil : la santé du serveur en un coup d'œil (services/server_health.py). Une ligne par sujet — disques,
// sauvegarde, mises à jour, place libre, outils, Nextcloud — verte, orange ou rouge, et un toucher mène à
// la page où agir. Tout va bien : une seule ligne repliée, qu'on ouvre si on veut le détail.
//
// Sommaire :
//   partagé : healthHtml(), loadHealth()
//   interne : DOTS, rowHtml
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const DOTS = { ok: "dot-ok", warn: "dot-warn", bad: "dot-bad", off: "dot-off" };

export function healthHtml() {
  return `<section class="card pad health-card" id="home-health" aria-label="${escapeHtml(t("Santé du serveur"))}" hidden></section>`;
}

const rowHtml = (check) =>
  `<a class="health-row" href="${escapeHtml(check.link)}" data-health="${escapeHtml(check.id)}"><span class="health-dot ${DOTS[check.level] || ""}" aria-hidden="true"></span>
    <span><strong>${escapeHtml(check.label)}</strong> <span class="note">${escapeHtml(check.text)}</span></span></a>`;

export async function loadHealth() {
  const place = $("#home-health");
  if (!place) return;
  const { checks } = await api("/api/health");
  if (!place.isConnected) return;
  const worries = checks.filter((check) => check.level === "warn" || check.level === "bad");
  const summary = worries.length
    ? t`${worries.length} point(s) à regarder`
    : t("Tout va bien : disques, sauvegarde, mises à jour, place, outils");
  place.innerHTML = `<details${worries.length ? " open" : ""}><summary><h2>${escapeHtml(t("Santé du serveur"))}</h2>
      <span class="note">${escapeHtml(summary)}</span></summary>
    <div class="health-rows">${[...worries, ...checks.filter((check) => !worries.includes(check))].map(rowHtml).join("")}</div></details>`;
  place.hidden = false;
  const badge = $("#home-badge"); // le badge du haut dit la même chose que la carte
  if (badge && worries.length) {
    badge.className = `badge ${worries.some((check) => check.level === "bad") ? "p-red" : "p-warn"}`;
    badge.textContent = t("À vérifier");
  }
}
