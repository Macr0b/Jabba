// Écrans Système et Plus : l'état du serveur (allumé depuis, courant, journal, appareils), sa mise à jour
// et son redémarrage. Ce qui se règle est dans l'écran Réglages (pages/settings.js).
//
// Sommaire :
//   partagé : pages.systeme (écran), pages.plus (écran)
//   interne : loadMeasures, plusRow, powerText, consumptionText, CHANGE_KINDS, changesHtml, appUpdateCard, energyCard
import { confirmAction, toast } from "../components/dialogs.js";
import { renderServerSwitcher, serverSwitchButtonHtml } from "../components/server_switcher.js";
import { logOut } from "../core/admin_session.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes, formatDuration, formatPercent, timeAgo } from "../core/format.js";
import { icon, toolIconName } from "../core/icons.js";
import { pages } from "../core/pages.js";
import { state } from "../core/state.js";
import { loadingHtml } from "../core/tasks.js";
import { activityLine } from "./activity.js";
import { t } from "../core/i18n.js";

pages.systeme = async () => {
  content.innerHTML = t`<div class="header"><div><h1>Système</h1></div></div>${loadingHtml()}`;
  const item = await api("/api/system");
  content.innerHTML = t`
    <div class="header"><div><h1>Système</h1><p class="subtitle">${escapeHtml(item.name)} · ${escapeHtml(item.os)}</p></div>
      <div class="actions"><a class="btn" href="#/sauvegardes">Sauvegardes</a><button class="btn btn-danger" id="reboot">Redémarrer le serveur</button></div></div>
    ${item.restart_required ? `<div class="banner"><span>${item.restart && item.restart.mode === "manuel" ? t("Une mise à jour attend un redémarrage. Fais-le quand tu es devant le serveur, avec le bouton : si la machine bloque au démarrage, tu pourras agir.") : t("Une mise à jour attend un redémarrage. Il se fera seul à 4 h, ou maintenant avec le bouton.")}</span></div>` : ""}
    <div class="grid g4" id="system-measures"><div class="skeleton" style="height:96px"></div></div>
    <div class="grid g2">
      <section class="card pad"><dl class="keys">
        <dt>Allumé depuis</dt><dd>${formatDuration(item.duration)}</dd>
        <dt>Mises à jour auto</dt><dd>${item.last_auto_update ? t("Dernier passage le ") + escapeHtml(item.last_auto_update.replace(" ", " à ")) : t("Pas encore de passage")}</dd>
        <dt>Système</dt><dd>${escapeHtml(item.os)}</dd>
        <dt>Noyau</dt><dd>${escapeHtml(item.kernel)}</dd>
        <dt>Appli Jabba</dt><dd>version ${escapeHtml(item.app_version)}</dd>
        <dt>Courant</dt><dd>${powerText(item.power)}</dd>
        ${item.power && item.power.battery != null ? t`<dt>Consommation</dt><dd>${consumptionText(item.power, item.consumption)}</dd>` : ""}
      </dl></section>
      <section class="card pad" id="update"><h2>Appli Jabba</h2><div class="skeleton" style="margin-top:10px"></div></section>
      <section class="card pad" id="energy"><h2>Énergie</h2><div class="skeleton" style="margin-top:10px"></div></section>
      <section class="card pad"><div class="card-header"><h2>Journal</h2><a class="btn btn-small" href="#/journal">Tout voir</a></div>
        <div class="log" id="short-log"><div class="skeleton"></div></div></section>
      <section class="card pad"><h2>Appareils Tailscale</h2>
        <div style="margin-top:10px">${
          item.devices
            .map(
              (
                item,
              ) => `<div class="device"><span>${escapeHtml(item.name)} <span class="note">· ${escapeHtml(item.os)}</span></span>
          <span class="badge ${item.online ? "p-ok" : "p-grey"}">${item.online ? t("En ligne") : t("Hors ligne")}</span></div>`,
            )
            .join("") || t('<p class="note">Aucun autre appareil.</p>')
        }</div>
      </section>
    </div>`;
  appUpdateCard().catch((entry) => {
    const element = $("#update");
    if (element) element.innerHTML = t`<h2>Appli Jabba</h2><p class="note">${escapeHtml(entry.message)}</p>`;
  });
  energyCard().catch(() => $("#energy") && $("#energy").remove());
  loadMeasures().catch(() => $("#system-measures")?.remove());
  api("/api/log?n=8")
    .then((events) => {
      const element = $("#short-log");
      if (element)
        element.innerHTML = events.map(activityLine).join("") || t('<p class="note">Rien pour l\'instant.</p>');
    })
    .catch(() => {});
  $("#reboot").onclick = async () => {
    if (
      !(await confirmAction({
        title: t("Redémarrer le serveur ?"),
        text: t("Tous les outils seront coupés environ 1 minute."),
        confirmLabel: t("Redémarrer"),
        danger: true,
      }))
    )
      return;
    try {
      await api("/api/system/restart", { method: "POST" });
      toast(t("Le serveur redémarre. Recharge la page dans une minute."));
    } catch (error) {
      toast(error.message, true);
    }
  };
};

// « Plus » (téléphone) : tes outils, puis la partie Serveur, puis le reste ; comme les réglages d'un téléphone.
const plusRow = (href, iconName, label, id = "") =>
  `<a href="${href}"${id ? ` id="${id}"` : ""}>${icon(iconName || "dots")}<span>${escapeHtml(label)}</span>${icon("chevron-right", 18)}</a>`;

/** Les mesures du moment : processeur, mémoire, température, disque de données (venues de l'accueil). */
async function loadMeasures() {
  const data = await api("/api/status");
  const place = $("#system-measures");
  if (!place) return;
  const heat =
    data.temperature == null
      ? ""
      : data.temperature < 70
        ? t("Normale")
        : data.temperature < 85
          ? t("Chaude")
          : t("Trop chaude");
  place.innerHTML = t`
    <div class="card pad measure" data-card="processeur"><div class="label">Processeur</div><div class="val">${data.cpu} %</div><div class="gauge"><span style="width:${data.cpu}%"></span></div></div>
    <div class="card pad measure" data-card="memoire"><div class="label">Mémoire</div><div class="val">${formatBytes(data.memory.used)}</div><div class="detail">sur ${formatBytes(data.memory.total)}</div></div>
    <div class="card pad measure" data-card="temperature"><div class="label">Température</div><div class="val">${data.temperature ?? "—"} °C</div><div class="detail">${heat}</div></div>
    <div class="card pad measure" data-card="donnees"><div class="label">Disque de données</div><div class="val">${formatPercent(data.data)} %</div><div class="detail">${formatBytes(data.data?.used)} sur ${formatBytes(data.data?.total)}</div><div class="gauge"><span style="width:${formatPercent(data.data)}%"></span></div></div>`;
}

pages.plus = async () => {
  const tools = (state.me?.tools || []).map((tool) => plusRow(tool.page, toolIconName(tool.id), tool.name)).join("");
  content.innerHTML = t`<div class="header"><div><h1>Plus</h1>${serverSwitchButtonHtml()}</div></div>
    <button class="palette-open" type="button" data-palette>${icon("search", 20)}<span>Chercher partout…</span></button>
    ${tools ? `<section class="card shortcut-list"><h2 class="list-title">${t("Mes outils")}</h2>${tools}</section>` : ""}
    <section class="card shortcut-list"><h2 class="list-title">Serveur</h2>
      ${plusRow("#/outils", "tools", t("Établi"))}${plusRow("#/disques", "database", t("Disques"))}
      ${plusRow("#/nuage", "users", t("Comptes"))}${plusRow("#/invites", "wifi", t("Invités"))}
      ${plusRow("#/systeme", "server", t("Système"))}${plusRow("#/reglages", "settings", t("Réglages"))}
    </section>
    <section class="card shortcut-list">
      ${plusRow("#/favoris", "star", t("Favoris"))}${plusRow("#/corbeille", "trash", t("Corbeille"))}
      ${plusRow("#/aide", "book", t("Guide"))}${plusRow("#", "logout", t("Se déconnecter"), "sign-out-mobile")}
    </section><p class="note" id="who-mobile"></p>`;
  if (state.me && state.me.admin)
    $("#who-mobile").textContent =
      t`Connecté en ${state.me.admin.rank === "super" ? t("super admin") : "admin"} : ${state.me.admin.username} · version ${state.me.version}`;
  renderServerSwitcher(); // le bouton du serveur, en haut de Plus (téléphone)
  $("#sign-out-mobile").onclick = (event) => {
    event.preventDefault();
    logOut();
  };
};

// Redémarrage après une mise à jour du système : seul à 4 h, ou à la main (machine capricieuse au démarrage).
// Ligne « Courant » : secteur ou batterie, et la batterie du portable ou de l'onduleur.
function powerText(power) {
  if (!power || power.mains == null) return t("Pas encore mesuré");
  const onUps = power.source === "ups";
  const where = power.mains
    ? t("Sur secteur")
    : onUps
      ? t`<strong style="color:var(--rouge)">Sur l'onduleur</strong>`
      : t`<strong style="color:var(--rouge)">Sur batterie</strong>`;
  if (power.battery == null) return where;
  return where + (onUps ? t` · onduleur ${power.battery} %` : t` · batterie ${power.battery} %`);
}

// Ligne « Consommation » : l'onduleur la mesure tout le temps ; la batterie du portable, seulement sur batterie.
function consumptionText(power, consumption) {
  const onUps = power.source === "ups";
  if (!consumption || !consumption.latest)
    return onUps
      ? t`<span class="note">Pas encore mesurée.</span>`
      : t`<span class="note">Se mesure sur batterie : débranche le chargeur 2 minutes pour la voir.</span>`;
  const when =
    onUps || !power.mains
      ? t("en ce moment")
      : t("dernière mesure sur batterie, ") + escapeHtml(timeAgo(consumption.latest.t));
  const lowest = consumption.idle
    ? t`<br><span class="note">Au plus bas : ${String(consumption.idle.w).replace(".", ",")} W, au repos</span>`
    : "";
  const box = onUps
    ? t`<br><span class="note">Mesurée par l'onduleur : tout ce qui y est branché (la box aussi).</span>`
    : "";
  return `${String(consumption.latest.w).replace(".", ",")} W <span class="note">(${when})</span>${lowest}${box}`;
}

// Carte « Énergie » : ce que consomme le processeur en ce moment, et les économies en place.
async function energyCard() {
  const data = await api("/api/system/energy");
  const element = $("#energy");
  if (!element) return;
  const watts =
    data.cpu_watts == null
      ? t`<span class="note">Ce processeur ne la donne pas.</span>`
      : `${String(data.cpu_watts).replace(".", ",")} W <span class="note">${t("(en ce moment, le processeur seul)")}</span>`;
  element.innerHTML = t`<h2>Énergie</h2>
    <dl class="keys" style="margin-top:8px"><dt>Processeur</dt><dd>${watts}</dd></dl>
    <p style="margin:12px 0 4px"><strong>Économies en place</strong></p>
    ${data.savings.length ? `<ul class="energy-list">${data.savings.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>` : t`<p class="note">Pas encore appliquées : elles le seront dans la minute qui suit le démarrage de Jabba.</p>`}
    <p class="note">Les tâches gourmandes attendent les <a href="#/reglages?r=serveur">heures de travail</a>.</p>`;
}

// ------------------------------------------------------------ mise à jour de l'appli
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

async function appUpdateCard(check = false) {
  const element = $("#update");
  if (!element) return;
  const data = await api("/api/app/update" + (check ? "?check=1" : ""));
  let body;
  if (!data.repository)
    body = t`<p class="note">Pas encore reliée à GitHub : les mises à jour se feront ici en un clic une fois le dépôt réglé.</p>`;
  else if (!data.ready)
    body = t`<p class="note">Le dépôt est réglé (${escapeHtml(data.repository)}), mais le dossier de l'appli sur le serveur n'est pas encore relié à GitHub.</p>`;
  else if (data.available)
    body = t`<div class="banner" style="margin-bottom:10px"><span><strong>Version ${escapeHtml(data.latest.version)} disponible</strong> (tu as la ${escapeHtml(data.current)}).</span></div>
      ${data.latest.notes ? `<pre class="release-notes">${escapeHtml(data.latest.notes.replace(/^#+ /gm, ""))}</pre>` : ""}
      <div class="actions"><button class="btn btn-primary" id="install">Installer la ${escapeHtml(data.latest.version)}</button></div>`;
  else
    body = t`<p class="note" style="margin-bottom:10px">À jour : version ${escapeHtml(data.current)}${data.latest ? "" : t(" (GitHub n'a pas répondu)")}.</p><div class="actions"><button class="btn" id="check">Vérifier maintenant</button></div>`;
  element.innerHTML = t`<h2>Appli Jabba</h2><div style="margin-top:8px">${body}</div>
    <details class="history"><summary>Historique des versions</summary><div id="versions"><div class="skeleton"></div></div></details>`;
  const details = element.querySelector(".history");
  details.addEventListener("toggle", async () => {
    if (!details.open || details.dataset.charge) return;
    details.dataset.charge = "1";
    try {
      const versions = await api("/api/app/versions");
      $("#versions").innerHTML =
        versions
          .map(
            (item) => t`<div class="version">
        <div class="version-header"><strong>Version ${escapeHtml(item.version)}</strong>${item.version === data.current ? t(' <span class="badge p-ok">Installée</span>') : ""}<span class="note">${escapeHtml(new Date(item.date + "T12:00:00").toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }))}</span></div>
        ${changesHtml(item.changes)}</div>`,
          )
          .join("") || t('<p class="note">Pas d\'historique.</p>');
    } catch (error) {
      $("#versions").innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
    }
  });
  const button = $("#check");
  const installButton = $("#install");
  if (button)
    button.onclick = () => {
      button.disabled = true;
      appUpdateCard(true).catch((entry) => toast(entry.message, true));
    };
  if (installButton)
    installButton.onclick = async () => {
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
        const start = Date.now();
        element.innerHTML = t`<h2>Appli Jabba</h2>
        <p style="margin:8px 0 6px"><strong>Installation de la ${escapeHtml(data.latest.version)}</strong></p>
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
            if (result.version === data.latest.version) {
              render(t("Installée ! Rechargement…"), 100);
              percent = 100;
              element.querySelector(".update-bar span").style.width = "100%";
              setTimeout(() => location.reload(), 800);
              return;
            }
            const info = await api("/api/app/update/status");
            if (info.status === "failed") {
              element.innerHTML = t`<h2>Appli Jabba</h2>
              <div class="error" style="margin-top:8px"><strong>La version ${escapeHtml(info.version)} ne s'est pas installée.</strong> Ta version actuelle continue de fonctionner normalement.</div>
              ${info.detail && info.detail.length ? `<pre class="release-notes">${escapeHtml(info.detail.join("\n"))}</pre>` : ""}
              <div class="actions"><button class="btn btn-primary" id="retry-update">Réessayer</button></div>`;
              $("#retry-update").onclick = () => appUpdateCard(true).catch((error) => toast(error.message, true));
              return;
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
        toast(t("L'installation prend plus de temps que prévu. Recharge la page dans quelques minutes."), true);
      } catch (error) {
        toast(error.message, true);
      }
    };
}
