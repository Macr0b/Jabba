// Accueil : la santé du serveur en un coup d'œil (services/server_health.py). Une ligne par sujet — disques,
// sauvegarde, mises à jour, place libre, outils, Nextcloud — verte, orange ou rouge, et un toucher mène à
// la page où agir. Au-dessus, « Aujourd'hui » : ce qui t'attend (tâches, prêts, entretiens), seulement s'il y a
// quelque chose. Tout va bien : une seule ligne repliée, qu'on ouvre si on veut le détail.
//
// Sommaire :
//   partagé : healthHtml(), loadHealth(), todayHtml(), loadToday()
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
  const others = checks.filter((check) => !worries.includes(check));
  // Un point à regarder : lui seul en clair, le reste replié (« 5 autres points en ordre »).
  // Tout va bien : une seule ligne, qu'on ouvre si on veut le détail.
  place.innerHTML = worries.length
    ? `<h2>${escapeHtml(t("Santé du serveur"))} <span class="note">${escapeHtml(summary)}</span></h2>
      <div class="health-rows">${worries.map(rowHtml).join("")}</div>
      <details class="health-more"><summary>${escapeHtml(t`${others.length} autres points en ordre`)}</summary>
        <div class="health-rows">${others.map(rowHtml).join("")}</div></details>`
    : `<details><summary><h2>${escapeHtml(t("Santé du serveur"))}</h2><span class="note">${escapeHtml(summary)}</span></summary>
      <div class="health-rows">${others.map(rowHtml).join("")}</div></details>`;
  place.hidden = false;
}

export function todayHtml() {
  return `<section class="card pad health-card" id="home-today" aria-label="${escapeHtml(t("Aujourd'hui"))}" hidden></section>`;
}

export async function loadToday() {
  const place = $("#home-today");
  if (!place) return;
  const { lines } = await api("/api/today");
  if (!place.isConnected || !lines.length) return;
  place.innerHTML = `<h2>${escapeHtml(t("Aujourd'hui"))}</h2><div class="health-rows">${lines
    .map(
      (line) =>
        `<a class="health-row" href="${escapeHtml(line.url)}"><span class="health-dot dot-warn" aria-hidden="true"></span><span>${escapeHtml(line.text)}</span></a>`,
    )
    .join("")}</div>`;
  place.hidden = false;
}
