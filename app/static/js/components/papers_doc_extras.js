// Fiche d'un papier : qui le voit (« Tous ceux qui ont Papiers », « Moi seulement », « Moi et… »), les
// documents qui lui ressemblent (services/papers_similar.py), et les échéances repérées dans son texte
// (services/papers_deadlines.py) : « Me prévenir » en fait une date avec rappel, « Ignorer » la retire.
//
// Sommaire :
//   partagé : visibilityHtml(doc), bindVisibility(doc, refresh), loadSimilar(doc), loadDeadlines(doc, refresh)
//   interne : visibilityText, chooseVisibility
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { dialogElement, dialogForm, toast } from "./dialogs.js";

function visibilityText(doc, people, me) {
  const visible = doc.visible_to || [];
  if (!visible.length) return t("Tous ceux qui ont Papiers");
  if (visible.length === 1 && visible[0] === me) return t("Moi seulement");
  const names = visible.map((login) => people.find((person) => person.login === login)?.name || login);
  return names.join(", ");
}

export function visibilityHtml(doc) {
  const restricted = doc.visible_to?.length;
  return `<button class="btn" type="button" id="paper-visible">${restricted ? "🔒" : "👁"} <span>${escapeHtml(restricted ? t("Réservé") : t("Visible par tous"))}</span></button>`;
}

/** Le choix, dans une fenêtre : tout le monde, moi seulement, ou des personnes cochées. */
function chooseVisibility(doc, people, me) {
  const visible = new Set(doc.visible_to || []);
  const mode = !visible.size ? "all" : visible.size === 1 && visible.has(me) ? "me" : "some";
  const boxes = people
    .filter((person) => person.login !== me)
    .map(
      (person) =>
        `<label class="checkbox"><input type="checkbox" name="people" value="${escapeHtml(person.login)}"${visible.has(person.login) ? " checked" : ""}> ${escapeHtml(person.name)}</label>`,
    )
    .join("");
  const radio = (value, label) =>
    `<label class="checkbox"><input type="radio" name="mode" value="${value}"${mode === value ? " checked" : ""}> ${escapeHtml(label)}</label>`;
  dialogForm.innerHTML = t`<h2>Qui voit ce papier ?</h2>
    ${radio("all", t("Tous ceux qui ont Papiers"))}${radio("me", t("Moi seulement"))}${boxes ? radio("some", t("Moi et…")) : ""}
    ${boxes ? `<fieldset class="paper-people">${boxes}</fieldset>` : ""}
    <p class="note">Les autres ne le voient nulle part. Réservé, son fichier quitte « Mes dossiers » (donc Fichiers et Nextcloud) pour un coin privé de Jabba ; rouvert à tous, il y revient. Seul celui qui l'a réservé peut changer cette liste.</p>
    <div class="actions"><button class="btn" value="no" type="submit">Annuler</button><button class="btn btn-primary" value="yes" type="submit">Enregistrer</button></div>`;
  return new Promise((resolve) => {
    dialogElement.onclose = () => {
      if (dialogElement.returnValue !== "yes") return resolve(undefined);
      const chosen = dialogForm.querySelector("[name=mode]:checked")?.value || "all";
      const ticked = [...dialogForm.querySelectorAll("[name=people]:checked")].map((box) => box.value);
      resolve(chosen === "all" ? null : chosen === "me" ? [me] : [me, ...ticked]);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
  });
}

export function bindVisibility(doc, refresh) {
  const button = $("#paper-visible");
  if (!button) return;
  api("/api/papers/people")
    .then(({ people, me }) => {
      button.querySelector("span").textContent = visibilityText(doc, people, me);
      button.onclick = async () => {
        const value = await chooseVisibility(doc, people, me);
        if (value === undefined) return;
        await api(`/api/papers/${encodeURIComponent(doc.id)}/visible`, { method: "PUT", json: { visible_to: value } });
        toast(t("Enregistré"));
        refresh();
      };
    })
    .catch(() => {});
}

/** Les documents semblables, sous la fiche (chargés après elle : la fiche s'affiche tout de suite). */
export async function loadSimilar(doc) {
  const place = $("#paper-similar");
  if (!place || doc.status !== "ready") return;
  const { similar } = await api(`/api/papers/${encodeURIComponent(doc.id)}/similar`).catch(() => ({ similar: [] }));
  if (!similar.length || !place.isConnected) return;
  place.innerHTML = `<h2>${escapeHtml(t("Documents semblables"))}</h2><ul class="paper-similar">${similar
    .map(
      (item) =>
        `<li><a href="#/papiers?doc=${encodeURIComponent(item.id)}">${escapeHtml(item.title)}</a> <span class="note">n° ${item.asn}${item.date ? ` · ${escapeHtml(item.date)}` : ""}</span></li>`,
    )
    .join("")}</ul>`;
}

/** Les échéances repérées (fin de contrat, de garantie, paiement…) : une alerte d'un toucher. */
export async function loadDeadlines(doc, refresh) {
  const place = $("#paper-deadlines");
  if (!place || doc.status !== "ready") return;
  const url = `/api/papers/${encodeURIComponent(doc.id)}/deadlines`;
  const { deadlines } = await api(url).catch(() => ({ deadlines: [] }));
  if (!deadlines.length || !place.isConnected) return;
  const day = (date) =>
    new Date(`${date}T12:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  place.innerHTML = `<h2>${escapeHtml(t("Échéances repérées"))}</h2>${deadlines
    .map(
      (
        item,
        index,
      ) => `<div class="paper-deadline"><div><strong>📅 ${escapeHtml(item.label)} : ${escapeHtml(day(item.date))}</strong>
        <p class="note">« ${escapeHtml(item.quote)} »</p></div>
        <div class="actions"><button class="btn btn-small btn-primary" type="button" data-remind="${index}">${escapeHtml(t("Me prévenir"))}</button>
        <button class="btn btn-small" type="button" data-dismiss="${index}">${escapeHtml(t("Ignorer"))}</button></div></div>`,
    )
    .join("")}`;
  const answer = async (index, action) => {
    const { kind, date } = deadlines[index];
    await api(url, { method: "POST", json: { kind, date, action } });
    toast(action === "remind" ? t("C'est noté : une alerte arrivera avant la date.") : t("Ignorée."));
    refresh();
  };
  place.querySelectorAll("[data-remind]").forEach((button) => {
    button.onclick = () => answer(Number(button.dataset.remind), "remind").catch((error) => toast(error.message, true));
  });
  place.querySelectorAll("[data-dismiss]").forEach((button) => {
    button.onclick = () =>
      answer(Number(button.dataset.dismiss), "dismiss").catch((error) => toast(error.message, true));
  });
}
