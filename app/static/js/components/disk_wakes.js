// Disques : l'état d'un disque USB en direct (en veille depuis…, tourne…) et « Qui réveille ce disque ? » :
// les derniers réveils, avec l'heure et les outils qui s'en servaient à cet instant (services/disk_sleep.py).
//
// Sommaire :
//   partagé : sleepStateHtml(sleep)
//   interne : since, wakeHtml
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function since(timestamp) {
  const minutes = Math.max(0, Math.round((Date.now() / 1000 - timestamp) / 60));
  if (minutes < 60) return t`${minutes} min`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? t`${hours} h` : t`${Math.round(hours / 24)} jours`;
}

const wakeHtml = (wake) => {
  const when = new Date(wake.t * 1000).toLocaleString("fr-FR", {
    weekday: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
  const who = wake.by.length ? wake.by.join(", ") : t("inconnu (une lecture courte, déjà finie)");
  return `<li><strong>${escapeHtml(when)}</strong> · ${escapeHtml(who)}${wake.slept ? "" : ` <span class="note">${escapeHtml(t("(il était au repos, pas arrêté)"))}</span>`}</li>`;
};

export function sleepStateHtml(sleep) {
  if (!sleep) return "";
  const state = sleep.refused
    ? `⚠️ ${escapeHtml(sleep.refused)}`
    : sleep.asleep
      ? `🌙 ${escapeHtml(t`En veille depuis ${since(sleep.idle_since)}`)}`
      : sleep.idle_since
        ? `💿 ${escapeHtml(t`Tourne · dernier accès il y a ${since(sleep.idle_since)}`)}`
        : "";
  const wakes = sleep.wakes || [];
  const list = wakes.length
    ? `<details class="disk-wakes"><summary>${escapeHtml(t`Qui réveille ce disque ? (${wakes.length} derniers réveils)`)}</summary><ul>${wakes.map(wakeHtml).join("")}</ul></details>`
    : `<p class="note">${escapeHtml(t("Qui réveille ce disque ? Rien de noté pour l'instant : chaque réveil s'affichera ici, avec l'outil qui l'a lu."))}</p>`;
  return `${state ? `<p class="disk-sleep-state">${state}</p>` : ""}${list}`;
}
