// Mes serveurs : passer d'un serveur Jabba à l'autre depuis la même appli (services/servers.py). Dans le menu,
// sous « Jabba » : le nom de ce serveur et sa couleur ; un toucher montre les autres, un choix ouvre leur adresse
// (la connexion se fait chez eux : rien ne passe d'un serveur à l'autre). La liste se règle dans Réglages › Serveur.
//
// Sommaire :
//   partagé : renderServerSwitcher(), serverSwitchButtonHtml(), serversCard()
//   interne : DOTS, COLOR_NAMES, current, dotHtml, buttonHtml, openSwitcher, askHello, findServers, saveServer, renderCard
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { chooseFromMenu, confirmAction, toast } from "./dialogs.js";

const DOTS = {
  vert: "#2f8f6b",
  bleu: "#3b6fd4",
  orange: "#d9822b",
  violet: "#8a5cd6",
  rose: "#d65c9a",
  gris: "#7d868c",
};
const COLOR_NAMES = {
  vert: t("Vert"),
  bleu: t("Bleu"),
  orange: t("Orange"),
  violet: t("Violet"),
  rose: t("Rose"),
  gris: t("Gris"),
};
let current = null;

function dotHtml(color) {
  return `<span class="server-dot" style="background:${DOTS[color] || DOTS.gris}" aria-hidden="true"></span>`;
}

/** Le bouton du nom du serveur (menu de gauche, et en haut de Plus sur téléphone). */
function buttonHtml() {
  return `<button class="server-switch" type="button" data-server-switch aria-label="${escapeHtml(t`Serveur : ${current.own.name}. Changer de serveur`)}">
    ${dotHtml(current.own.color)}<span>${escapeHtml(current.own.name)}</span>${current.servers.length ? `<span aria-hidden="true">▾</span>` : ""}</button>`;
}

/** Une place pour le bouton dans un écran (Plus) : il s'y pose dès que la liste est lue. */
export function serverSwitchButtonHtml() {
  return `<span class="server-switch-slot"></span>`;
}

async function openSwitcher() {
  if (!current.servers.length) {
    location.hash = "#/reglages?r=serveur";
    return;
  }
  const choice = await chooseFromMenu(t("Changer de serveur"), [
    ...current.servers.map((server) => ({ text: server.name, url: server.url })),
    { text: t("Gérer mes serveurs…"), manage: true },
  ]);
  if (!choice) return;
  if (choice.manage) location.hash = "#/reglages?r=serveur";
  else location.href = choice.url + "/#/accueil";
}

/** Une fois connecté en admin : le nom de ce serveur sous « Jabba », et un toucher pour changer. */
export async function renderServerSwitcher() {
  try {
    current = await api("/api/servers");
  } catch (_) {
    return; // pas encore connecté : rien à montrer
  }
  document.querySelectorAll(".sidebar .server-switch").forEach((element) => element.remove());
  $(".sidebar .brand")?.insertAdjacentHTML("afterend", buttonHtml());
  document.querySelectorAll(".server-switch-slot").forEach((slot) => (slot.innerHTML = buttonHtml()));
  document.querySelectorAll("[data-server-switch]").forEach((button) => (button.onclick = openSwitcher));
}

/** « Es-tu un Jabba ? » : 3 secondes au plus par appareil ; rien d'autre n'est demandé. */
async function askHello(peer) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), 3000);
  try {
    const answer = await fetch(peer.url + "/api/hello", { signal: stop.signal, credentials: "omit" });
    const data = answer.ok ? await answer.json() : null;
    return data?.jabba ? { ...peer, name: data.name || peer.name, color: data.color } : null;
  } catch (_) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function findServers(place) {
  const button = place.querySelector("#servers-find");
  button.disabled = true;
  button.textContent = t("Recherche…");
  const peers = await api("/api/servers/peers");
  const known = new Set(current.servers.map((server) => server.url));
  const found = (await Promise.all(peers.filter((peer) => !known.has(peer.url)).map(askHello))).filter(Boolean);
  place.querySelector("#servers-found").innerHTML = found.length
    ? found
        .map(
          (server) =>
            `<li><span>${dotHtml(server.color)} <strong>${escapeHtml(server.name)}</strong> <span class="note">${escapeHtml(server.url)}</span></span>
            <button class="btn btn-small" type="button" data-server-add="${escapeHtml(server.url)}" data-name="${escapeHtml(server.name)}" data-color="${escapeHtml(server.color || "")}">${escapeHtml(t("Ajouter"))}</button></li>`,
        )
        .join("")
    : `<li class="note">${escapeHtml(t("Aucun autre Jabba trouvé sur ton réseau Tailscale. Un serveur partagé avec toi apparaît une fois le partage accepté ; sinon, colle son adresse ci-dessous."))}</li>`;
  button.disabled = false;
  button.textContent = t("Chercher mes serveurs");
  place.querySelectorAll("[data-server-add]").forEach((add) => {
    add.onclick = () =>
      saveServer(place, { url: add.dataset.serverAdd, name: add.dataset.name, color: add.dataset.color });
  });
}

async function saveServer(place, body) {
  try {
    current.servers = await api("/api/servers", { method: "POST", json: body });
    toast(t`${body.name || body.url} ajouté`);
    renderCard(place);
    renderServerSwitcher();
  } catch (error) {
    toast(error.message, true);
  }
}

function renderCard(place) {
  const superAdmin = state.admin?.rank === "super";
  const colors = Object.entries(COLOR_NAMES)
    .map(
      ([key, name]) =>
        `<option value="${key}"${key === current.own.color ? " selected" : ""}>${escapeHtml(name)}</option>`,
    )
    .join("");
  const others = current.servers
    .map(
      (server) =>
        `<li><span>${dotHtml(server.color)} <strong>${escapeHtml(server.name)}</strong> <span class="note">${escapeHtml(server.url)}</span></span>
        ${superAdmin ? `<button class="btn btn-small" type="button" data-server-remove="${escapeHtml(server.url)}">${escapeHtml(t("Retirer"))}</button>` : ""}</li>`,
    )
    .join("");
  place.innerHTML = t`<h2>Mes serveurs</h2>
    <p class="note">Passe d'un serveur Jabba à l'autre depuis le menu (le nom sous « Jabba »). Chacun garde ses comptes et ses données : la connexion se fait chez lui.</p>
    <label class="field"><span>Couleur de ce serveur (${escapeHtml(current.own.name)})</span><select id="server-color"${superAdmin ? "" : " disabled"}>${colors}</select></label>
    <ul class="mirror-members">${others || `<li class="note">${t("Aucun autre serveur pour l'instant.")}</li>`}</ul>
    ${
      superAdmin
        ? t`<div class="actions"><button class="btn" type="button" id="servers-find">Chercher mes serveurs</button></div>
    <ul class="mirror-members" id="servers-found"></ul>
    <form class="inline-form" id="servers-add"><input name="url" placeholder="https://serveur.exemple.ts.net" aria-label="Adresse d'un autre serveur" required><button class="btn" type="submit">Ajouter</button></form>`
        : ""
    }`;
  if (!superAdmin) return;
  $("#server-color").onchange = async (event) => {
    try {
      current = await api("/api/servers/color", { method: "POST", json: { color: event.target.value } });
      renderServerSwitcher();
    } catch (error) {
      toast(error.message, true);
    }
  };
  $("#servers-find").onclick = () => findServers(place).catch((error) => toast(error.message, true));
  $("#servers-add").onsubmit = (event) => {
    event.preventDefault();
    saveServer(place, { url: event.target.elements.url.value });
  };
  place.querySelectorAll("[data-server-remove]").forEach((button) => {
    button.onclick = async () => {
      if (!(await confirmAction({ title: t("Retirer ce serveur de la liste ?"), confirmLabel: t("Retirer") }))) return;
      current.servers = await api("/api/servers", { method: "DELETE", json: { url: button.dataset.serverRemove } });
      renderCard(place);
      renderServerSwitcher();
    };
  });
}

/** La carte de Réglages › Serveur. */
export async function serversCard() {
  const place = $("#mes-serveurs");
  current = await api("/api/servers");
  if (place) renderCard(place);
}
