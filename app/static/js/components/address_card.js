// Adresses des outils, dans Réglages → Internet : la carte de réparation. Normalement, chaque outil qui a un compte
// reçoit son adresse à part (paperless.tailxxxx.ts.net…) pendant son activation, avec la clé Tailscale
// donnée au script d'installation (services/tool_addresses.py). La carte ne s'affiche que s'il en manque
// une : serveur installé avant la 0.16.4, clé expirée, ou création ratée. Réservé au super admin.
//
// Sommaire :
//   partagé : addressCardHtml, bindAddresses
//   interne : detailHtml, toolLineHtml
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { toast } from "./dialogs.js";
import { toolIcon } from "../pages/home.js";

export function addressCardHtml() {
  if (!(state.admin && state.admin.rank === "super")) return "";
  return t`<article class="card pad tool" id="addresses-card" hidden>
      <div class="top"><div class="tool-title">${toolIcon({ id: "adresses", name: t("Adresses") })}<div><h2>Adresses des outils</h2><div class="role">Une adresse à part pour chaque outil : le trousseau ne mélange plus les mots de passe</div></div></div></div>
      <div id="addresses-detail"><p class="note">Chargement…</p></div>
    </article>`;
}

function toolLineHtml(tool) {
  const shown = tool.address
    ? `<a href="${escapeHtml(tool.address)}" target="_blank" rel="noopener">${escapeHtml(tool.address.replace("https://", ""))}</a>`
    : tool.state === "running"
      ? `<span class="badge p-grey">${escapeHtml(t("En cours…"))}</span>`
      : tool.state
        ? `<span class="note memory-alert">${escapeHtml(tool.state)}</span>`
        : `<span class="badge p-grey">${escapeHtml(t("À créer"))}</span>`;
  return `<li><strong>${escapeHtml(tool.name)}</strong> ${shown}</li>`;
}

function detailHtml(status) {
  const missing = status.tools.filter((tool) => !tool.address && tool.state !== "running");
  const list = status.tools.length
    ? `<ul class="address-list">${status.tools.map(toolLineHtml).join("")}</ul>`
    : t`<p class="note">Aucun outil avec un compte n'est allumé pour l'instant.</p>`;
  if (!missing.length) return list;
  if (status.key_ready)
    return t`${list}<div class="actions"><button class="btn btn-primary" type="button" id="addresses-create">Créer les adresses</button><button class="link" type="button" id="addresses-forget">Oublier la clé</button></div>`;
  return t`${list}
    <ol class="note">
      <li>Ouvre la page des clés de Tailscale, puis <strong>Generate access token…</strong> Description : Jabba ; expiration : laisse la valeur proposée. <strong>Generate access token</strong>, puis <strong>Copy</strong>.</li>
      <li>Colle-la ici. Jabba crée les adresses (une minute environ par outil), puis garde la clé jusqu'à son expiration : les outils que tu activeras ensuite auront leur adresse sans rien te demander.</li>
    </ol>
    <p><a class="btn" href="${escapeHtml(status.keys_page)}" target="_blank" rel="noopener">Ouvrir la page des clés Tailscale</a></p>
    <label class="field"><span>Clé d'accès (tskey-api-…)</span><input type="text" class="secret-input" id="addresses-key" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
    <div class="actions"><button class="btn btn-primary" type="button" id="addresses-save">Créer les adresses</button></div>`;
}

/** `whenDone` : rappelé quand la création se termine (les boutons « Ouvrir » prennent les nouvelles adresses) ;
 * `whenNeeded` : rappelé quand la carte s'affiche, parce qu'une adresse manque. */
export function bindAddresses(whenDone, whenNeeded) {
  const detail = $("#addresses-detail");
  if (!detail) return;
  let timer = null;
  let wasBusy = false;
  const render = (status) => {
    if (!document.body.contains(detail)) return;
    const card = $("#addresses-card");
    // Tout est en place : rien à réparer, la carte ne s'affiche pas.
    card.hidden = status.tools.every((tool) => tool.address);
    if (!card.hidden && whenNeeded) whenNeeded();
    detail.innerHTML = detailHtml(status);
    clearTimeout(timer);
    // Pendant la création, la carte se met à jour toute seule.
    const busy = status.tools.some((tool) => tool.state === "running");
    if (busy) timer = setTimeout(load, 4000);
    if (wasBusy && !busy && whenDone) return whenDone();
    wasBusy = busy;
    const call = async (button, path, json, done) => {
      button.disabled = true;
      try {
        render(await api(path, { method: "POST", json }));
        if (done) toast(done);
      } catch (error) {
        toast(error.message, true);
        button.disabled = false;
      }
    };
    const save = $("#addresses-save");
    if (save)
      save.onclick = () =>
        call(save, "/api/addresses/key", { key: $("#addresses-key").value }, t("Création des adresses lancée."));
    const create = $("#addresses-create");
    if (create) create.onclick = () => call(create, "/api/addresses/create", {}, t("Création des adresses lancée."));
    const forget = $("#addresses-forget");
    if (forget) forget.onclick = () => call(forget, "/api/addresses/forget-key", {}, t("Clé Tailscale oubliée."));
  };
  const load = () =>
    api("/api/addresses")
      .then(render)
      .catch((error) => {
        detail.innerHTML = `<p class="note memory-alert">${escapeHtml(error.message)}</p>`;
      });
  load();
}
