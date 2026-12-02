// Carte « Heures de travail » (Réglages › Serveur) : les heures où le serveur fait ses tâches
// gourmandes (tes heures creuses, par exemple). Comme la charge programmée d'une voiture électrique :
// plusieurs plages, une frise de 24 h qui les montre d'un coup d'œil, et ce qui attend ces heures-là.
//
// Sommaire :
//   partagé : heavyHoursCard
//   interne : minutes, barHtml, rowsHtml, followersHtml, jellyfinText, bind
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { toast } from "./dialogs.js";

const LIMIT = 6;

function minutes(hour) {
  const [hours, mins] = hour.split(":").map(Number);
  return hours * 60 + mins;
}

/** La journée de 0 h à 24 h, les plages en couleur (une plage qui passe minuit : deux morceaux). */
function barHtml(ranges) {
  const pieces = [];
  for (const span of ranges) {
    const start = minutes(span.start);
    const end = minutes(span.end);
    if (start < end) pieces.push([start, end]);
    else pieces.push([start, 1440], [0, end]);
  }
  const blocks = pieces
    .map(
      ([from, to]) =>
        `<span style="left:${(from / 14.4).toFixed(2)}%;width:${((to - from) / 14.4).toFixed(2)}%"></span>`,
    )
    .join("");
  return `<div class="heavy-bar" aria-hidden="true">${blocks}</div>`;
}

function rowsHtml(ranges, editable) {
  return ranges
    .map(
      (span, index) => `<div class="heavy-row" data-row="${index}">
        <input type="time" data-start value="${escapeHtml(span.start)}" aria-label="${t("Début")}"${editable ? "" : " disabled"}>
        <span aria-hidden="true">→</span>
        <input type="time" data-end value="${escapeHtml(span.end)}" aria-label="${t("Fin")}"${editable ? "" : " disabled"}>
        ${editable ? `<button type="button" class="btn btn-small" data-remove="${index}" aria-label="${t("Retirer cette plage")}">✕</button>` : ""}
      </div>`,
    )
    .join("");
}

function jellyfinText(jellyfin) {
  if (!jellyfin.login)
    return t(
      "Jellyfin : note ses identifiants (menu ••• › Identifiants de sa carte) pour que Jabba cale ses tâches lourdes.",
    );
  if (jellyfin.state === "done")
    return t(
      "Jellyfin : aperçus de la barre de lecture, images des chapitres, volume audio… calés, arrêtés à la fin de la plage.",
    );
  if (jellyfin.state === "refused")
    return t("Jellyfin a refusé les identifiants notés : corrige-les (menu ••• › Identifiants).");
  return t("Jellyfin : ses tâches lourdes seront calées dès qu'il répondra.");
}

function followersHtml(data) {
  const items = [];
  if (data.antivirus)
    items.push(t("L'analyse antivirus complète du mois (les nouveaux fichiers restent vus chaque heure)."));
  if (data.backup.active)
    items.push(
      data.backup.starts === data.backup.hour
        ? t`La sauvegarde de la nuit, à ${escapeHtml(data.backup.starts)}.`
        : t`La sauvegarde : prévue à ${escapeHtml(data.backup.hour)}, hors des heures de travail, elle part à ${escapeHtml(data.backup.starts)}.`,
    );
  items.push(t("La mesure de fragmentation des disques (chaque mois)."));
  if (data.jellyfin.installed) items.push(jellyfinText(data.jellyfin));
  return `<ul class="heavy-followers">${items.map((item) => `<li>${item}</li>`).join("")}</ul>`;
}

export async function heavyHoursCard() {
  const element = $("#heures-travail");
  if (!element) return;
  const data = await api("/api/heavy-hours");
  const editable = state.admin && state.admin.rank === "super";
  const ranges = data.chosen ? data.ranges : [];
  element.innerHTML = t`<h2>Heures de travail</h2>
    <p class="note" style="margin:8px 0">Le serveur fait ses tâches gourmandes à ces heures-là : tes heures creuses, par exemple. ${data.chosen ? "" : t("Sans plage choisie : la nuit, de 2 h à 6 h.")}</p>
    ${barHtml(data.ranges)}
    <div class="heavy-scale note" aria-hidden="true"><span>0 h</span><span>6 h</span><span>12 h</span><span>18 h</span><span>24 h</span></div>
    <div class="heavy-rows">${rowsHtml(ranges, editable)}</div>
    ${editable ? `<div class="actions"><button type="button" class="btn" id="heavy-add"${ranges.length >= LIMIT ? " disabled" : ""}>${t("+ Ajouter une plage")}</button><button type="button" class="btn btn-primary" id="heavy-save" hidden>${t("Enregistrer")}</button></div>` : ""}
    <p style="margin:14px 0 4px"><strong>${t("Ce qui attend ces heures-là")}</strong></p>
    ${followersHtml(data)}`;
  if (editable) bind(element);
}

function bind(element) {
  const read = () =>
    [...element.querySelectorAll(".heavy-row")].map((row) => ({
      start: row.querySelector("[data-start]").value,
      end: row.querySelector("[data-end]").value,
    }));
  // La frise suit la saisie, avant même d'enregistrer.
  const changed = () => {
    $("#heavy-save").hidden = false;
    const ranges = read().filter((span) => span.start && span.end);
    element.querySelector(".heavy-bar").outerHTML = barHtml(
      ranges.length ? ranges : [{ start: "02:00", end: "06:00" }],
    );
  };
  const redraw = (list) => {
    element.querySelector(".heavy-rows").innerHTML = rowsHtml(list, true);
    $("#heavy-add").disabled = list.length >= LIMIT;
    changed();
  };
  element.addEventListener("input", (event) => event.target.matches("input[type=time]") && changed());
  element.addEventListener("click", (event) => {
    const remove = event.target.closest("[data-remove]");
    if (remove) redraw(read().filter((_, index) => index !== Number(remove.dataset.remove)));
  });
  // Première plage : la nuit (les heures creuses les plus courantes) ; les suivants : midi.
  $("#heavy-add").onclick = () => {
    const list = read();
    redraw([...list, list.length ? { start: "12:00", end: "14:00" } : { start: "22:00", end: "06:00" }]);
  };
  $("#heavy-save").onclick = async () => {
    try {
      await api("/api/heavy-hours", {
        method: "POST",
        json: { ranges: read().filter((span) => span.start && span.end) },
      });
      toast(t("Créneaux enregistrés"));
      heavyHoursCard().catch(() => {});
    } catch (error) {
      toast(error.message, true);
    }
  };
}
