// Écran Comptes : comptes Nextcloud (inscriptions, espace, rangs, groupes, dossiers communs).
//
// Sommaire :
//   partagé : pages.nuage (écran)
//   interne : CLOUD_TABS, cloudTab, bindCharter
//   (morceaux de page : components/cloud_views.js ; comptes : components/cloud_accounts.js ; dossiers, rangs, groupes : components/cloud_sharing.js)
import { toast } from "../components/dialogs.js";
import { tabToolbarHtml } from "../components/tab_toolbar.js";
import { bindTabs, tabsHtml } from "../components/tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatGigabytes } from "../core/format.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";
import { t } from "../core/i18n.js";
import { bindAccounts, bindCloudSettings } from "../components/cloud_accounts.js";
import { bindSharing } from "../components/cloud_sharing.js";
import { accountRowHtml, pendingHtml, settingsHtml, sharingTabHtml, showSetUp } from "../components/cloud_views.js";

const CLOUD_TABS = [
  ["comptes", t("Comptes")],
  ["partage", t("Dossiers et rangs")],
  ["reglages", t("Charte et réglages")],
];
let cloudTab = "comptes";

pages.nuage = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Comptes Nextcloud</h1></div></div>${loadingHtml(4)}`;
  const cloud = await api("/api/cloud");
  const superAdmin = cloud.rank === "super";
  const reload = () => pages.nuage().catch(showError);
  const act = async (url, json, ok) => {
    try {
      const result = await api(url, { method: "POST", json });
      if (ok) toast(ok);
      return result;
    } catch (error) {
      toast(error.message, true);
      return null;
    }
  };
  if (!cloud.state.present) {
    content.innerHTML = t`<div class="header"><div><h1>Comptes Nextcloud</h1></div></div>
      <section class="card pad"><p>Nextcloud n'est pas allumé. Active-le dans l'<a href="#/outils">Établi</a>, puis reviens ici.</p></section>`;
    return;
  }
  if (!cloud.state.ready) return showSetUp(superAdmin, act, reload);
  const pending = cloud.accounts.filter((item) => item.state === "pending");
  const others = cloud.accounts.filter((item) => item.state !== "pending");
  content.innerHTML = t`
    <div class="header"><div><h1>Comptes Nextcloud</h1><p class="subtitle">${others.length} compte${others.length > 1 ? "s" : ""} · ${formatGigabytes(cloud.promised)} promis${cloud.space ? t` · ${formatGigabytes(cloud.space.total - cloud.space.used)} libres sur le disque de données` : ""}</p></div>
      <div class="actions"><a class="btn" href="#/utilisateurs">Admins de Jabba</a></div></div>
    ${pendingHtml(pending, superAdmin)}
    ${tabsHtml(
      CLOUD_TABS.filter(([key]) => key !== "reglages" || superAdmin).map(([key, name]) => [
        key,
        name,
        key === "comptes" ? pending.length : 0,
      ]),
      cloudTab,
    )}
    <div data-tab="comptes">
    ${tabToolbarHtml(escapeHtml(t("Chaque personne a son Nextcloud, avec son espace et ses dossiers communs.")), superAdmin ? t('<button class="btn btn-primary" id="cloud-add">Ajouter un compte</button>') : "")}
    <section class="card pad"><div class="card-header"><h2>Comptes</h2></div>
      <div class="backup-list">${others.map((item) => accountRowHtml(item, cloud)).join("") || t('<p class="note">Aucun compte.</p>')}</div></section>
    </div>
    ${sharingTabHtml(cloud)}
    <div class="grid g2" data-tab="reglages">
      ${superAdmin ? settingsHtml(cloud) : ""}
    </div>`;
  // Onglets : un seul visible à la fois, et on revient sur le même après une action.
  bindTabs(content, cloudTab, (key) => (cloudTab = key));
  bindCharter(cloud, act, reload);

  const context = { cloud, superAdmin, reload, act };
  bindAccounts(context);
  bindSharing(context);
  if (superAdmin) bindCloudSettings(context);
};

// La charte d'inscription : l'enregistrer, ou reprendre le modèle.
function bindCharter(cloud, act, reload) {
  const choice = $("#charter-save");
  if (choice) {
    choice.onclick = async () => {
      if (await act("/api/cloud/theme", { text: $("#cloud-charter").value }, t("Charte enregistrée"))) reload();
    };
    $("#charter-template").onclick = () => {
      $("#cloud-charter").value = cloud.default_charter;
    };
  }
}
