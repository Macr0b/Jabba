// Écran Mémoire d'atelier : Mes outils à l'arrivée (pages/workshop_tools.js), les machines, puis le carnet d'une machine (réglages, rappels, journal,
// consommables, étiquette). Onglets Stock et Prêts : pages/workshop_stock.js, pages/workshop_loans.js ;
// fiche d'un article : pages/workshop_item.js ; page d'un emplacement : pages/workshop_place.js ;
// onglet Inventaire : pages/workshop_inventory.js.
// Outil de l'appli, à activer dans l'Établi. Les données vivent sur le serveur (services/workshop*.py).
//
// Sommaire :
//   partagé : pages.atelier (écran : Mes outils ; ?vue=machines, ?machine=…, ?vue=stock, ?article=…, ?lieu=…, ?vue=prets, ?vue=inventaire)
//   interne : poleOptions, listHtml, machineCardHtml, bindList, showMachine, remindersHtml, consumablesHtml, journalHtml,
//             entryHtml, entryFieldsHtml, entryEditHtml, bindMachine, removeMachine, bindReminders, bindJournal,
//             editEntry, today
import { confirmAction, toast } from "../components/dialogs.js";
import { pickFolder } from "../components/folder_picker.js";
import { printLabel, workshopTopHtml } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDay } from "../core/format.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";
import { showLoans } from "./workshop_loans.js";
import { showInventory } from "./workshop_inventory.js";
import { showItem } from "./workshop_item.js";
import { showPlace } from "./workshop_place.js";
import { showStock } from "./workshop_stock.js";
import { showTools } from "./workshop_tools.js";

const TYPE_LABELS = {
  intervention: t("Intervention"),
  breakdown: t("Panne"),
  maintenance: t("Entretien"),
  adjustment: t("Réglage"),
  note: t("Note"),
};
const TYPE_BADGES = {
  breakdown: "p-red",
  maintenance: "p-ok",
  intervention: "p-warn",
  adjustment: "p-grey",
  note: "p-grey",
};

const day = formatDay;
const today = () => new Date().toISOString().slice(0, 10);

pages.atelier = async (params) => {
  content.innerHTML = t`<div class="header"><div><h1>Atelier</h1></div></div>${loadingHtml()}`;
  if (params.get("machine")) return showMachine(params.get("machine"));
  if (params.get("article")) return showItem(params.get("article"));
  if (params.get("lieu")) return showPlace(params.get("lieu"));
  if (params.get("vue") === "stock") return showStock();
  if (params.get("vue") === "prets") return showLoans();
  if (params.get("vue") === "inventaire") return showInventory();
  if (params.get("vue") !== "machines") return showTools(); // l'arrivée : Mes outils
  const [data, stock] = await Promise.all([api("/api/workshop"), api("/api/workshop/stock")]);
  content.innerHTML = listHtml(data.machines, stock.low, stock.categories);
  bindList();
};

// ---------------------------------------------------------------- la liste des machines
function machineCardHtml(machine) {
  const last = machine.latest
    ? t`Dernière note : ${escapeHtml(day(machine.latest.date))} — ${escapeHtml(machine.latest.title)}`
    : t("Rien de noté pour l'instant");
  const details = [machine.model, machine.location].filter(Boolean).map(escapeHtml).join(" · ");
  return `<a class="card pad workshop-machine" href="#/atelier?machine=${encodeURIComponent(machine.id)}">
      <div class="top"><div><h2>${escapeHtml(machine.name)}</h2>${details ? `<div class="role">${details}</div>` : ""}</div>
      ${machine.reminders_due ? t`<span class="badge p-warn">${machine.reminders_due} entretien${machine.reminders_due > 1 ? "s" : ""} à faire</span>` : ""}</div>
      <p class="note">${last}</p>
    </a>`;
}

/** Les pôles (grandes catégories du stock : Laser, CNC, Bois…) pour ranger une machine. */
function poleOptions(categories, selected) {
  return categories
    .filter((entry) => entry.depth === 1)
    .map(
      (entry) =>
        `<option value="${escapeHtml(entry.id)}"${entry.id === selected ? " selected" : ""}>${escapeHtml(entry.name)}</option>`,
    )
    .join("");
}

function listHtml(machines, low, categories) {
  return t`${workshopTopHtml("machines", low, t("Le carnet de chaque machine : interventions, pannes, réglages et rappels d'entretien."), t`<button class="btn btn-primary" type="button" id="new-machine">Ajouter une machine</button>`)}
    <form class="card pad workshop-form" id="machine-form" hidden>
      <label class="field"><span>Nom</span><input name="name" required maxlength="80" placeholder="Découpe laser"></label>
      <label class="field"><span>Modèle</span><input name="model" maxlength="120" placeholder="Speedy 360"></label>
      <label class="field"><span>Pôle</span><select name="pole"><option value="">(aucun)</option>${poleOptions(categories, "")}</select></label>
      <label class="field"><span>Emplacement</span><input name="location" maxlength="80" placeholder="Fablab, atelier bois…"></label>
      <div class="actions"><button class="btn btn-primary" type="submit">Ajouter</button><button class="btn" type="button" id="cancel-machine">Annuler</button></div>
    </form>
    ${
      machines.length
        ? `<div class="grid g2">${machines.map(machineCardHtml).join("")}</div>`
        : t`<p class="note">Aucune machine pour l'instant : ajoute la première.</p>`
    }`;
}

function bindList() {
  const form = $("#machine-form");
  $("#new-machine").onclick = () => {
    form.hidden = false;
    form.elements.namedItem("name").focus();
  };
  $("#cancel-machine").onclick = () => (form.hidden = true);
  form.onsubmit = async (event) => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(form));
    try {
      const machine = await api("/api/workshop/machines", { method: "POST", json: fields });
      location.hash = "#/atelier?machine=" + encodeURIComponent(machine.id);
    } catch (error) {
      toast(error.message, true);
    }
  };
}

// ---------------------------------------------------------------- une machine
function remindersHtml(reminders) {
  const rows = reminders
    .map(
      (reminder) => `<li class="setting-row">
      <span><strong>${escapeHtml(reminder.title)}</strong><br><span class="note">${t`Tous les ${reminder.every_days} jours · prochain : ${escapeHtml(day(reminder.due_date))}`}</span></span>
      <span class="actions">${reminder.due ? t`<span class="badge p-warn">À faire</span>` : t`<span class="badge p-ok">À jour</span>`}
        <button class="btn btn-small" type="button" data-done="${escapeHtml(reminder.id)}">${t("Fait aujourd'hui")}</button>
        <button class="btn btn-small" type="button" data-remove-reminder="${escapeHtml(reminder.id)}" aria-label="${escapeHtml(t`Retirer le rappel ${reminder.title}`)}">×</button></span></li>`,
    )
    .join("");
  return t`<section class="card pad"><h2>Rappels d'entretien</h2>
      ${rows ? `<ul class="workshop-list">${rows}</ul>` : t`<p class="note">Aucun rappel. Exemple : « Nettoyer la lentille », tous les 30 jours.</p>`}
      <form class="inline-form" id="reminder-form">
        <label class="field"><span>Entretien</span><input name="title" required maxlength="200" placeholder="Nettoyer la lentille"></label>
        <label class="field"><span>Tous les (jours)</span><input name="every_days" type="number" min="1" max="3650" value="30" required></label>
        <button class="btn" type="submit">Ajouter le rappel</button>
      </form></section>`;
}

/** Les champs d'une note (nouvelle ou à corriger), préremplis avec `entry`. */
function entryFieldsHtml(entry) {
  const options = Object.entries(TYPE_LABELS)
    .map(
      ([value, label]) =>
        `<option value="${value}"${entry.type === value ? " selected" : ""}>${escapeHtml(label)}</option>`,
    )
    .join("");
  return t`<label class="field"><span>Type</span><select name="type">${options}</select></label>
        <label class="field"><span>Date</span><input name="date" type="date" value="${escapeHtml(entry.date || today())}" required></label>
        <label class="field large"><span>Ce qui s'est passé</span><input name="title" required maxlength="200" placeholder="Courroie de l'axe X changée" value="${escapeHtml(entry.title || "")}"></label>
        <label class="field large"><span>Détails</span><textarea name="text" rows="3" maxlength="5000">${escapeHtml(entry.text || "")}</textarea></label>
        <label class="field large"><span>Pièces changées</span><input name="parts" maxlength="1000" placeholder="Courroie HTD 3M, réf. …" value="${escapeHtml(entry.parts || "")}"></label>`;
}

/** Une note en cours de correction : le formulaire prend sa place dans le journal. */
function entryEditHtml(entry) {
  return t`<form class="workshop-form" data-entry-form="${escapeHtml(entry.id)}">
        ${entryFieldsHtml(entry)}
        <div class="actions"><button class="btn btn-primary" type="submit">Enregistrer</button><button class="btn" type="button" data-cancel-entry>Annuler</button></div>
      </form>`;
}

function entryHtml(entry) {
  return `<li class="workshop-entry" data-entry="${escapeHtml(entry.id)}">
      <div class="top"><span><span class="badge ${TYPE_BADGES[entry.type] || "p-grey"}">${escapeHtml(TYPE_LABELS[entry.type] || entry.type)}</span>
        <strong>${escapeHtml(entry.title)}</strong></span>
        <span class="note">${escapeHtml(day(entry.date))}${entry.by ? " · " + escapeHtml(entry.by) : ""}${entry.modified ? " · " + t("modifiée") : ""}
        <button class="link" type="button" data-edit-entry="${escapeHtml(entry.id)}">${t("Modifier")}</button>
        <button class="link" type="button" data-remove-entry="${escapeHtml(entry.id)}">${t("Retirer")}</button></span></div>
      ${entry.text ? `<p class="workshop-text">${escapeHtml(entry.text)}</p>` : ""}
      ${entry.parts ? t`<p class="note">Pièces : ${escapeHtml(entry.parts)}</p>` : ""}
    </li>`;
}

/** Les articles du stock rattachés à la machine (fraises de la CNC, lentilles du laser…). */
function consumablesHtml(items) {
  const rows = items
    .map(
      (
        item,
      ) => `<li class="setting-row"><a class="link" href="#/atelier?article=${encodeURIComponent(item.id)}">${escapeHtml(item.name)}</a>
        <span>${String(item.quantity).replace(".", ",")} ${escapeHtml(item.unit)} ${item.low ? t`<span class="badge p-warn">À racheter</span>` : ""}</span></li>`,
    )
    .join("");
  return t`<section class="card pad"><h2>Consommables</h2>
      ${rows ? `<ul class="workshop-list">${rows}</ul>` : t`<p class="note">Aucun article du stock rattaché : dans l'onglet Stock, coche cette machine sur la fiche d'un article.</p>`}
    </section>`;
}

function journalHtml(machine) {
  return t`<section class="card pad"><h2>Journal</h2>
      <form class="workshop-form" id="entry-form">
        ${entryFieldsHtml({ type: "intervention" })}
        <div class="actions"><button class="btn btn-primary" type="submit">Noter</button></div>
      </form>
      ${
        machine.log.length
          ? `<ul class="workshop-list">${machine.log.map(entryHtml).join("")}</ul>`
          : t`<p class="note">Rien de noté pour l'instant.</p>`
      }</section>`;
}

async function showMachine(machineId) {
  const [machine, consumables, stock] = await Promise.all([
    api("/api/workshop/machines/" + encodeURIComponent(machineId)),
    api(`/api/workshop/machines/${encodeURIComponent(machineId)}/consumables`),
    api("/api/workshop/stock"),
  ]);
  const details = [machine.model, machine.location].filter(Boolean).map(escapeHtml).join(" · ");
  content.innerHTML = t`<a hidden data-parent href="#/atelier?vue=machines">Toutes les machines</a>
    <div class="header"><div><h1>${escapeHtml(machine.name)}</h1>${details ? `<p class="subtitle">${details}</p>` : ""}</div>
      <div class="actions">
        ${machine.folder ? t`<a class="btn" href="#/fichiers?chemin=${encodeURIComponent(machine.folder)}">Manuels et photos</a>` : ""}
        <button class="btn" type="button" id="print-label">Étiquette QR</button>
        <button class="btn" type="button" id="choose-folder">${machine.folder ? t("Changer de dossier") : t("Choisir le dossier des manuels")}</button>
        <label class="btn">Pôle <select id="machine-pole" aria-label="Pôle"><option value="">(aucun)</option>${poleOptions(stock.categories, machine.pole)}</select></label>
        <button class="btn" type="button" id="remove-machine">Retirer la machine</button>
      </div></div>
    ${remindersHtml(machine.reminders)}
    ${consumablesHtml(consumables.items)}
    <section class="card pad"><h2>Réglages</h2>
      <textarea id="settings" rows="6" maxlength="20000" aria-label="Réglages" placeholder="Puissance et vitesse par matériau, origines, astuces…">${escapeHtml(machine.settings)}</textarea>
      <div class="actions"><button class="btn" type="button" id="save-settings">Enregistrer les réglages</button></div></section>
    ${journalHtml(machine)}`;
  bindMachine(machine);
}

function bindMachine(machine) {
  const base = "/api/workshop/machines/" + encodeURIComponent(machine.id);
  const refresh = () => showMachine(machine.id).catch(showError);
  const send = async (url, options, message) => {
    try {
      await api(url, options);
      if (message) toast(message);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  $("#entry-form").onsubmit = (event) => {
    event.preventDefault();
    send(base + "/log", { method: "POST", json: Object.fromEntries(new FormData(event.target)) }, t("Noté"));
  };
  $("#reminder-form").onsubmit = (event) => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.target));
    send(base + "/reminders", { method: "POST", json: fields }, t("Rappel ajouté"));
  };
  $("#save-settings").onclick = () =>
    send(base, { method: "PATCH", json: { settings: $("#settings").value } }, t("Réglages enregistrés"));
  $("#machine-pole").onchange = (event) =>
    send(base, { method: "PATCH", json: { pole: event.target.value } }, t("Pôle enregistré"));
  $("#print-label").onclick = () => printLabel("machine", machine.id, machine.name, machine.location);
  $("#choose-folder").onclick = async () => {
    const folder = await pickFolder({
      title: t`Dossier des manuels et photos de ${machine.name}`,
      start: machine.folder || "/",
      confirmLabel: t("Choisir ce dossier"),
    });
    if (folder) send(base, { method: "PATCH", json: { folder } }, t("Dossier choisi"));
  };
  $("#remove-machine").onclick = () => removeMachine(machine, base);
  bindReminders(send);
  bindJournal(machine, base, send, refresh);
}

// « Retirer » la machine : son journal, ses réglages et ses rappels partent ; son dossier reste.
async function removeMachine(machine, base) {
  const ok = await confirmAction({
    title: t`Retirer ${machine.name} ?`,
    text: t("Son journal, ses réglages et ses rappels seront effacés. Les fichiers de son dossier restent."),
    confirmLabel: t("Retirer"),
    danger: true,
  });
  if (!ok) return;
  try {
    await api(base, { method: "DELETE" });
    location.hash = "#/atelier?vue=machines";
  } catch (error) {
    toast(error.message, true);
  }
}

// Les rappels d'entretien : fait (noté au journal), ou retiré.
function bindReminders(send) {
  content.querySelectorAll("[data-done]").forEach((button) => {
    button.onclick = () =>
      send(
        `/api/workshop/reminders/${encodeURIComponent(button.dataset.done)}/done`,
        { method: "POST" },
        t("Noté au journal"),
      );
  });
  content.querySelectorAll("[data-remove-reminder]").forEach((button) => {
    button.onclick = () =>
      send(`/api/workshop/reminders/${encodeURIComponent(button.dataset.removeReminder)}`, { method: "DELETE" });
  });
}

// Le journal : corriger ou retirer une note.
function bindJournal(machine, base, send, refresh) {
  content.querySelectorAll("[data-edit-entry]").forEach((button) => {
    button.onclick = () => editEntry(machine, button, base, send, refresh);
  });
  content.querySelectorAll("[data-remove-entry]").forEach((button) => {
    button.onclick = async () => {
      const ok = await confirmAction({ title: t("Retirer cette note ?"), confirmLabel: t("Retirer"), danger: true });
      if (ok) send(`${base}/log/${encodeURIComponent(button.dataset.removeEntry)}`, { method: "DELETE" });
    };
  });
}

// Corriger une note du journal, sur place.
function editEntry(machine, button, base, send, refresh) {
  const entry = machine.log.find((item) => item.id === button.dataset.editEntry);
  const row = button.closest("[data-entry]");
  if (!entry || !row) return;
  row.innerHTML = entryEditHtml(entry);
  const form = row.querySelector("form");
  form.querySelector("[name=title]").focus();
  form.querySelector("[data-cancel-entry]").onclick = refresh;
  form.onsubmit = (event) => {
    event.preventDefault();
    send(
      `${base}/log/${encodeURIComponent(entry.id)}`,
      { method: "PATCH", json: Object.fromEntries(new FormData(form)) },
      t("Note corrigée"),
    );
  };
}
