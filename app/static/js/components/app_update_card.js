// La carte « Appli Jabba » de l'écran Système : la version installée, la suivante, l'installer (avec sa barre de
// progression), l'historique des versions.
//
// Sommaire :
//   partagé : appUpdateCard
//   interne : CHANGE_KINDS, changesHtml, updateBodyHtml, loadVersions, installUpdate, followInstall, showFailure
import { confirmAction, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

// Les notes de version, rangées par catégorie comme dans Nestor : une étiquette de couleur, puis une ligne par
// changement (même ordre et mêmes noms que les notes publiées sur GitHub).
const CHANGE_KINDS = () => [
  ["new", t("Nouveau")],
  ["improved", t("Amélioré")],
  ["fixed", t("Corrigé")],
  ["security", t("Sécurité")],
  ["internal", t("Sous le capot")],
];

function changesHtml(changes) {
  const list = changes.map((item) => (typeof item === "string" ? { type: "new", text: item } : item));
  return CHANGE_KINDS()
    .map(([kind, label]) => {
      const items = list.filter((item) => item.type === kind);
      if (!items.length) return "";
      return `<div class="change-group"><span class="change-kind" data-kind="${kind}">${escapeHtml(label)}</span>
        <ul>${items.map((item) => `<li>${escapeHtml(item.text)}</li>`).join("")}</ul></div>`;
    })
    .join("");
}

export async function appUpdateCard(check = false) {
  const element = $("#update");
  if (!element) return;
  const data = await api("/api/app/update" + (check ? "?check=1" : ""));
  const body = updateBodyHtml(data);
  element.innerHTML = t`<h2>Appli Jabba</h2><div style="margin-top:8px">${body}</div>
    <details class="history"><summary>Historique des versions</summary><div id="versions"><div class="skeleton"></div></div></details>`;
  const details = element.querySelector(".history");
  details.addEventListener("toggle", () => loadVersions(details, data.current));
  const button = $("#check");
  const installButton = $("#install");
  if (button)
    button.onclick = () => {
      button.disabled = true;
      appUpdateCard(true).catch((entry) => toast(entry.message, true));
    };
  if (installButton) installButton.onclick = () => installUpdate(element, data);
}

// Le corps de la carte : pas encore relié, à jour, ou une version à installer.
function updateBodyHtml(data) {
  if (!data.repository)
    return t`<p class="note">Pas encore reliée à GitHub : les mises à jour se feront ici en un clic une fois le dépôt réglé.</p>`;
  else if (!data.ready)
    return t`<p class="note">Le dépôt est réglé (${escapeHtml(data.repository)}), mais le dossier de l'appli sur le serveur n'est pas encore relié à GitHub.</p>`;
  else if (data.available)
    return t`<div class="banner" style="margin-bottom:10px"><span><strong>Version ${escapeHtml(data.latest.version)} disponible</strong> (tu as la ${escapeHtml(data.current)}).</span></div>
      ${data.latest.notes ? `<pre class="release-notes">${escapeHtml(data.latest.notes.replace(/^#+ /gm, ""))}</pre>` : ""}
      <div class="actions"><button class="btn btn-primary" id="install">Installer la ${escapeHtml(data.latest.version)}</button></div>`;
  return t`<p class="note" style="margin-bottom:10px">À jour : version ${escapeHtml(data.current)}${data.latest ? "" : t(" (GitHub n'a pas répondu)")}.</p><div class="actions"><button class="btn" id="check">Vérifier maintenant</button></div>`;
}

// L'historique des versions, chargé quand on l'ouvre.
async function loadVersions(details, current) {
  if (!details.open || details.dataset.charge) return;
  details.dataset.charge = "1";
  try {
    const versions = await api("/api/app/versions");
    $("#versions").innerHTML =
      versions
        .map(
          (item) => t`<div class="version">
      <div class="version-header"><strong>Version ${escapeHtml(item.version)}</strong>${item.version === current ? t(' <span class="badge p-ok">Installée</span>') : ""}<span class="note">${escapeHtml(new Date(item.date + "T12:00:00").toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }))}</span></div>
      ${changesHtml(item.changes)}</div>`,
        )
        .join("") || t('<p class="note">Pas d\'historique.</p>');
  } catch (error) {
    $("#versions").innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
  }
}

// « Installer la X » : confirmer, lancer, puis suivre.
async function installUpdate(element, data) {
  if (
    !(await confirmAction({
      title: t`Installer la version ${data.latest.version} ?`,
      text: t(
        "L'appli se coupe 1 à 3 minutes pendant l'installation, puis se recharge toute seule. Les outils, tes fichiers et tes réglages ne sont pas touchés.",
      ),
      confirmLabel: t("Installer"),
    }))
  )
    return;
  try {
    await api("/api/app/update", { method: "POST" });
    if (await followInstall(element, data.latest.version)) return;
    toast(t("L'installation prend plus de temps que prévu. Recharge la page dans quelques minutes."), true);
  } catch (error) {
    toast(error.message, true);
  }
}

// Suivre l'installation jusqu'à ce que la nouvelle version réponde (20 minutes au plus). Vrai si c'est fini
// (installée ou ratée), faux si c'est encore trop long.
async function followInstall(element, version) {
  const start = Date.now();
  element.innerHTML = t`<h2>Appli Jabba</h2>
  <p style="margin:8px 0 6px"><strong>Installation de la ${escapeHtml(version)}</strong></p>
  <div class="update-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="3"><span style="width:3%"></span></div>
  <p class="note" id="update-step">Préparation…</p>`;
  let percent = 3;
  const render = (value, amount = null) => {
    // jamais de recul ; entre deux étapes, la barre avance doucement d'elle-même
    percent = Math.min(97, Math.max(percent + 0.4, amount ?? 0));
    const node = element.querySelector(".update-bar");
    if (!node) return;
    node.setAttribute("aria-valuenow", String(Math.round(percent)));
    node.firstElementChild.style.width = percent + "%";
    $("#update-step").textContent = value;
  };
  while (Date.now() - start < 20 * 60000) {
    await new Promise((result) => setTimeout(result, 3000));
    try {
      const result = await api("/api/me");
      if (result.version === version) {
        render(t("Installée ! Rechargement…"), 100);
        percent = 100;
        element.querySelector(".update-bar span").style.width = "100%";
        setTimeout(() => location.reload(), 800);
        return true;
      }
      const info = await api("/api/app/update/status");
      if (info.status === "failed") {
        showFailure(element, info);
        return true;
      }
      const minutes = Math.floor((Date.now() - start) / 60000);
      render(
        t`${info.step || t("Installation en cours")}${minutes ? ` · ${minutes} min` : ""} — jusqu'à 10 minutes sur un petit serveur. Ne ferme pas cette page.`,
        info.percent,
      );
    } catch (_) {
      render(t("Redémarrage de l'appli…"), 94);
    }
  }
  return false;
}

// L'installation a échoué : la version actuelle continue, on peut réessayer.
function showFailure(element, info) {
  element.innerHTML = t`<h2>Appli Jabba</h2>
  <div class="error" style="margin-top:8px"><strong>La version ${escapeHtml(info.version)} ne s'est pas installée.</strong> Ta version actuelle continue de fonctionner normalement.</div>
  ${info.detail && info.detail.length ? `<pre class="release-notes">${escapeHtml(info.detail.join("\n"))}</pre>` : ""}
  <div class="actions"><button class="btn btn-primary" id="retry-update">Réessayer</button></div>`;
  $("#retry-update").onclick = () => appUpdateCard(true).catch((error) => toast(error.message, true));
}
