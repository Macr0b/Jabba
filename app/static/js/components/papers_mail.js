// Papiers : les boîtes mail relevées (comme la relève des courriels de Paperless-ngx). Les pièces jointes
// (PDF, photos) des courriels pas encore lus entrent toutes seules, toutes les 10 minutes ; filtre par
// expéditeur ou mots du sujet ; ensuite le courriel est marqué lu, ou rangé. Serveur : services/papers_mail.py.
//
// Sommaire :
//   partagé : paperMailHtml(accounts, tags), bindPaperMail(refresh)
//   interne : formHtml, accountHtml
import { confirmAction, toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { formatWhen } from "../core/format.js";
import { t } from "../core/i18n.js";

function formHtml(account, tags) {
  const value = (key, fallback = "") => escapeHtml(account?.[key] ?? fallback);
  const tagOptions = tags
    .map(
      (tag) =>
        `<option value="${tag.id}"${account?.tag === tag.id ? " selected" : ""}>${escapeHtml(tag.name)}</option>`,
    )
    .join("");
  return t`<form class="workshop-form" data-mail-form="${value("id")}">
      <label class="field"><span>Serveur (IMAP)</span><input name="server" required value="${value("server")}" placeholder="imap.gmail.com"></label>
      <label class="field"><span>Identifiant</span><input name="user" required autocomplete="off" value="${value("user")}" placeholder="moi@exemple.fr"></label>
      <label class="field"><span>Mot de passe d'application</span><input name="password" type="password" autocomplete="new-password" ${account ? `placeholder="${escapeHtml(t("(inchangé)"))}"` : "required"}></label>
      <label class="field"><span>Dossier</span><input name="folder" value="${value("folder", "INBOX")}"></label>
      <label class="field"><span>Seulement de (expéditeur)</span><input name="sender" value="${value("sender")}" placeholder="factures@edf.fr"></label>
      <label class="field"><span>Seulement si le sujet contient</span><input name="subject" value="${value("subject")}" placeholder="facture"></label>
      <label class="field"><span>Ensuite</span><select name="after"><option value="read">Marquer le courriel comme lu</option>
        <option value="move"${account?.after === "move" ? " selected" : ""}>Le ranger dans le dossier…</option></select></label>
      <label class="field"><span>Dossier de rangement</span><input name="move_to" value="${value("move_to")}" placeholder="Archives/Jabba"></label>
      <label class="field"><span>Ajouter l'étiquette</span><select name="tag"><option value="">—</option>${tagOptions}</select></label>
      <div class="actions"><button class="btn btn-primary" type="submit">${account ? t("Enregistrer") : t("Ajouter la boîte")}</button></div></form>`;
}

function accountHtml(account, tags) {
  const state = account.error
    ? `<span class="badge p-red">${escapeHtml(t`Erreur : ${account.error}`)}</span>`
    : account.checked
      ? `<span class="note">${escapeHtml(t`relevée ${formatWhen(account.checked * 1000)} · ${account.imported} pièces entrées`)}</span>`
      : `<span class="note">${escapeHtml(t("pas encore relevée"))}</span>`;
  return `<li class="setting-row mail-account" data-mail="${account.id}"><span><strong>${escapeHtml(account.user)}</strong> <span class="note">${escapeHtml(account.server)}</span><br>${state}</span>
      <span class="actions"><button class="btn btn-small" type="button" data-mail-check>${escapeHtml(t("Relever maintenant"))}</button>
        <button class="btn btn-small" type="button" data-mail-edit>${escapeHtml(t("Modifier"))}</button>
        <button class="btn btn-small" type="button" data-mail-remove aria-label="${escapeHtml(t`Retirer ${account.user}`)}">×</button></span>
      <div class="mail-edit" hidden>${formHtml(account, tags)}</div></li>`;
}

export function paperMailHtml(accounts, tags) {
  return t`<section class="card pad paper-list"><h2>Courriels</h2>
      <p class="note">Les PDF et photos joints aux courriels pas encore lus entrent tout seuls (toutes les 10 minutes). Utilise un « mot de passe d'application » de ta messagerie, pas ton mot de passe principal.</p>
      <ul class="workshop-list">${accounts.map((account) => accountHtml(account, tags)).join("")}</ul>
      <details><summary>Ajouter une boîte</summary>${formHtml(null, tags)}</details></section>`;
}

export function bindPaperMail(refresh) {
  const send = async (url, options, message) => {
    try {
      const result = await api(url, options);
      toast(message ? message(result) : t("Enregistré"));
      refresh();
    } catch (error) {
      toast(error.message, true);
    }
  };
  document.querySelectorAll("[data-mail-form]").forEach((form) => {
    form.onsubmit = (event) => {
      event.preventDefault();
      const fields = Object.fromEntries(new FormData(form));
      if (!fields.password) delete fields.password;
      const id = form.dataset.mailForm;
      send(id ? `/api/papers/mail/${id}` : "/api/papers/mail", { method: id ? "PATCH" : "POST", json: fields });
    };
  });
  document.querySelectorAll("[data-mail]").forEach((row) => {
    const url = `/api/papers/mail/${row.dataset.mail}`;
    row.querySelector("[data-mail-check]").onclick = () =>
      send(`${url}/check`, { method: "POST" }, (result) => t`${result.imported} pièce(s) entrée(s)`);
    row.querySelector("[data-mail-edit]").onclick = () => {
      const box = row.querySelector(".mail-edit");
      box.hidden = !box.hidden;
    };
    row.querySelector("[data-mail-remove]").onclick = async () => {
      const ok = await confirmAction({ title: t("Ne plus relever cette boîte ?"), confirmLabel: t("Retirer") });
      if (ok) send(url, { method: "DELETE" });
    };
  });
}
