// Menu ••• › Réglages, dans la carte de l'outil (super admin) : pour chaque outil, sa mise à jour automatique
// (services/tool_auto_settings.py) ; Vaultwarden : ouvrir ou fermer les inscriptions ; Time Machine : la place
// maximale des sauvegardes des ordinateurs (services/tool_switches.py). Ces deux-là passent par la configuration
// de l'outil (copie avant, et l'ancienne remise s'il ne repart pas).
//
// Sommaire :
//   partagé : renderToolSettings
//   interne : autoUpdateHtml, signupsHtml, limitHtml, saveSettings
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

function autoUpdateHtml(data) {
  const label = t("Mise à jour automatique");
  const why = !data.auto_global
    ? t("Les mises à jour automatiques sont coupées pour tous les outils (Réglages › Serveur).")
    : data.auto_update
      ? t(
          "Trois jours après la sortie d'une version, aux heures de travail, avec retour à l'ancienne si la nouvelle ne repart pas.",
        )
      : t("Tu l'installes toi-même : Jabba te prévient quand une nouvelle version sort.");
  return `<label class="setting-row"><span><strong>${escapeHtml(label)}</strong><br><span class="note">${escapeHtml(why)}</span></span>
    <button class="switch" role="switch" aria-checked="${data.auto_global && data.auto_update}" data-setting="auto_update" aria-label="${escapeHtml(label)}"${data.auto_global ? "" : " disabled"}><span></span></button></label>`;
}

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
    toast(
      "auto_update" in body
        ? t`${item.name} : réglage enregistré`
        : t`${item.name} : réglage enregistré, l'outil redémarre`,
    );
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
  const own = { vaultwarden: signupsHtml, "time-machine": limitHtml }[data.kind];
  panel.innerHTML = autoUpdateHtml(data) + (own ? own(data) : "");
  panel.querySelector('[data-setting="auto_update"]')?.addEventListener("click", (event) => {
    event.currentTarget.disabled = true;
    saveSettings(panel, item, { auto_update: !data.auto_update });
  });
  panel.querySelector('[data-setting="signups_open"]')?.addEventListener("click", (event) => {
    event.currentTarget.disabled = true;
    saveSettings(panel, item, { signups_open: !data.signups_open });
  });
  panel.querySelector("form")?.addEventListener("submit", (event) => {
    event.preventDefault();
    saveSettings(panel, item, { limit_gb: Number(event.currentTarget.elements.namedItem("limit").value) || 0 });
  });
}
