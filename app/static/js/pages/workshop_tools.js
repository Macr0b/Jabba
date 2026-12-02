// Mémoire d'atelier, onglet Mes outils (l'écran d'arrivée) : chaque outil et son état, d'un coup d'œil.
// En haut, un compteur par statut (prêts à servir, prêtés, à réparer, en entretien, hors service) qui
// filtre la liste ; dessous, une ligne par outil avec sa pastille, et sur la ligne : Prêter / Rendu et
// l'état. Les outils sont rangés par pôle, comme dans un fablab (Laser, CNC, Impression 3D, Couture… et
// les ateliers Bois, Métal, Électronique), avec une pastille par pôle pour n'en voir qu'un. Inspiré de Snipe-IT (un statut net par objet) et de ShareMyToolbox (prêter d'un geste).
// Données sur le serveur (services/workshop_tools.py).
//
// Sommaire :
//   partagé : showTools()
//   interne : BADGES, shown, countersHtml, polesHtml, toolHtml, lendFormHtml, groupsHtml, toolsHtml, applyFilters,
//             bindTools
import { toast } from "../components/dialogs.js";
import { workshopTabsHtml } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

const BADGES = { ready: "p-ok", loaned: "p-blue", repair: "p-red", maintenance: "p-warn", out: "p-grey" };
// Le statut et le pôle affichés (gardés pendant la visite) : "" = tous.
const shown = { status: "", pole: "" };

function countersHtml(data) {
  const counter = (status, label, count) =>
    `<button class="tool-counter ${status ? BADGES[status] : ""}" type="button" data-status="${status}" aria-pressed="${shown.status === status}">
      <strong>${count}</strong><span>${escapeHtml(label)}</span></button>`;
  const all = counter("", t("Tous"), data.tools.length);
  return `<div class="tool-counters">${all}${Object.entries(data.statuses)
    .map(([status, label]) => counter(status, t(label), data.counts[status]))
    .join("")}</div>`;
}

function lendFormHtml(tool) {
  return t`<form class="inline-form tool-lend" data-lend="${escapeHtml(tool.id)}" hidden>
      <label class="field"><span>À qui</span><input name="who" required maxlength="80" placeholder="Paul"></label>
      <label class="field"><span>Rappel au bout de (jours)</span><input name="remind_days" type="number" min="1" max="3650" value="30" required></label>
      <button class="btn btn-primary" type="submit">Prêter</button></form>`;
}

function toolHtml(tool, data) {
  const href = tool.kind === "machine" ? `#/atelier?machine=${tool.id}` : `#/atelier?article=${tool.id}`;
  const conditions = Object.entries(data.conditions)
    .map(
      ([value, label]) =>
        `<option value="${value}"${value === tool.condition ? " selected" : ""}>${escapeHtml(t(label))}</option>`,
    )
    .join("");
  const lend =
    tool.kind !== "item"
      ? ""
      : tool.loan
        ? `<button class="btn btn-small btn-primary" type="button" data-returned="${escapeHtml(tool.loan.id)}">${t("Rendu")}</button>`
        : tool.status === "ready"
          ? `<button class="btn btn-small" type="button" data-open-lend="${escapeHtml(tool.id)}">${t("Prêter")}</button>`
          : "";
  const where = [tool.kind === "machine" ? t("Machine") : tool.asset, tool.where].filter(Boolean).join(" · ");
  return `<li class="setting-row tool-row" data-tool-status="${tool.status}">
      <span><span class="badge ${BADGES[tool.status]}">${escapeHtml(t(data.statuses[tool.status]))}</span>
        <a class="link" href="${href}"><strong>${escapeHtml(tool.name)}</strong></a>
        ${tool.detail ? `<br><span class="note">${escapeHtml(tool.detail)}</span>` : ""}
        ${where ? `<br><span class="note">${escapeHtml(where)}</span>` : ""}</span>
      <span class="actions">${lend}
        <select class="btn btn-small" data-condition="${escapeHtml(tool.id)}" data-kind="${tool.kind}" aria-label="${escapeHtml(t`État de ${tool.name}`)}">${conditions}</select></span>
      ${tool.kind === "item" && !tool.loan ? lendFormHtml(tool) : ""}</li>`;
}

/** Une pastille par pôle qui a des outils, pour n'en voir qu'un. */
function polesHtml(data) {
  const used = data.poles.filter((pole) => data.tools.some((tool) => tool.pole === pole.id));
  if (!used.length) return "";
  const chip = (id, label, color) =>
    `<button class="stock-chip cat-${color}" type="button" data-pole="${escapeHtml(id)}" aria-pressed="${shown.pole === id}">${escapeHtml(label)}</button>`;
  return `<div class="stock-chips">${chip("", t("Tous les pôles"), "grey")}${used.map((pole) => chip(pole.id, pole.name, pole.color)).join("")}</div>`;
}

/** Un bloc par pôle (dans l'ordre des grandes catégories), puis « Sans pôle ». */
function groupsHtml(data) {
  return [...data.poles, { id: null, name: t("Sans pôle"), color: "grey" }]
    .map((pole) => ({ pole, tools: data.tools.filter((tool) => tool.pole === pole.id) }))
    .filter((group) => group.tools.length)
    .map(
      ({ pole, tools }) =>
        `<section class="card pad tool-group cat-${pole.color}" data-group="${escapeHtml(pole.id || "")}"><h2>${escapeHtml(pole.name)}</h2>
        <ul class="workshop-list tool-list">${tools.map((tool) => toolHtml(tool, data)).join("")}</ul></section>`,
    )
    .join("");
}

function toolsHtml(data, low) {
  const list = data.tools.length
    ? groupsHtml(data)
    : t`<p>Pas encore d'outil.</p><p class="note">Tes machines apparaissent ici d'office. Pour un article du stock (perceuse, scie…), coche « C'est un outil » sur sa fiche.</p>`;
  return t`<div class="header"><div><h1>Mémoire d'atelier</h1><p class="subtitle">Tes outils, leur état, et qui les a.</p></div></div>
    ${workshopTabsHtml("tools", low)}
    ${countersHtml(data)}${polesHtml(data)}
    ${data.tools.length ? list : `<section class="card pad">${list}</section>`}`;
}

/** Statut et pôle choisis : les lignes et les blocs qui n'y sont pas se cachent. */
function applyFilters() {
  const press = (selector, key, value) =>
    content
      .querySelectorAll(selector)
      .forEach((button) => button.setAttribute("aria-pressed", button.dataset[key] === value));
  press("[data-status]", "status", shown.status);
  press("[data-pole]", "pole", shown.pole);
  content.querySelectorAll("[data-group]").forEach((group) => {
    let visible = 0;
    group.querySelectorAll("[data-tool-status]").forEach((row) => {
      row.hidden = Boolean(shown.status) && row.dataset.toolStatus !== shown.status;
      visible += row.hidden ? 0 : 1;
    });
    group.hidden = !visible || (Boolean(shown.pole) && group.dataset.group !== shown.pole);
  });
}

function bindTools() {
  const refresh = () => showTools().catch(showError);
  const send = async (url, json, message) => {
    try {
      await api(url, { method: "POST", json });
      if (message) toast(message);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  content.querySelectorAll("[data-status]").forEach((button) => {
    button.onclick = () => {
      shown.status = button.dataset.status;
      applyFilters();
    };
  });
  content.querySelectorAll("[data-pole]").forEach((button) => {
    button.onclick = () => {
      shown.pole = button.dataset.pole;
      applyFilters();
    };
  });
  applyFilters();
  content.querySelectorAll("[data-condition]").forEach((select) => {
    select.onchange = () =>
      send(`/api/workshop/tools/${select.dataset.kind}/${encodeURIComponent(select.dataset.condition)}/condition`, {
        condition: select.value,
      });
  });
  content.querySelectorAll("[data-open-lend]").forEach((button) => {
    button.onclick = () => {
      const form = content.querySelector(`[data-lend="${button.dataset.openLend}"]`);
      form.hidden = !form.hidden;
      if (!form.hidden) form.querySelector("input").focus();
    };
  });
  content.querySelectorAll("[data-lend]").forEach((form) => {
    form.onsubmit = (event) => {
      event.preventDefault();
      const fields = Object.fromEntries(new FormData(form));
      send("/api/workshop/loans", { ...fields, item: form.dataset.lend }, t`Prêté à ${fields.who}`);
    };
  });
  content.querySelectorAll("[data-returned]").forEach((button) => {
    button.onclick = () =>
      send(`/api/workshop/loans/${encodeURIComponent(button.dataset.returned)}/returned`, {}, t("Rendu"));
  });
}

export async function showTools() {
  const [data, stock] = await Promise.all([api("/api/workshop/tools"), api("/api/workshop/stock")]);
  content.innerHTML = toolsHtml(data, stock.low);
  bindTools();
}
