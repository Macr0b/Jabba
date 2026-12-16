// Disques : le bilan d'un disque USB sur 30 jours (services/disk_report.py), replié sous « Qui réveille ce
// disque ? ». Une barre par jour (les heures de veille, sur 24), qui réveille le plus, et les habitudes repérées
// avec ce qu'on peut y faire.
//
// Sommaire :
//   partagé : diskReportHtml(report)
//   interne : dayLabel, barsHtml, topHtml, habitsHtml
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const dayLabel = (day) => new Date(day + "T12:00:00").toLocaleDateString("fr-FR", { weekday: "short", day: "numeric" });

function barsHtml(days) {
  const bars = days
    .map((entry) => {
      const label = t`${dayLabel(entry.day)} : ${entry.hours} h de veille, ${entry.wakes} réveil(s)`;
      const height = Math.max(2, Math.round((Math.min(entry.hours, 24) / 24) * 100));
      return `<span class="report-bar" style="height:${height}%" title="${escapeHtml(label)}"></span>`;
    })
    .join("");
  return `<div class="report-bars" role="img" aria-label="${escapeHtml(t("Heures de veille par jour, sur 30 jours"))}">${bars}</div>
    <div class="report-axis note"><span>${escapeHtml(dayLabel(days[0].day))}</span><span>${escapeHtml(t("aujourd'hui"))}</span></div>`;
}

function topHtml(top) {
  if (!top.length) return "";
  const list = top.map((item) => `${escapeHtml(item.who)} (${item.count})`).join(", ");
  return `<p>${escapeHtml(t("Qui le réveille le plus :"))} ${list}</p>`;
}

function habitsHtml(habits) {
  return habits
    .map(
      (habit) =>
        `<p class="report-habit"><strong>${escapeHtml(t`${habit.who} le réveille vers ${habit.time}`)}</strong> <span class="note">${escapeHtml(t`(${habit.days} jours)`)}</span>${habit.advice ? `<br><span class="note">${escapeHtml(habit.advice)}</span>` : ""}</p>`,
    )
    .join("");
}

/** Le bilan replié ; son titre résume déjà l'essentiel (heures de veille et réveils par jour). */
export function diskReportHtml(report) {
  if (!report) return "";
  const asleep =
    report.hours_per_day === null ? "" : t` · en veille ${String(report.hours_per_day).replace(".", ",")} h par jour`;
  const perDay = report.wakes_per_day;
  const wakes =
    perDay >= 2
      ? t` · ${String(perDay).replace(".", ",")} réveils par jour`
      : t` · ${String(perDay).replace(".", ",")} réveil par jour`;
  const young =
    report.measured_days < 7
      ? `<p class="note">${escapeHtml(t("Le bilan se remplit : les heures de veille sont notées depuis la version 0.24.3."))}</p>`
      : "";
  return `<details class="disk-wakes disk-report"><summary>${escapeHtml(t("Bilan sur 30 jours") + asleep + wakes)}</summary>
    ${barsHtml(report.days)}${young}${topHtml(report.top)}${habitsHtml(report.habits)}</details>`;
}
