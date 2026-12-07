// « Inviter quelqu'un » (Admins de Jabba) : un message prêt à envoyer, avec le lien Tailscale (le
// serveur partagé avec la personne, et les outils cochés) et le lien Jabba (elle crée son compte). « Copier » ou « Envoyer… »
// (les messageries : le partage du téléphone). Comme les invitations des services en ligne.
//
// Sommaire :
//   partagé : inviteSomeone, invitationsHtml, bindInvitations
//   interne : messageText, showMessage, chooseTools
import { api, formBody } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { confirmAction, dialogElement, dialogForm, toast } from "./dialogs.js";

function messageText(made, label) {
  const until = new Date(made.exp * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
  const hello = label ? t`Salut ${label} !` : t("Salut !");
  const tools = (made.tools || []).filter((tool) => tool.url);
  const extra = tools.length
    ? "\n" +
      t("Pour ouvrir aussi mes outils, accepte chaque partage :") +
      tools.map((tool) => `\n- ${tool.name} : ${tool.url}`).join("")
    : "";
  const steps = made.tailscale.url
    ? t`1. Accepte le partage de mon serveur dans Tailscale (appli gratuite) : ${made.tailscale.url}
2. Puis crée ton compte Jabba : ${made.link}`
    : t`Crée ton compte Jabba : ${made.link}`;
  return t`${hello} Je t'invite sur mon serveur Jabba.
${steps}${extra}
Valable jusqu'au ${until}, une seule fois.`;
}

function showMessage(made, label) {
  const text = messageText(made, label);
  dialogForm.innerHTML = t`<h2>Invitation prête</h2>
    <p class="note">Envoie ce message à la personne. Le lien ne sert qu'une fois.</p>
    <textarea class="invite-text" readonly rows="${9 + (made.tools || []).length}">${escapeHtml(text)}</textarea>
    ${(made.tools || [])
      .filter((tool) => tool.error)
      .map((tool) => `<p class="note">${escapeHtml(t`${tool.name} : ${tool.error}`)}</p>`)
      .join("")}
    ${made.tailscale.url ? "" : `<p class="note">${escapeHtml(t`Tailscale : ${made.tailscale.error}`)} ${t("Partage le serveur à la main : console Tailscale › Machines › ••• du serveur › Share…")} <a class="link" href="${escapeHtml(made.tailscale.page)}" target="_blank" rel="noopener noreferrer">${t("Ouvrir ↗")}</a></p>`}
    <div class="actions"><button class="btn btn-primary" type="button" id="invite-copy">Copier</button>
      ${navigator.share ? `<button class="btn" type="button" id="invite-share">${t("Envoyer…")}</button>` : ""}
      <button class="btn" value="" type="submit">Fermer</button></div>`;
  dialogForm.querySelector("#invite-copy").onclick = async () => {
    try {
      await navigator.clipboard.writeText(text);
      toast(t("Message copié"));
    } catch {
      dialogForm.querySelector("textarea").select(); // sans presse-papiers : sélectionné, prêt à copier
    }
  };
  const share = dialogForm.querySelector("#invite-share");
  if (share) share.onclick = () => navigator.share({ text }).catch(() => {});
  dialogElement.onclose = null;
  dialogElement.returnValue = "";
  dialogElement.showModal();
}

/** Les outils qui ont leur propre adresse (Jellyfin, Immich…) : lesquels ouvrir aussi à la personne.
 * Renvoie la liste cochée, ou null si on annule. */
function chooseTools(offered) {
  dialogForm.innerHTML = t`<h2>Lui ouvrir aussi…</h2>
    <p class="note">Chaque outil coché reçoit son lien de partage Tailscale dans le message (un clic de plus pour la personne). Sans case cochée : Jabba seulement.</p>
    ${offered
      .map(
        (tool) =>
          `<label class="checkbox"><input type="checkbox" name="tools" value="${escapeHtml(tool.id)}"> ${escapeHtml(tool.name)}</label>`,
      )
      .join("")}
    <div class="actions"><button class="btn" value="no" type="submit">Annuler</button><button class="btn btn-primary" value="yes" type="submit">Créer le lien</button></div>`;
  return new Promise((resolve) => {
    dialogElement.onclose = () =>
      resolve(
        dialogElement.returnValue === "yes"
          ? [...dialogForm.querySelectorAll("[name=tools]:checked")].map((box) => box.value)
          : null,
      );
    dialogElement.returnValue = "";
    dialogElement.showModal();
  });
}

/** Demande pour qui et quel rang, crée l'invitation, puis montre le message à envoyer. */
export async function inviteSomeone(superAdmin, reload) {
  const answers = await formBody({
    title: t("Inviter quelqu'un"),
    text: t(
      "Un lien à envoyer : la personne crée elle-même son compte, avec son mot de passe. Valable 7 jours, une fois.",
    ),
    fields: [
      { name: "label", label: t("Pour qui (facultatif)"), hint: t("Camille") },
      ...(superAdmin
        ? [
            {
              name: "rank",
              label: t("Rang"),
              options: [
                ["admin", t("Admin")],
                ["super", t("Super admin")],
              ],
              value: "admin",
            },
          ]
        : []),
    ],
    confirmLabel: t("Créer le lien"),
  });
  if (!answers || answers === "secondary") return;
  try {
    const { tools: offered } = await api("/api/invitations/tools").catch(() => ({ tools: [] }));
    const tools = offered.length ? await chooseTools(offered) : [];
    if (tools === null) return;
    const made = await api("/api/invitations", {
      method: "POST",
      json: { label: answers.label, rank: answers.rank || "admin", tools },
    });
    showMessage(made, answers.label);
  } catch (error) {
    toast(error.message, true);
  }
  reload();
}

/** Les invitations envoyées et pas encore servies, chacune avec « Annuler ». */
export function invitationsHtml(list) {
  if (!list.length) return "";
  const rows = list
    .map((item) => {
      const until = new Date(item.exp * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
      return `<div class="row"><span>${escapeHtml(item.label || t("Sans nom"))}<span class="path-detail">${escapeHtml(t`${item.rank === "super" ? t("super admin") : "admin"} · par ${item.by} · jusqu'au ${until}`)}</span></span>
        <button class="btn btn-small" type="button" data-cancel-invite="${escapeHtml(item.id)}">${t("Annuler")}</button></div>`;
    })
    .join("");
  return `<section class="card table" aria-label="${escapeHtml(t("Invitations en attente"))}"><div class="row titles"><span>${t("Invitations en attente")}</span><span></span></div>${rows}</section>`;
}

export function bindInvitations(root, reload) {
  root.querySelectorAll("[data-cancel-invite]").forEach((button) => {
    button.onclick = async () => {
      const sure = await confirmAction({
        title: t("Annuler cette invitation ?"),
        text: t("Le lien ne marchera plus."),
        confirmLabel: t("Annuler l'invitation"),
        danger: true,
      });
      if (!sure) return;
      try {
        await api(`/api/invitations/${encodeURIComponent(button.dataset.cancelInvite)}`, { method: "DELETE" });
        toast(t("Invitation annulée"));
      } catch (error) {
        toast(error.message, true);
      }
      reload();
    };
  });
}
