// Écran Veille des pages : être prévenu quand une page web change, ou quand un site ne répond plus.
// Inspiré des outils de veille web, dont changedetection.io (une adresse, un morceau de la page si on veut, ce qui a été
// ajouté en vert et retiré en rouge, des mots qui déclenchent l'alerte) et d'Uptime Kuma (une barre de
// petites mesures vertes ou rouges, le temps de réponse, la disponibilité sur 24 h).
// Outil de l'appli, à activer dans l'Établi. Serveur : services/page_watch.py.
//
// Sommaire :
//   partagé : pages.veille (écran ; ?page=… : une page et tout ce qui a changé)
//   interne : EVERY_NAMES, RHYTHM, statusHtml, barsHtml, cardHtml, formHtml, versionHtml, changeHtml, listHtml,
//             detailHtml, readForm, bindForm, bindCards, bindVersions, bindImport, showList, showDetail
import { confirmAction, toast } from "../components/dialogs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { timeAgo } from "../core/format.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";

const EVERY_NAMES = {
  5: t("5 minutes"),
  15: t("15 minutes"),
  60: t("1 heure"),
  360: t("6 heures"),
  1440: t("1 jour"),
};
// « toutes les heures », pas « toutes les 1 heure ».
const RHYTHM = {
  5: t("toutes les 5 minutes"),
  15: t("toutes les 15 minutes"),
  60: t("toutes les heures"),
  360: t("toutes les 6 heures"),
  1440: t("tous les jours"),
};

function statusHtml(page) {
  if (page.paused) return `<span class="badge p-grey">${escapeHtml(t("En pause"))}</span>`;
  if (!page.checked) return `<span class="badge p-blue">${escapeHtml(t("Première lecture…"))}</span>`;
  if (page.mode === "online") {
    if (page.up === false)
      return `<span class="badge p-red">${escapeHtml(t`Ne répond plus depuis ${timeAgo(page.since)}`)}</span>`;
    const facts = [
      page.ms != null && `${page.ms} ms`,
      page.uptime != null && t`${String(page.uptime).replace(".", ",")} % sur 24 h`,
    ];
    return `<span class="badge p-ok">${escapeHtml([t("En ligne"), ...facts.filter(Boolean)].join(" · "))}</span>`;
  }
  if (page.error) return `<span class="badge p-red">${escapeHtml(t`Illisible : ${page.error}`)}</span>`;
  return page.last_change
    ? `<span class="badge p-warn">${escapeHtml(t`Changé : ${timeAgo(page.last_change)}`)}</span>`
    : `<span class="badge p-ok">${escapeHtml(t("Pas de changement"))}</span>`;
}

/** Les dernières mesures, comme Uptime Kuma : une barre par mesure, verte (a répondu) ou rouge. */
function barsHtml(page) {
  const points = (page.history || []).slice(-48);
  if (!points.length) return "";
  const bars = points
    .map(([at, ms]) => {
      const when = new Date(at * 1000).toLocaleString("fr-FR", {
        hour: "2-digit",
        minute: "2-digit",
        day: "numeric",
        month: "short",
      });
      return `<i class="${ms == null ? "down" : "up"}" title="${escapeHtml(ms == null ? t`${when} : pas de réponse` : `${when} : ${ms} ms`)}"></i>`;
    })
    .join("");
  return `<div class="watch-bars" role="img" aria-label="${escapeHtml(t`Disponibilité sur 24 h : ${String(page.uptime ?? "—").replace(".", ",")} %`)}">${bars}</div>`;
}

/** `detail` : sur la fiche, le nom et l'état sont déjà en titre ; la carte ne garde que le reste. */
function cardHtml(page, detail = false) {
  let host = page.url;
  try {
    host = new URL(page.url).host;
  } catch {
    // adresse gardée telle quelle
  }
  const what =
    page.mode === "online" ? t("Répond-il ?") : page.selector ? t`Morceau : ${page.selector}` : t("Toute la page");
  return `<article class="card pad watch-card${page.paused ? " paused" : ""}" data-watch="${escapeHtml(page.id)}">
      ${
        detail
          ? `<p class="note">${escapeHtml(`${host} · ${what} · ${RHYTHM[page.every]}`)}</p>`
          : `<div class="watch-head"><a class="watch-name" href="#/veille?page=${encodeURIComponent(page.id)}"><strong>${escapeHtml(page.name)}</strong>
        <span class="note">${escapeHtml(`${host} · ${what} · ${RHYTHM[page.every]}`)}</span></a>${statusHtml(page)}</div>`
      }
      ${page.mode === "online" ? barsHtml(page) : ""}
      <div class="actions">
        <button class="btn btn-small" type="button" data-check>${escapeHtml(t("Vérifier maintenant"))}</button>
        <button class="btn btn-small" type="button" data-pause>${escapeHtml(page.paused ? t("Reprendre") : t("Pause"))}</button>
        <a class="btn btn-small" href="${escapeHtml(page.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t("Ouvrir la page ↗"))}</a>
        <button class="btn btn-small" type="button" data-remove aria-label="${escapeHtml(t`Supprimer ${page.name}`)}">${escapeHtml(t("Supprimer"))}</button></div>
    </article>`;
}

function formHtml(page, every) {
  const value = (key) => escapeHtml(page?.[key] || "");
  const mode = page?.mode || "changes";
  const options = every
    .map(
      (minutes) =>
        `<option value="${minutes}"${minutes === (page?.every || 60) ? " selected" : ""}>${escapeHtml(EVERY_NAMES[minutes])}</option>`,
    )
    .join("");
  return t`<form class="workshop-form watch-form" data-watch-form="${page?.id || ""}">
      <label class="field large"><span>Adresse de la page</span><input name="url" type="url" required inputmode="url" placeholder="https://…" value="${value("url")}"></label>
      <label class="field"><span>Nom (facultatif)</span><input name="name" maxlength="80" placeholder="Annonce établi, notice d'une machine…" value="${value("name")}"></label>
      <label class="field"><span>Que surveiller</span><select name="mode">
        <option value="changes"${mode === "changes" ? " selected" : ""}>Ce qui change sur la page</option>
        <option value="online"${mode === "online" ? " selected" : ""}>Si le site répond</option></select></label>
      <label class="field"><span>Tous les combien</span><select name="every">${options}</select></label>
      <details class="large"><summary>Plus de réglages</summary>
        <label class="field large"><span>Seulement ce morceau de la page (balise, .classe ou #identifiant)</span><input name="selector" placeholder="main, .prix, #annonce" value="${value("selector")}"></label>
        <label class="field large"><span>Prévenir seulement si l'un de ces mots apparaît</span><input name="keywords" placeholder="en stock, promo, nouvelle version" value="${value("keywords")}"></label>
        <label class="field large"><span>Lignes à ignorer (si elles contiennent…)</span><input name="ignore" placeholder="visiteurs, mis à jour le" value="${value("ignore")}"></label>
      </details>
      <div class="actions"><button class="btn btn-primary" type="submit">${page ? t("Enregistrer") : t("Surveiller cette page")}</button></div></form>`;
}

function versionHtml(at, label) {
  return `<details class="watch-version" data-version="${at}"><summary>${escapeHtml(label)}</summary><pre class="paper-text"></pre></details>`;
}

function changeHtml(change) {
  const lines = (list, kind, sign) =>
    list.map((line) => `<li class="${kind}"><span aria-hidden="true">${sign}</span> ${escapeHtml(line)}</li>`).join("");
  const quiet = change.alert
    ? ""
    : ` <span class="note">${escapeHtml(t("(sans alerte : aucun des mots voulus)"))}</span>`;
  return `<section class="card pad"><h2>${escapeHtml(timeAgo(change.at))}${quiet}</h2>
      <ul class="watch-diff" aria-label="${escapeHtml(t("Lignes ajoutées et retirées"))}">${lines(change.added, "added", "+")}${lines(change.removed, "removed", "−")}</ul>
      ${versionHtml(change.at, t("Toute la page à ce moment-là"))}</section>`;
}

function listHtml(data) {
  const cards = data.pages.map(cardHtml).join("");
  const empty = t`<p class="note">Rien de surveillé pour l'instant : une annonce, la page des nouveautés d'un logiciel, la notice d'une machine…</p>`;
  return t`<div class="header" id="watch-page"><div><h1>Veille des pages</h1><p class="subtitle">Colle une adresse : Jabba relit la page et te prévient quand elle change, ou quand le site ne répond plus.</p></div>
      ${data.pages.length ? t`<div class="actions"><button class="btn btn-primary" type="button" id="watch-new">Ajouter une page</button></div>` : ""}</div>
    <section class="card pad" id="watch-add" ${data.pages.length ? "hidden" : ""}>${formHtml(null, data.every)}</section>
    <div class="watch-list">${cards || empty}</div>
    <details class="card pad"><summary>Exporter ou importer la liste</summary>
      <p class="note">L'export garde toutes tes pages et leurs réglages (.json). L'import reprend un export, ou un simple fichier texte avec une adresse par ligne (une liste venue d'un autre outil de veille, par exemple) ; une page déjà surveillée est passée.</p>
      <div class="actions"><a class="btn" href="/api/page-watch/export" download>Exporter la liste</a>
        <label class="btn">Importer un fichier<input type="file" id="watch-import" accept=".json,.txt,application/json,text/plain" hidden></label></div></details>`;
}

function detailHtml(page, every) {
  const changes =
    page.mode === "changes"
      ? page.changes.map(changeHtml).join("") ||
        t`<p class="note">Pas encore de changement : Jabba garde la page telle qu'elle était à la première lecture, et te montre ici ce qui bouge.</p>`
      : "";
  return `<a hidden data-parent href="#/veille">${escapeHtml(t("Veille des pages"))}</a>
    <div class="header" id="watch-detail"><div><h1>${escapeHtml(page.name)}</h1><p class="subtitle">${statusHtml(page)}</p></div></div>
    ${cardHtml(page, true)}${changes}
    ${page.first_at ? `<section class="card pad">${versionHtml(page.first_at, t`La page à la première lecture (${timeAgo(page.first_at)})`)}</section>` : ""}
    <section class="card pad"><h2>${escapeHtml(t("Réglages"))}</h2>${formHtml(page, every)}</section>`;
}

function readForm(form) {
  return Object.fromEntries(new FormData(form));
}

function bindForm(refresh) {
  content.querySelectorAll("[data-watch-form]").forEach((form) => {
    form.onsubmit = async (event) => {
      event.preventDefault();
      const id = form.dataset.watchForm;
      const button = form.querySelector("[type=submit]");
      button.disabled = true;
      try {
        await api(id ? `/api/page-watch/${id}` : "/api/page-watch", {
          method: id ? "PATCH" : "POST",
          json: readForm(form),
        });
        toast(id ? t("Enregistré") : t("Page surveillée"));
        refresh();
      } catch (error) {
        toast(error.message, true);
        button.disabled = false;
      }
    };
  });
}

function bindCards(data, refresh) {
  const send = (url, options) => api(url, options).then(refresh, (error) => toast(error.message, true));
  content.querySelectorAll("[data-watch]").forEach((card) => {
    const page = data.pages.find((entry) => entry.id === card.dataset.watch);
    const url = `/api/page-watch/${encodeURIComponent(page.id)}`;
    card.querySelector("[data-check]").onclick = (event) => {
      event.target.disabled = true;
      send(url + "/check", { method: "POST" });
    };
    card.querySelector("[data-pause]").onclick = () => send(url, { method: "PATCH", json: { paused: !page.paused } });
    card.querySelector("[data-remove]").onclick = async () => {
      const ok = await confirmAction({
        title: t`Ne plus surveiller ${page.name} ?`,
        confirmLabel: t("Supprimer"),
        danger: true,
      });
      if (ok)
        api(url, { method: "DELETE" }).then(
          () => (location.hash = "#/veille"),
          (error) => toast(error.message, true),
        );
    };
  });
}

function bindVersions(id) {
  content.querySelectorAll("[data-version]").forEach((box) => {
    box.ontoggle = async () => {
      const pre = box.querySelector("pre");
      if (!box.open || pre.textContent) return;
      try {
        const answer = await api(`/api/page-watch/${encodeURIComponent(id)}/version?at=${box.dataset.version}`);
        pre.textContent = answer.lines.join("\n") || t("(page vide)");
      } catch (error) {
        pre.textContent = error.message;
      }
    };
  });
}

function bindImport(refresh) {
  const input = $("#watch-import");
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) return;
    const text = await file.text();
    let json = { text };
    try {
      if (file.name.toLowerCase().endsWith(".json")) json = JSON.parse(text);
    } catch {
      json = { text };
    }
    try {
      const answer = await api("/api/page-watch/import", { method: "POST", json });
      const refused = answer.refused.length ? t` ; refusées : ${answer.refused.join(" ; ")}` : "";
      toast(t`${answer.added} page(s) ajoutée(s), ${answer.skipped} déjà là` + refused, answer.refused.length > 0);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
}

async function showList() {
  const refresh = () => showList().catch(showError);
  const data = await api("/api/page-watch");
  content.innerHTML = listHtml(data);
  const addButton = $("#watch-new");
  if (addButton)
    addButton.onclick = () => {
      const box = $("#watch-add");
      box.hidden = !box.hidden;
      if (!box.hidden) box.querySelector("input[name=url]").focus();
    };
  bindForm(refresh);
  bindCards(data, refresh);
  bindImport(refresh);
}

async function showDetail(id) {
  const refresh = () => showDetail(id).catch(showError);
  const data = await api("/api/page-watch");
  const page = data.pages.find((entry) => entry.id === id);
  if (!page) {
    location.hash = "#/veille";
    return;
  }
  content.innerHTML = detailHtml(page, data.every);
  bindVersions(id);
  bindForm(refresh);
  bindCards({ pages: [page] }, refresh);
}

pages.veille = async (params) => {
  if (!$("#watch-page") && !$("#watch-detail"))
    content.innerHTML = t`<div class="header"><div><h1>Veille des pages</h1></div></div>${loadingHtml()}`;
  return params && params.get("page") ? showDetail(params.get("page")) : showList();
};
