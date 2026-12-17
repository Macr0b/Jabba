// Écran Tâches : ce qui revient à la maison et à l'atelier, partagé entre les comptes.
// Inspiré de Tody : une jauge par tâche qui se remplit du vert au rouge selon le besoin réel, les tâches
// rangées par pièce, une pause pour les tâches de saison, « Fait » d'un toucher et qui a fait quoi.
// Et de Grocy : « après la dernière fois » ou à date fixe, et le tour de rôle entre plusieurs comptes.
// Outil de l'appli, à activer dans l'Établi. Données sur le serveur (services/chores.py).
//
// Sommaire :
//   partagé : pages.taches (écran)
//   interne : STATUS, view, whenText, peopleText, taskHtml, formHtml, filtersHtml, statsHtml, pageHtml,
//             readForm, bind, bindTasks, applyFilter
import { confirmAction, toast } from "../components/dialogs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDay } from "../core/format.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";

const STATUS = { late: "p-red", today: "p-warn", soon: "p-warn", ok: "p-ok", paused: "p-grey" };
// Ce que l'écran montre (gardé pendant la visite) : "" = tout, "mine" = à moi, sinon une pièce.
const view = { filter: "" };

function whenText(task) {
  if (task.paused) return t("En pause");
  if (task.status === "late")
    return task.late_days === 1 ? t("En retard d'un jour") : t`En retard de ${task.late_days} j`;
  if (task.status === "today") return t("Aujourd'hui");
  // Jours comptés en heure locale (la date UTC a un jour de retard entre minuit et 1 h ou 2 h).
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const days = Math.round((new Date(`${task.due}T00:00:00`) - today) / 86400000);
  return days === 1 ? t("Demain") : t`Dans ${days} j`;
}

function peopleText(task, people) {
  if (!task.people.length) return t("Quelqu'un");
  if (task.people.length === 1) return people[task.people[0]] || task.people[0];
  return t`Au tour de ${task.turn_name}`;
}

function taskHtml(task, data) {
  const fill = Math.min(100, Math.round(task.need * 100));
  const mine = !task.people.length || task.turn === data.me;
  const last = task.last ? t`Fait par ${task.last.name} le ${formatDay(task.last.date)}` : t("Jamais fait");
  return `<li class="chore${task.paused ? " paused" : ""}" data-chore="${escapeHtml(task.id)}" data-zone="${escapeHtml(task.zone)}" data-mine="${mine}">
      <div class="chore-main">
        <strong>${escapeHtml(task.name)}</strong>
        <span class="badge ${STATUS[task.status]}">${escapeHtml(whenText(task))}</span>
        <span class="chore-gauge ${STATUS[task.status]}" style="--fill:${fill}%" role="img" aria-label="${escapeHtml(t`Besoin : ${fill} %`)}"></span>
        <span class="note">${escapeHtml([task.zone, t`tous les ${task.every_days} j`, peopleText(task, data.people)].filter(Boolean).join(" · "))}</span>
        <span class="note">${escapeHtml(last)}</span>
      </div>
      <span class="actions">
        ${task.paused ? "" : `<button class="btn btn-primary chore-done" type="button" data-done="${escapeHtml(task.id)}">${t("Fait")}</button>`}
        ${task.can_undo ? `<button class="btn btn-small" type="button" data-undo="${escapeHtml(task.id)}" aria-label="${escapeHtml(t`Annuler le dernier « fait » de ${task.name}`)}">↶</button>` : ""}
        <button class="btn btn-small" type="button" data-edit="${escapeHtml(task.id)}" aria-label="${escapeHtml(t`Modifier ${task.name}`)}">•••</button></span>
      <div class="chore-edit" hidden></div></li>`;
}

/** Le formulaire d'une tâche (nouvelle, ou à modifier sur place). */
function formHtml(task, data) {
  const value = (key, fallback = "") => escapeHtml(String(task?.[key] ?? fallback));
  const people = Object.entries(data.people)
    .map(
      ([id, name]) =>
        `<label class="checkbox"><input type="checkbox" name="people" value="${escapeHtml(id)}"${task?.people.includes(id) ? " checked" : ""}> ${escapeHtml(name)}</label>`,
    )
    .join("");
  return t`<form class="workshop-form chore-form">
      <label class="field"><span>Tâche</span><input name="name" required maxlength="200" value="${value("name")}" placeholder="Arroser les plantes"></label>
      <label class="field"><span>Pièce</span><input name="zone" list="chore-zones" maxlength="80" value="${value("zone")}" placeholder="Cuisine, Atelier…"></label>
      <label class="field"><span>Tous les (jours)</span><input name="every_days" type="number" min="1" max="3650" required value="${value("every_days", 7)}"></label>
      <label class="field"><span>Revient</span><select name="mode">
        <option value="after"${task?.mode === "fixed" ? "" : " selected"}>N jours après la dernière fois</option>
        <option value="fixed"${task?.mode === "fixed" ? " selected" : ""}>À date fixe</option></select></label>
      <label class="field"><span>Prochaine fois</span><input name="due" type="date" value="${value("due")}"></label>
      <label class="field"><span>Note</span><input name="note" maxlength="1000" value="${value("note")}"></label>
      <fieldset class="large"><legend>Pour qui (aucun : quelqu'un ; plusieurs : à tour de rôle)</legend>${people}</fieldset>
      <label class="checkbox large"><input type="checkbox" name="paused"${task?.paused ? " checked" : ""}> En pause (tâche de saison)</label>
      <div class="actions"><button class="btn btn-primary" type="submit">${task ? t("Enregistrer") : t("Ajouter")}</button>
        ${task ? t`<button class="btn" type="button" data-remove="${escapeHtml(task.id)}">Supprimer</button>` : ""}</div>
    </form>`;
}

function filtersHtml(data) {
  const chip = (key, label) =>
    `<button class="stock-chip cat-grey" type="button" data-filter="${escapeHtml(key)}" aria-pressed="${view.filter === key}">${escapeHtml(label)}</button>`;
  const zones = [...new Set(data.tasks.map((task) => task.zone).filter(Boolean))];
  return `<div class="stock-chips">${chip("", t("Tout"))}${chip("mine", t("À moi"))}${zones.map((zone) => chip(zone, zone)).join("")}</div>`;
}

function statsHtml(stats) {
  if (!stats.length) return "";
  return t`<section class="card pad"><h2>Ces 30 derniers jours</h2><p>${stats
    .map((row) => `<strong>${escapeHtml(row.name)}</strong> ${row.count}`)
    .join(" · ")}</p></section>`;
}

function pageHtml(data) {
  const counter = (key, label) =>
    `<div class="tool-counter ${STATUS[key]}"><strong>${data.counts[key]}</strong><span>${escapeHtml(label)}</span></div>`;
  const zones = `<datalist id="chore-zones">${data.zones.map((zone) => `<option value="${escapeHtml(zone)}">`).join("")}</datalist>`;
  const body = data.tasks.length
    ? `${filtersHtml(data)}<section class="card pad"><ul class="chore-list">${data.tasks.map((task) => taskHtml(task, data)).join("")}</ul></section>${statsHtml(data.stats)}`
    : t`<section class="card pad"><p>Pas encore de tâche.</p><p class="note">Commence avec une liste type (cuisine, salle de bain, salon, extérieur, atelier), à modifier ensuite, ou ajoute les tiennes.</p>
        <button class="btn" type="button" id="chore-starter">Commencer avec une liste type</button></section>`;
  return t`<div class="header" id="chores-page"><div><h1>Tâches</h1><p class="subtitle">Ce qui revient à la maison et à l'atelier. La jauge se remplit jusqu'au jour prévu ; « Fait » la vide.</p></div>
      <div class="actions"><button class="btn btn-primary" type="button" id="new-chore">Ajouter une tâche</button></div></div>
    ${data.tasks.length ? `<div class="tool-counters">${counter("late", t("En retard"))}${counter("today", t("Aujourd'hui"))}${counter("soon", t("Bientôt"))}</div>` : ""}
    <div class="card pad" id="chore-new" hidden>${formHtml(null, data)}</div>
    ${zones}${body}`;
}

function readForm(form) {
  const fields = Object.fromEntries(new FormData(form));
  fields.people = [...form.querySelectorAll("[name=people]:checked")].map((box) => box.value);
  fields.paused = form.querySelector("[name=paused]").checked;
  return fields;
}

/** « À moi » ou une pièce : les autres lignes se cachent. */
function applyFilter() {
  content
    .querySelectorAll("[data-filter]")
    .forEach((chip) => chip.setAttribute("aria-pressed", chip.dataset.filter === view.filter));
  content.querySelectorAll("[data-chore]").forEach((row) => {
    row.hidden =
      (view.filter === "mine" && row.dataset.mine !== "true") ||
      (Boolean(view.filter) && view.filter !== "mine" && row.dataset.zone !== view.filter);
  });
}

function bindTasks(data, send) {
  content.querySelectorAll("[data-done]").forEach((button) => {
    button.onclick = () => send(`/api/chores/${button.dataset.done}/done`, { method: "POST" }, t("Fait !"));
  });
  content.querySelectorAll("[data-undo]").forEach((button) => {
    button.onclick = () => send(`/api/chores/${button.dataset.undo}/undo`, { method: "POST" }, t("Annulé"));
  });
  content.querySelectorAll("[data-edit]").forEach((button) => {
    button.onclick = () => {
      const box = content.querySelector(`[data-chore="${button.dataset.edit}"] .chore-edit`);
      box.hidden = !box.hidden;
      if (box.hidden) return;
      const task = data.tasks.find((entry) => entry.id === button.dataset.edit);
      box.innerHTML = formHtml(task, data);
      const form = box.querySelector("form");
      form.onsubmit = (event) => {
        event.preventDefault();
        send(`/api/chores/${task.id}`, { method: "PATCH", json: readForm(form) }, t("Enregistré"));
      };
      form.querySelector("[data-remove]").onclick = async () => {
        const ok = await confirmAction({
          title: t`Supprimer ${task.name} ?`,
          confirmLabel: t("Supprimer"),
          danger: true,
        });
        if (ok) send(`/api/chores/${task.id}`, { method: "DELETE" });
      };
    };
  });
}

function bind(data) {
  const refresh = () => pages.taches().catch(showError);
  const send = async (url, options, message) => {
    try {
      await api(url, options);
      if (message) toast(message);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  $("#new-chore").onclick = () => {
    $("#chore-new").hidden = !$("#chore-new").hidden;
    if (!$("#chore-new").hidden) $("#chore-new input[name=name]").focus();
  };
  $("#chore-new form").onsubmit = (event) => {
    event.preventDefault();
    send("/api/chores", { method: "POST", json: readForm(event.target) }, t("Tâche ajoutée"));
  };
  const starter = $("#chore-starter");
  if (starter) starter.onclick = () => send("/api/chores/starter", { method: "POST" }, t("Liste type ajoutée"));
  content.querySelectorAll("[data-filter]").forEach((chip) => {
    chip.onclick = () => {
      view.filter = chip.dataset.filter;
      applyFilter();
    };
  });
  bindTasks(data, send);
  applyFilter();
}

pages.taches = async () => {
  if (!$("#chores-page")) content.innerHTML = t`<div class="header"><div><h1>Tâches</h1></div></div>${loadingHtml()}`;
  const data = await api("/api/chores");
  content.innerHTML = pageHtml(data);
  bind(data);
};
