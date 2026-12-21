// Écran Comptes (pages/cloud.js) : les morceaux de page — mise en route, une ligne de compte, les comptes à
// valider, l'onglet des dossiers et rangs, les réglages.
//
// Sommaire :
//   partagé : showSetUp, accountRowHtml, pendingHtml, sharingTabHtml, settingsHtml
//   interne : accessText
import { groupLabel } from "./share.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatGigabytes, formatBytes } from "../core/format.js";
import { t } from "../core/i18n.js";

// Nextcloud est allumé mais pas encore réglé : un seul bouton, « Mettre en route ».
export function showSetUp(superAdmin, act, reload) {
  content.innerHTML = t`<div class="header"><div><h1>Comptes Nextcloud</h1><p class="subtitle">Pas encore en route.</p></div></div>
      <section class="card pad"><h2>Mettre en route</h2>
        <p class="note" style="margin:8px 0">Comme un cloud de fichiers : chacun peut demander un compte, et un super admin le valide ici. Chaque compte a <strong>5 Go</strong> par défaut, que les admins peuvent changer sans dépasser le plafond. Des <strong>dossiers communs</strong> peuvent être partagés avec tous les membres ou avec un groupe.</p>
        <p class="note" style="margin:8px 0 14px">Jabba installe deux applis officielles de Nextcloud (inscription, dossiers communs) et pose les réglages. Les comptes déjà créés ne changent pas.</p>
        ${superAdmin ? t('<div class="actions"><button class="btn btn-primary" id="cloud-route">Mettre en route</button></div>') : t('<p class="note">Seul un super admin peut le faire.</p>')}
      </section>`;
  const button = $("#cloud-route");
  if (button)
    button.onclick = async () => {
      button.disabled = true;
      button.textContent = t("Installation… (1 à 2 minutes)");
      await act("/api/cloud/set-up", {}, t("Comptes Nextcloud en route"));
      reload();
    };
}

// Un compte : nom, rang, badges, espace utilisé.
export function accountRowHtml(item, cloud) {
  const value = item.quota && item.used != null ? Math.min(100, Math.round((100 * item.used) / item.quota)) : 0;
  return `<button class="cloud-account" data-account="${escapeHtml(item.id)}">
      <span class="cloud-who"><strong>${escapeHtml(item.name)}</strong> <span class="note">${escapeHtml(item.id)}${item.email ? " · " + escapeHtml(item.email) : ""}</span>
        <span class="cloud-badges">${item.cloud_rank ? `<span class="badge p-ok">${escapeHtml((cloud.ranks.find((rank) => rank.id === item.cloud_rank) || {}).name || "")}</span>` : ""}${item.state === "suspended" ? t('<span class="badge p-red">Suspendu</span>') : ""}${item.level === "full" ? t('<span class="badge p-red" title="Plus rien ne se synchronise : donne-lui plus d\'espace">Plein</span>') : item.level === "near" ? t('<span class="badge p-warn" title="Un gros fichier pourrait ne plus passer">Presque plein</span>') : ""}${item.admin ? t('<span class="badge p-grey">Admin Nextcloud</span>') : ""}${item.groups
          .filter((item) => item !== cloud.all && item !== "admin" && !item.startsWith("rang-"))
          .map((item) => `<span class="badge p-grey">${escapeHtml(item)}</span>`)
          .join("")}</span></span>
      <span class="cloud-space"><span>${item.used != null ? formatBytes(item.used) + " / " : ""}${formatGigabytes(item.quota)}</span>${item.quota ? `<span class="gauge"><span style="width:${value}%;${item.level ? "background:var(--rouge)" : ""}"></span></span>` : ""}</span>
    </button>`;
}

// Qui voit un dossier commun, en clair.
function accessText(item, cloud) {
  return;
  item.access
    .map(
      (currentAccess) =>
        `${escapeHtml(groupLabel(currentAccess.group, cloud))} : ${escapeHtml(cloud.modes[currentAccess.mode].name.toLowerCase())}`,
    )
    .join(" · ") || t("Personne");
}

// Les demandes de compte à valider.
export function pendingHtml(pending, superAdmin) {
  if (!pending.length) return "";
  return t`<section class="card pad cloud-pending"><h2>À valider</h2>
      ${pending
        .map(
          (
            item,
          ) => `<div class="backup-row"><span><strong>${escapeHtml(item.name)}</strong> <span class="note">${escapeHtml(item.id)}${item.email ? " · " + escapeHtml(item.email) : ""}</span></span>
        ${superAdmin ? t`<span class="actions"><button class="btn btn-small" data-refuse="${escapeHtml(item.id)}">Refuser</button><button class="btn btn-primary btn-small" data-approve="${escapeHtml(item.id)}">Valider</button></span>` : t('<span class="note">Un super admin doit valider</span>')}</div>`,
        )
        .join("")}
    </section>`;
}

// L'onglet « Dossiers et rangs ».
export function sharingTabHtml(cloud) {
  return t`<div class="grid g2" data-tab="partage">
      <section class="card pad"><div class="card-header"><h2>Dossiers communs</h2><button class="btn btn-small" id="cloud-folder">Nouveau</button></div>
        <p class="note" style="margin:6px 0 8px">Ils apparaissent dans le Nextcloud de chaque personne qui y a accès.</p>
        <div class="backup-list">${cloud.folders.map((item) => `<button class="backup-row" data-folder="${item.id}"><span><strong>${escapeHtml(item.name)}</strong><br><span class="note">${accessText(item, cloud)}</span></span><span class="note">${formatBytes(item.size)}${item.quota ? " / " + formatGigabytes(item.quota) : ""}</span></button>`).join("") || t('<p class="note">Aucun pour l\'instant.</p>')}</div></section>
      <section class="card pad" id="shares"><div class="card-header"><h2>Dossiers partagés</h2></div>
        <p class="note" style="margin:6px 0 8px">Un dossier existant (même sur un disque), donné à voir à un rang ou un groupe. Pour en ajouter : Fichiers, menu du dossier, « Partager avec… ».</p>
        <div class="backup-list" id="shares-list"><p class="note">Chargement…</p></div></section>
      <section class="card pad"><div class="card-header"><h2>Rangs</h2>${cloud.creator ? t`<button class="switch" role="switch" aria-checked="${cloud.ranks_enabled}" id="ranks-enabled" aria-label="Utiliser des rangs"><span></span></button>` : ""}</div>
        <p class="note" style="margin:6px 0 8px">${
          cloud.ranks_enabled
            ? t(
                "Du plus haut au plus bas. Un dossier commun donné à un rang est vu par ce rang et ceux au-dessus, pas par ceux en dessous.",
              )
            : t(
                "Désactivés. Avec les rangs (par exemple Adhérent, Employé, Gérant), on donne des dossiers communs à un rang et à ceux au-dessus.",
              )
        }${cloud.creator ? "" : t(" Seul le compte du serveur règle les rangs.")}</p>
        ${
          cloud.ranks_enabled
            ? `<div class="backup-list">${
                [...cloud.ranks]
                  .reverse()
                  .map(
                    (rank) =>
                      `<button class="backup-row" data-rank="${escapeHtml(rank.id)}"${cloud.creator ? "" : " disabled"}><span><strong>${escapeHtml(rank.name)}</strong></span><span class="note">${rank.members} personne${rank.members > 1 ? "s" : ""}</span></button>`,
                  )
                  .join("") || t('<p class="note">Aucun rang pour l\'instant.</p>')
              }</div>
        ${cloud.creator ? t('<div class="actions" style="margin-top:10px"><button class="btn btn-small" id="rank-new">Nouveau rang</button></div>') : ""}`
            : ""
        }
      </section>
      <section class="card pad"><div class="card-header"><h2>Groupes</h2><button class="btn btn-small" id="cloud-group">Nouveau</button></div>
        <p class="note" style="margin:6px 0 8px">Pour donner un dossier commun à quelques personnes (le fablab, la famille…). Chaque compte validé fait partie de « Tous les membres ».</p>
        <div class="backup-list">${cloud.groups.map((item) => `<button class="backup-row" data-group="${escapeHtml(item.id)}"><span><strong>${escapeHtml(groupLabel(item.id, cloud))}</strong></span><span class="note">${item.members.length} membre${item.members.length > 1 ? "s" : ""}</span></button>`).join("")}</div></section>
    </div>`;
}

// L'onglet « Charte et réglages » (super admin).
export function settingsHtml(cloud) {
  return t`<section class="card pad"><h2>Charte d'inscription</h2>
        <p class="note" style="margin:6px 0 10px">Affichée sur le formulaire « S'inscrire » de Nextcloud : ce que la personne accepte en créant son compte.</p>
        <textarea id="cloud-charter" rows="9" maxlength="${cloud.charter_max}" style="width:100%">${escapeHtml(cloud.charter)}</textarea>
        <div class="actions" style="margin-top:10px"><button class="btn" id="charter-template">Reprendre le modèle</button><button class="btn btn-primary" id="charter-save">Enregistrer</button></div>
      </section>
      <section class="card pad"><h2>Réglages</h2>
        <label class="setting-row"><span><strong>Espace des nouveaux comptes</strong></span><button class="btn btn-small" id="cloud-default">${escapeHtml(cloud.state.default_quota.replace(" GB", " Go").replace(" MB", " Mo"))}</button></label>
        <label class="setting-row"><span><strong>Plafond par compte</strong><br><span class="note">Un admin ne peut pas donner plus. Un super admin, si.</span></span><button class="btn btn-small" id="cloud-cap">${cloud.cap_gb} Go</button></label>
        <p class="note" style="margin-top:10px">Inscription : lien « S'inscrire » sur la page de connexion de Nextcloud. Tant que Nextcloud n'a pas d'adresse publique, seuls ceux qui ont accès au serveur peuvent l'ouvrir. L'adresse e-mail n'est pas vérifiée (pas encore de serveur d'e-mails).</p>
      </section>`;
}
