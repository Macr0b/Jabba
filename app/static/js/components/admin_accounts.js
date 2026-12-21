// Les actions sur un compte admin : l'ajouter (et montrer son mot de passe provisoire), le renommer, relier son
// compte Tailscale, changer son rang, le retirer. Utilisé par l'écran Admins (pages/admins.js).
//
// Sommaire :
//   partagé : addAdmin, accountMenu
//   interne : ROLE_NAMES, showTemporaryPassword
import { confirmAction, dialogForm, dialogElement, chooseFromMenu, toast } from "./dialogs.js";
import { api, formBody } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { rankFields } from "./account_fields.js";

const ROLE_NAMES = { super: t("Super admin"), admin: t("Admin") };

// « Ajouter un admin » : le formulaire, puis le mot de passe provisoire s'il faut le donner de vive voix.
export async function addAdmin(superAdmin, reload) {
  const answers = await formBody({
    title: t("Ajouter un admin"),
    text: t(
      "Un mot de passe provisoire est créé. Avec son compte Tailscale, il s'affiche sur l'appli de la personne ; sinon, ici, pour que tu le lui donnes.",
    ),
    fields: [
      { name: "name", label: t("Nom affiché"), hint: t("Camille") },
      { name: "username", label: t("Identifiant de connexion"), hint: "camille" },
      {
        name: "tailscale",
        label: t("Compte Tailscale (facultatif)"),
        hint: t("adresse avec laquelle elle se connecte à Tailscale"),
      },
      ...rankFields(superAdmin),
    ],
    confirmLabel: t("Ajouter"),
  });
  if (!answers || answers === "secondary") return;
  try {
    const data = await api("/api/accounts", {
      method: "POST",
      json: {
        name: answers.name,
        username: answers.username,
        tailscale: answers.tailscale,
        rank: answers.rank || "admin",
      },
    });
    if (data.password) await showTemporaryPassword(data.account, data.password);
    else toast(t`${data.account.name} ajouté : son mot de passe provisoire s'affichera sur son appli`);
  } catch (error) {
    toast(error.message, true);
  }
  reload();
}

// Le menu ••• d'un compte.
export async function accountMenu(item, superAdmin, reload) {
  const action = async (body, ok) => {
    try {
      await api(`/api/accounts/${encodeURIComponent(item.id)}`, { method: "POST", json: body });
      toast(ok);
    } catch (error) {
      toast(error.message, true);
    }
    reload();
  };
  const choices = [
    {
      text: t("Renommer"),
      f: async () => {
        const name = await confirmAction({
          title: t("Nom affiché"),
          field: item.name,
          confirmLabel: t("Renommer"),
        });
        if (name) action({ action: "name", name }, t("Renommé"));
      },
    },
    {
      text: item.tailscale ? t("Changer le compte Tailscale") : t("Relier un compte Tailscale"),
      f: async () => {
        const value = await confirmAction({
          title: t("Compte Tailscale"),
          text: t(
            "L'adresse avec laquelle la personne se connecte à Tailscale. Vide = plus d'accès à l'appli par ce compte.",
          ),
          field: item.tailscale || "",
          confirmLabel: t("Enregistrer"),
        });
        if (value !== null) action({ action: "tailscale", tailscale: value }, t("Enregistré"));
      },
    },
  ];
  if (superAdmin)
    choices.push({
      text: item.rank === "super" ? t("Passer admin") : t("Nommer super admin"),
      f: () => action({ action: "rank", rank: item.rank === "super" ? "admin" : "super" }, t("Rang changé")),
    });

  choices.push({
    text: t("Retirer ce compte"),
    danger: true,
    f: async () => {
      if (
        await confirmAction({
          title: t`Retirer ${item.name} ?`,
          text: t("Il ne pourra plus faire d'action admin") + (item.tailscale ? t(" ni ouvrir l'appli") : "") + ".",
          confirmLabel: t("Retirer"),
          danger: true,
        })
      )
        action({ action: "delete" }, t("Compte retiré"));
    },
  });
  const entry = await chooseFromMenu(`${item.name} · ${ROLE_NAMES[item.rank]}`, choices);
  if (entry) setTimeout(entry.f, 50);
}

async function showTemporaryPassword(account, password) {
  await new Promise((resolve) => {
    dialogForm.innerHTML = t`<h2>Mot de passe provisoire</h2>
      <p>Donne-le à <strong>${escapeHtml(account.name)}</strong> (identifiant <strong>${escapeHtml(account.username)}</strong>). Il ne sera plus affiché, il sert une fois dans les 24 h, puis la personne choisit le sien.</p>
      <p class="recovery-code">${escapeHtml(password)}</p>
      <div class="actions"><button class="btn btn-primary" value="ok" type="submit">C'est noté</button></div>`;
    dialogElement.onclose = () => resolve();
    dialogElement.showModal();
  });
}
