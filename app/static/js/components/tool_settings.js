// Menu ••• › Réglages, dans la carte de l'outil (super admin ; services/tool_switches.py) :
// Vaultwarden : ouvrir ou fermer les inscriptions ; Time Machine : la place maximale des sauvegardes des ordinateurs.
// Chaque changement passe par la configuration de l'outil (copie avant, et l'ancienne remise s'il ne repart pas).
//
// Sommaire :
//   partagé : renderToolSettings
//   interne : signupsHtml, limitHtml, saveSettings
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function signupsHtml(data) {
  return `<label class="setting-row"><span><strong>${escapeHtml(t("Inscriptions ouvertes"))}</strong><br><span class="note">${escapeHtml(
    data.signups_open
      ? t(
          "Toute personne qui atteint le serveur par Tailscale peut se créer un coffre. Ferme-les une fois ton compte créé.",
        )
      : t("Personne ne peut se créer de coffre. Rouvre-les le temps d'ajouter quelqu'un."),
  )}</span></span>
    <button class="switch" role="switch" aria-checked="${data.signups_open}" data-setting="signups_open" aria-label="${escapeHtml(t("Inscriptions ouvertes"))}"><span></span></button></label>`;
}

function limitHtml(data) {
  const now = data.limit_gb ? t`${data.limit_gb} Go au plus` : t("sans limite");
  return `<form class="tool-settings-form" data-setting="limit_gb">
      <p class="note">${escapeHtml(t`Aujourd'hui : ${now}. Place libre sur le disque de données : ${data.free_gb} Go. Quand c'est plein, Time Machine efface les plus anciennes sauvegardes.`)}</p>
      <label class="field"><span>${escapeHtml(t("Place maximale (Go, 0 = sans limite)"))}</span>
        <input name="limit" type="number" min="0" step="10" inputmode="numeric" value="${data.limit_gb}"></label>
      <div class="actions"><button class="btn btn-primary" type="submit">${escapeHtml(t("Enregistrer"))}</button></div></form>`;
}

async function saveSettings(panel, item, body) {
  try {
    await api(`/api/tools/${encodeURIComponent(item.id)}/settings`, { method: "PUT", json: body });
    toast(t`${item.name} : réglage enregistré, l'outil redémarre`);
  } catch (error) {
    toast(error.message, true);
  }
  renderToolSettings(panel, item);
}

export async function renderToolSettings(panel, item) {
  panel.innerHTML = `<p class="note">${escapeHtml(t("Lecture des réglages…"))}</p>`;
  let data;
  try {
    data = await api(`/api/tools/${encodeURIComponent(item.id)}/settings`);
  } catch (error) {
    panel.innerHTML = `<p class="note memory-alert">${escapeHtml(error.message)}</p>`;
    return;
  }
  panel.innerHTML = data.kind === "vaultwarden" ? signupsHtml(data) : limitHtml(data);
  panel.querySelector('[data-setting="signups_open"]')?.addEventListener("click", (event) => {
    event.currentTarget.disabled = true;
    saveSettings(panel, item, { signups_open: !data.signups_open });
  });
  panel.querySelector("form")?.addEventListener("submit", (event) => {
    event.preventDefault();
    saveSettings(panel, item, { limit_gb: Number(event.currentTarget.elements.namedItem("limit").value) || 0 });
  });
}
