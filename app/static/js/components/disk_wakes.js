// Disques : l'état d'un disque USB en direct (en veille depuis…, tourne…) et « Qui réveille ce disque ? » :
// les derniers réveils, avec l'heure et les outils qui s'en servaient à cet instant (services/disk_sleep.py) ;
// puis « Qui s'en sert vraiment ? » : les écoutes de 60 s après un réveil, ou quand il reste allumé alors qu'il
// devrait dormir, avec par outil le nombre d'accès et les dossiers lus (services/disk_trace.py).
// Un réveil attrapé par l'écoute de la veille (services/disk_wake_watch.py) dit qui est arrivé le premier,
// à la seconde près.
//
// Sommaire :
//   partagé : sleepStateHtml(sleep)
//   interne : since, when, firstHtml, wakeHtml, listenHtml, listensHtml
import { diskReportHtml } from "./disk_report.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function since(timestamp) {
  const minutes = Math.max(0, Math.round((Date.now() / 1000 - timestamp) / 60));
  if (minutes < 60) return t`${minutes} min`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? t`${hours} h` : t`${Math.round(hours / 24)} jours`;
}

const when = (timestamp) =>
  new Date(timestamp * 1000).toLocaleString("fr-FR", {
    weekday: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

// « Jellyfin à 03:12:44 », puis les suivants (at : secondes epoch, notées par le noyau au moment de la demande).
function firstHtml(first) {
  const [opener, ...others] = first;
  const at = opener.at ? escapeHtml(t`à ${new Date(opener.at * 1000).toLocaleTimeString("fr-FR")}`) : "";
  const then = others.length
    ? ` <span class="note">${escapeHtml(t`puis ${others.map((item) => item.who).join(", ")}`)}</span>`
    : "";
  return `<strong>${escapeHtml(opener.who)}</strong> ${at}${then}`;
}

const wakeHtml = (wake) => {
  if (wake.first?.length) return `<li><strong>${escapeHtml(when(wake.t))}</strong> · ${firstHtml(wake.first)}</li>`;
  const who = wake.itself
    ? t("relancé tout seul par son boîtier (rien ne l'a lu)")
    : wake.by.length
      ? wake.by.join(", ")
      : t("inconnu (une lecture courte, déjà finie)");
  return `<li><strong>${escapeHtml(when(wake.t))}</strong> · ${escapeHtml(who)}${wake.slept ? "" : ` <span class="note">${escapeHtml(t("(il était au repos, pas arrêté)"))}</span>`}</li>`;
};

function listenHtml(listen) {
  const kind = listen.kind === "wake" ? t("juste après un réveil") : t("resté allumé au lieu de dormir");
  let found;
  if (listen.error) found = `<span class="note">${escapeHtml(listen.error)}</span>`;
  else if (!listen.by.length) found = escapeHtml(t`rien lu pendant ${listen.seconds} s`);
  else
    found = listen.by
      .map(
        (item) =>
          `<strong>${escapeHtml(item.who)}</strong> : ${escapeHtml(t`${item.count} accès`)}${item.folders.length ? ` <span class="note">(${escapeHtml(item.folders.join(", "))})</span>` : ""}`,
      )
      .join(" · ");
  return `<li><strong>${escapeHtml(when(listen.t))}</strong> · <span class="note">${escapeHtml(kind)}</span><br>${found}</li>`;
}

function listensHtml(listens) {
  if (!listens?.length) return "";
  return `<details class="disk-wakes"><summary>${escapeHtml(t`Qui s'en sert vraiment ? (${listens.length} écoutes de 60 s)`)}</summary><ul>${listens.map(listenHtml).join("")}</ul></details>`;
}

export function sleepStateHtml(sleep) {
  if (!sleep) return "";
  const state = sleep.refused
    ? `⚠️ ${escapeHtml(sleep.refused)}`
    : sleep.asleep && sleep.unverified
      ? `🌗 ${escapeHtml(t`Ordre d'arrêt envoyé il y a ${since(sleep.idle_since)} : son boîtier ne dit pas s'il s'est vraiment arrêté. S'il tourne encore, coupe « S'arrêter quand il ne sert pas ».`)}`
      : sleep.asleep
        ? `🌙 ${escapeHtml(t`En veille depuis ${since(sleep.idle_since)} (vérifié)`)}`
        : sleep.idle_since
          ? `💿 ${escapeHtml(t`Tourne · dernier accès il y a ${since(sleep.idle_since)}`)}`
          : "";
  const wakes = sleep.wakes || [];
  const list = wakes.length
    ? `<details class="disk-wakes"><summary>${escapeHtml(t`Qui réveille ce disque ? (${wakes.length} derniers réveils)`)}</summary><ul>${wakes.map(wakeHtml).join("")}</ul></details>`
    : `<p class="note">${escapeHtml(t("Qui réveille ce disque ? Rien de noté pour l'instant : chaque réveil s'affichera ici, avec l'outil qui l'a lu."))}</p>`;
  // un bloc à lui, sur toute la largeur : l'état, puis « Qui réveille… », puis « Qui s'en sert… », l'un sous l'autre
  return `<div class="disk-sleep">${state ? `<p class="disk-sleep-state">${state}</p>` : ""}${list}${listensHtml(sleep.listens)}${diskReportHtml(sleep.report)}</div>`;
}
