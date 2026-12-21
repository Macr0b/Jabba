// Écran Admins de Jabba, en trois onglets : les admins (et les invitations), qui se connecte (et les accès
// refusés), les appareils connectés. Les demandes de mot de passe restent au-dessus : elles attendent une réponse.
//
// Sommaire :
//   partagé : pages.utilisateurs (écran)
//   interne : ROLE_NAMES, ADMIN_TABS, adminTab, requestsHtml, accountsTableHtml, visitsHtml, loadDevices, bindRequests
import { accountMenu, addAdmin } from "../components/admin_accounts.js";
import { toast } from "../components/dialogs.js";
import { bindInvitations, invitationsHtml, inviteSomeone } from "../components/invite_dialog.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { timeAgo } from "../core/format.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";
import { t } from "../core/i18n.js";
import { tabToolbarHtml } from "../components/tab_toolbar.js";
import { bindTabs, tabsHtml } from "../components/tabs.js";

// ------------------------------------------------------------ utilisateurs
const ROLE_NAMES = { super: t("Super admin"), admin: t("Admin") };
const ADMIN_TABS = [
  ["admins", t("Admins")],
  ["connexions", t("Qui se connecte")],
  ["appareils", t("Appareils")],
];
let adminTab = "admins";

pages.utilisateurs = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Admins de Jabba</h1></div></div>${loadingHtml(4)}`;
  const [data, invites] = await Promise.all([
    api("/api/accounts"),
    api("/api/invitations").catch(() => ({ invitations: [] })),
  ]);
  const superAdmin = data.me.rank === "super";
  content.innerHTML = t`
    <div class="header"><div><h1>Admins de Jabba</h1><p class="subtitle">Les admins de l'appli, et qui se connecte. Tu es <strong>${escapeHtml(data.me.username)}</strong> · ${ROLE_NAMES[data.me.rank]}.</p></div></div>
    ${requestsHtml(data.requests)}
    ${!superAdmin && data.request_count ? t`<div class="banner"><span>${data.request_count} demande${data.request_count > 1 ? "s" : ""} de mot de passe en attente : seul un super admin peut y répondre.</span></div>` : ""}
    ${tabsHtml(
      ADMIN_TABS.map(([key, name]) => [key, name, key === "connexions" ? data.refusals.length : 0]),
      adminTab,
    )}
    <div data-tab="admins">
    ${tabToolbarHtml(
      escapeHtml(t("Les comptes Nextcloud sont à part, dans Comptes.")),
      t`<button class="btn" id="add">Ajouter un admin</button><button class="btn btn-primary" id="invite">Inviter quelqu'un</button>`,
    )}
    ${accountsTableHtml(data.accounts)}
    ${invitationsHtml(invites.invitations)}
    <section class="card pad">
      <label class="setting-row"><span><strong>Espace ouvert à tous les admins</strong><br><span class="note">${data.settings.admin_space ? t("Tous les admins peuvent ajouter des comptes. Seul un super admin peut nommer ou retirer un super admin.") : t("Seul un super admin peut ouvrir cet espace.")}${superAdmin ? "" : t(" Réglé par le super admin.")}</span></span>
        <button class="switch" role="switch" aria-checked="${data.settings.admin_space}" id="space"${superAdmin ? "" : " disabled"}><span></span></button></label>
    </section>
    </div>
    ${visitsHtml(data)}
    <section class="card pad" data-tab="appareils"><h2>Appareils connectés</h2>
      <p class="note" style="margin:6px 0 10px">Chaque appareil reste connecté 30 jours. Déconnecte celui que tu as perdu ou prêté.${superAdmin ? "" : t(" Tu vois tes propres appareils.")}</p>
      <div class="log" id="devices"><div class="skeleton"></div></div></section>`;
  loadDevices();
  bindTabs(content, adminTab, (key) => (adminTab = key));
  const reload = () => pages.utilisateurs().catch(showError);
  bindRequests(reload);
  const space = $("#space");
  if (space && superAdmin)
    space.onclick = async () => {
      const opened = space.getAttribute("aria-checked") !== "true";
      try {
        await api("/api/account-settings", { method: "POST", json: { admin_space: opened } });
      } catch (error) {
        toast(error.message, true);
      }
      reload();
    };
  $("#invite").onclick = () => inviteSomeone(superAdmin, reload);
  bindInvitations(content, reload);
  $("#add").onclick = () => addAdmin(superAdmin, reload);
  content
    .querySelectorAll(".btn-menu")
    .forEach((element) =>
      element.addEventListener("click", () => accountMenu(data.accounts[+element.dataset.i], superAdmin, reload)),
    );
};

// Les demandes de mot de passe oublié, en bandeaux au-dessus des onglets.
function requestsHtml(requests) {
  return requests
    .map(
      (
        item,
      ) => t`<div class="banner request"><span><strong>${escapeHtml(item.name)}</strong> (${escapeHtml(item.username)}) a oublié son mot de passe · demandé par ${escapeHtml(item.requester)}, ${escapeHtml(timeAgo(item.t))}.${item.other_person ? t(" <strong>Attention : demandé depuis le compte Tailscale de quelqu'un d'autre.</strong> Le mot de passe provisoire n'ira qu'à son compte à lui.") : ""}</span>
      <span class="actions"><button class="btn btn-small btn-primary" data-accept="${escapeHtml(item.id)}">Accepter</button><button class="btn btn-small" data-refuse="${escapeHtml(item.id)}">Refuser</button></span></div>`,
    )
    .join("");
}

// Le tableau des comptes admin.
function accountsTableHtml(accounts) {
  return t`<section class="card table" aria-label="Comptes admin">
      <div class="row titles"><span>Compte</span><span class="col-wide">Rang</span><span class="col-wide">Dernière connexion</span><span></span></div>
      ${accounts
        .map(
          (item, index) => `
        <div class="row">
          <span class="name"><span class="avatar" aria-hidden="true">${escapeHtml((item.name || item.username)[0].toUpperCase())}</span>
            <span>${escapeHtml(item.name)}<span class="path-detail">${escapeHtml(item.username)}${item.system ? t(" · mot de passe du serveur") : item.tailscale ? t(" · Tailscale : ") + escapeHtml(item.tailscale) : t(" · sans compte Tailscale")}${item.temporary ? t(" · mot de passe provisoire") : ""}</span>
            <span class="mobile-detail">${ROLE_NAMES[item.rank]}</span></span></span>
          <span class="col-wide"><span class="badge ${item.rank === "super" ? "p-warn" : "p-grey"}">${ROLE_NAMES[item.rank]}</span></span>
          <span class="grey col-wide">${item.system ? "—" : escapeHtml(timeAgo(item.last_login))}</span>
          ${item.system ? "<span></span>" : t`<button class="btn-menu" data-i="${index}" aria-label="Actions pour ${escapeHtml(item.name)}">•••</button>`}
        </div>`,
        )
        .join("")}
    </section>`;
}

// L'onglet « Qui se connecte » : les visites, puis les accès refusés.
function visitsHtml(data) {
  const byLogin = Object.fromEntries(
    data.accounts.filter((item) => item.tailscale).map((item) => [item.tailscale, item]),
  );
  return t`<section class="card pad" data-tab="connexions">
      <h2>Qui se connecte</h2>
      <p class="note" style="margin:6px 0 10px">Rempli tout seul par Tailscale : chaque personne qui ouvre l'appli, depuis quel appareil.</p>
      <div class="log">${
        data.visits
          .map(
            (item) => `<div class="event">
          <span class="family">${data.owners.includes(item.login) ? t("Propriétaire") : byLogin[item.login] ? ROLE_NAMES[byLogin[item.login].rank] : t("Accès")}</span>
          <span class="event-text">${escapeHtml(item.name)} <span class="note">· ${escapeHtml(item.login)}${item.device ? " · " + escapeHtml(item.device) : ""} · ${item.n || 1} visite${(item.n || 1) > 1 ? "s" : ""}</span></span>
          <span class="note event-when">${escapeHtml(timeAgo(item.latest))}</span></div>`,
          )
          .join("") || t('<p class="note">Personne pour l\'instant.</p>')
      }</div>
      ${
        data.refusals.length
          ? t`<h2 style="margin-top:16px">Accès refusés</h2><div class="log">${data.refusals
              .map(
                (item) => t`<div class="event f-admin"><span class="family">Refusé</span>
          <span class="event-text">${escapeHtml(item.login)}${item.device ? ` <span class="note">· ${escapeHtml(item.device)}</span>` : ""}</span><span class="note event-when">${escapeHtml(timeAgo(item.t))}</span></div>`,
              )
              .join("")}</div>`
          : ""
      }
      <p class="note" style="margin-top:10px">Pour donner l'accès à quelqu'un : ajoute-le comme admin avec son compte Tailscale. Les propriétaires sont ceux du fichier de réglages du serveur.</p>
    </section>`;
}

// L'onglet Appareils se remplit après coup : la liste des sessions ouvertes.
function loadDevices() {
  api("/api/sessions")
    .then((seconds) => {
      const element = $("#devices");
      if (!element) return;
      element.innerHTML =
        seconds
          .map(
            (item) => t`<div class="event"><span class="family">${escapeHtml(item.username)}</span>
      <span class="event-text">${escapeHtml(item.device || t("Appareil inconnu"))} <span class="note">· connecté ${escapeHtml(timeAgo(item.created))} · vu ${escapeHtml(timeAgo(item.seen))}</span></span>
      <span>${item.current ? t('<span class="badge p-ok">Cet appareil</span>') : t`<button class="btn btn-small" data-session="${escapeHtml(item.id)}">Déconnecter</button>`}</span></div>`,
          )
          .join("") || t('<p class="note">Aucun.</p>');
      element.querySelectorAll("[data-session]").forEach((element) =>
        element.addEventListener("click", async () => {
          try {
            await api(`/api/sessions/${encodeURIComponent(element.dataset.session)}/close`, { method: "POST" });
            toast(t("Appareil déconnecté"));
          } catch (error) {
            toast(error.message, true);
          }
          pages.utilisateurs().catch(showError);
        }),
      );
    })
    .catch(() => {});
}

// Accepter ou refuser une demande de mot de passe.
function bindRequests(reload) {
  content.querySelectorAll("[data-accept],[data-refuse]").forEach((element) =>
    element.addEventListener("click", async () => {
      const accept = !!element.dataset.accept;
      try {
        await api(`/api/account-requests/${encodeURIComponent(element.dataset.accept || element.dataset.refuse)}`, {
          method: "POST",
          json: { accepter: accept },
        });
        toast(accept ? t("Acceptée : le mot de passe provisoire s'affichera sur son appareil") : t("Demande refusée"));
      } catch (error) {
        toast(error.message, true);
      }
      reload();
    }),
  );
}
