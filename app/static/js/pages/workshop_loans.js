// Mémoire d'atelier, onglet Prêts : qui a quoi, depuis quand, et un rappel si ça traîne.
// Données sur le serveur (services/workshop_loans.py).
//
// Sommaire :
//   partagé : showLoans()
//   interne : loanHtml, returnedHtml, loansHtml, bindLoans, today
import { confirmAction, toast } from "../components/dialogs.js";
import { workshopTabsHtml } from "../components/workshop_tabs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatDay } from "../core/format.js";
import { t } from "../core/i18n.js";
import { showError } from "../core/router.js";

const today = () => new Date().toISOString().slice(0, 10);

function loanHtml(loan) {
  const thing = loan.item
    ? `<a class="link" href="#/atelier?article=${encodeURIComponent(loan.item)}"><strong>${escapeHtml(loan.thing)}</strong></a>`
    : `<strong>${escapeHtml(loan.thing)}</strong>`;
  return `<li class="setting-row">
      <span>${thing} ${loan.late ? t`<span class="badge p-warn">À récupérer</span>` : ""}<br>
        <span class="note">${t`Prêté à ${escapeHtml(loan.who)} le ${escapeHtml(formatDay(loan.date))} · rappel le ${escapeHtml(formatDay(loan.due_date))}`}</span>
        ${loan.note ? `<br><span class="note">${escapeHtml(loan.note)}</span>` : ""}</span>
      <span class="actions"><button class="btn btn-small" type="button" data-returned="${escapeHtml(loan.id)}">${t("Rendu")}</button>
        <button class="btn btn-small" type="button" data-remove-loan="${escapeHtml(loan.id)}" aria-label="${escapeHtml(t`Effacer le prêt ${loan.thing}`)}">×</button></span></li>`;
}

function returnedHtml(loans) {
  if (!loans.length) return "";
  const rows = loans
    .map(
      (loan) =>
        `<li class="note">${t`${escapeHtml(loan.thing)} — ${escapeHtml(loan.who)}, du ${escapeHtml(formatDay(loan.date))} au ${escapeHtml(formatDay(loan.returned))}`}</li>`,
    )
    .join("");
  return t`<details class="card pad"><summary>Rendus (${loans.length})</summary><ul class="workshop-list">${rows}</ul></details>`;
}

function loansHtml(data, stock) {
  const items = stock.items
    .map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.name)}</option>`)
    .join("");
  return t`<div class="header"><div><h1>Mémoire d'atelier</h1><p class="subtitle">Ce qui est prêté : à qui, depuis quand. Une alerte part si ça traîne.</p></div></div>
    ${workshopTabsHtml("loans", stock.low)}
    <form class="card pad workshop-form" id="loan-form">
      <label class="field"><span>Quoi</span><input name="thing" maxlength="200" placeholder="Serre-joints x4"></label>
      <label class="field"><span>ou un article du stock</span><select name="item"><option value="">(aucun)</option>${items}</select></label>
      <label class="field"><span>À qui</span><input name="who" required maxlength="80" placeholder="Paul"></label>
      <label class="field"><span>Depuis le</span><input name="date" type="date" value="${today()}" required></label>
      <label class="field"><span>Rappel au bout de (jours)</span><input name="remind_days" type="number" min="1" max="3650" value="30" required></label>
      <label class="field"><span>Note</span><input name="note" maxlength="1000"></label>
      <div class="actions"><button class="btn btn-primary" type="submit">Noter le prêt</button></div>
    </form>
    <section class="card pad"><h2>En cours</h2>
      ${data.current.length ? `<ul class="workshop-list">${data.current.map(loanHtml).join("")}</ul>` : t`<p class="note">Rien n'est prêté en ce moment.</p>`}
    </section>
    ${returnedHtml(data.returned)}`;
}

function bindLoans() {
  const refresh = () => showLoans().catch(showError);
  const send = async (url, options, message) => {
    try {
      await api(url, options);
      if (message) toast(message);
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  $("#loan-form").onsubmit = (event) => {
    event.preventDefault();
    send(
      "/api/workshop/loans",
      { method: "POST", json: Object.fromEntries(new FormData(event.target)) },
      t("Prêt noté"),
    );
  };
  content.querySelectorAll("[data-returned]").forEach((button) => {
    button.onclick = () =>
      send(
        `/api/workshop/loans/${encodeURIComponent(button.dataset.returned)}/returned`,
        { method: "POST" },
        t("C'est rendu"),
      );
  });
  content.querySelectorAll("[data-remove-loan]").forEach((button) => {
    button.onclick = async () => {
      const ok = await confirmAction({
        title: t("Effacer ce prêt ?"),
        text: t("Pour une erreur de saisie. Un prêt rendu se garde avec « Rendu »."),
        confirmLabel: t("Effacer"),
        danger: true,
      });
      if (ok) send(`/api/workshop/loans/${encodeURIComponent(button.dataset.removeLoan)}`, { method: "DELETE" });
    };
  });
}

export async function showLoans() {
  const [data, stock] = await Promise.all([api("/api/workshop/loans"), api("/api/workshop/stock")]);
  content.innerHTML = loansHtml(data, stock);
  bindLoans();
}
