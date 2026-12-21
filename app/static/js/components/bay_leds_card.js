// Disques › Voyants des baies : seulement sur un NAS reconnu (série DX/DXP) (services/bay_leds.py). Chaque baie dit l'état
// de son disque ; « Repérer » fait clignoter une baie 2 minutes, pour trouver le bon disque à sortir.
//
// Sommaire :
//   partagé : bayLedsCardHtml(), loadBayLedsCard()
//   interne : STATES, render
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { toast } from "./dialogs.js";

const STATES = {
  ok: t("vert : en service"),
  asleep: t("vert faible : il dort"),
  busy: t("orange qui respire : recopie ou vérification"),
  watch: t("orange : santé à surveiller"),
  broken: t("rouge qui clignote : en panne"),
  locate: t("blanc qui clignote : repérage"),
  empty: t("éteint : baie vide"),
};

function render(place, data) {
  const canSwitch = state.admin?.rank === "super";
  const bays = data.bays
    .map(
      (
        bay,
      ) => `<li><span><strong>${escapeHtml(t`Baie ${bay.bay}`)}</strong> <span class="note">${escapeHtml(bay.device || "")} · ${escapeHtml(STATES[bay.state] || bay.state)}</span></span>
        ${bay.device ? `<button class="btn btn-small" type="button" data-locate="${bay.bay}">${escapeHtml(t("Repérer"))}</button>` : ""}</li>`,
    )
    .join("");
  place.innerHTML = `<div class="card-header"><h2>${escapeHtml(t("Voyants des baies"))}</h2>
      <button class="switch" role="switch" aria-checked="${data.enabled}" id="bay-leds-switch" aria-label="${escapeHtml(t("Voyants des baies"))}"${canSwitch ? "" : " disabled"}><span></span></button></div>
    <p class="note">${escapeHtml(t`${data.model} : chaque voyant dit l'état du disque de sa baie, sans le réveiller. Plus faibles la nuit.`)}</p>
    ${data.enabled ? `<ul class="mirror-members">${bays}</ul>` : ""}`;
  place.hidden = false;
  $("#bay-leds-switch").onclick = async () => {
    try {
      render(place, await api("/api/bay-leds", { method: "POST", json: { enabled: !data.enabled } }));
    } catch (error) {
      toast(error.message, true);
    }
  };
  place.querySelectorAll("[data-locate]").forEach((button) => {
    button.onclick = async () => {
      try {
        await api("/api/bay-leds/locate", { method: "POST", json: { bay: Number(button.dataset.locate) } });
        toast(t`La baie ${button.dataset.locate} clignote en blanc pendant 2 minutes`);
      } catch (error) {
        toast(error.message, true);
      }
    };
  });
}

export function bayLedsCardHtml() {
  return `<section class="card pad" id="bay-leds-card" hidden></section>`;
}

export async function loadBayLedsCard() {
  const place = $("#bay-leds-card");
  if (!place) return;
  const data = await api("/api/bay-leds");
  if (place.isConnected && data.supported) render(place, data);
}
