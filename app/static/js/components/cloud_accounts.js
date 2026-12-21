// Comptes Nextcloud : valider une inscription, régler un compte (rang, espace, mot de passe…), en ajouter.
//
// Sommaire :
//   partagé : bindAccounts, bindCloudSettings, chooseQuota
//   interne : showCloudPassword, bindPending, accountChoices, ACCOUNT_ACTIONS, accountMenu, addAccount
//
// `context` = {cloud, superAdmin, reload, act}, fourni par l'écran (pages/cloud.js).
import { formBody } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatGigabytes } from "../core/format.js";
import { t } from "../core/i18n.js";
import { chooseFromMenu, confirmAction, dialogElement, dialogForm, toast } from "./dialogs.js";
import { chooseRank } from "./cloud_sharing.js";

export async function chooseQuota(title, current, cloud, superAdmin, unlimited = true) {
  const sizes = [1, 2, 5, 10, 20, 50, 100, 200].filter((value) => superAdmin || value <= cloud.cap_gb);
  const choices = sizes.map((value) => ({
    text: `${value} Go${current === value * 1073741824 ? t(" (actuel)") : ""}`,
    go: value,
  }));
  choices.push({ text: t("Autre…"), other: true });
  if (superAdmin && unlimited) choices.push({ text: t("Illimité"), go: null });
  const item = await chooseFromMenu(title + (superAdmin ? "" : t` (plafond : ${cloud.cap_gb} Go)`), choices);
  if (!item) return undefined;
  if (!item.other) return item.go;
  const value = await confirmAction({ title, text: t("En Go (par exemple 7,5)."), field: "" });
  const entry = value && parseFloat(value.replace(",", "."));
  return entry > 0 ? entry : undefined;
}
export function bindAccounts(context) {
  const { cloud } = context;
  bindPending(context);
  content.querySelectorAll("[data-account]").forEach((element) =>
    element.addEventListener("click", () =>
      accountMenu(
        cloud.accounts.find((item) => item.id === element.dataset.account),
        context,
      ),
    ),
  );
  const addButton = $("#cloud-add");
  if (addButton) addButton.onclick = () => addAccount(context);
}

// Les inscriptions à valider : valider (avec un rang s'il y en a), ou refuser.
function bindPending({ cloud, reload, act }) {
  // à valider
  content.querySelectorAll("[data-approve]").forEach((element) =>
    element.addEventListener("click", async () => {
      let rank = null;
      if (cloud.ranks_enabled && cloud.ranks.length) {
        const chosen = await chooseRank(cloud, t`Rang de ${element.dataset.approve}`, null);
        if (!chosen) return;
        rank = chosen.id;
      }
      if (
        await act(
          `/api/cloud/accounts/${encodeURIComponent(element.dataset.approve)}`,
          { action: "approve", rank },
          t("Compte validé"),
        )
      )
        reload();
    }),
  );
  content.querySelectorAll("[data-refuse]").forEach((element) =>
    element.addEventListener("click", async () => {
      if (
        !(await confirmAction({
          title: t`Refuser ${element.dataset.refuse} ?`,
          text: t("La demande est supprimée. La personne pourra en refaire une."),
          confirmLabel: t("Refuser"),
          danger: true,
        }))
      )
        return;
      if (
        await act(
          `/api/cloud/accounts/${encodeURIComponent(element.dataset.refuse)}`,
          { action: "refuse" },
          t("Demande refusée"),
        )
      )
        reload();
    }),
  );
}

// Les choix du menu d'un compte, selon ce que le rang de l'admin permet.
function accountChoices(item, cloud, superAdmin) {
  const choices = [
    { text: t`Changer l'espace (${formatGigabytes(item.quota)})`, f: "space" },
    { text: t("Groupes"), f: "groups" },
  ];
  if (superAdmin && cloud.ranks_enabled && cloud.ranks.length)
    choices.unshift({
      text: t`Rang (${(cloud.ranks.find((rank) => rank.id === item.cloud_rank) || { name: "aucun" }).name})`,
      f: "rank",
    });
  if (superAdmin) {
    choices.push({ text: t("Nouveau mot de passe"), f: "password" });
    if (!item.admin)
      choices.push(
        { text: item.state === "suspended" ? t("Réactiver") : t("Suspendre"), f: "suspend" },
        { text: t("Supprimer le compte"), f: "delete", danger: true },
      );
  }
  return choices;
}

// Ce que fait chaque choix du menu d'un compte.
const ACCOUNT_ACTIONS = {
  // Changer son rang.
  rank: async (item, url, { cloud, reload, act }) => {
    const rank = await chooseRank(cloud, t`Rang de ${item.name}`, item.cloud_rank);
    if (
      rank &&
      rank.id !== item.cloud_rank &&
      (await act(
        url,
        { action: "rank", rank: rank.id },
        `${item.name} : ${rank.id ? rank.text.replace(" (actuel)", "") : t("aucun rang")}`,
      ))
    )
      reload();
  },
  // Changer son espace.
  space: async (item, url, { cloud, superAdmin, reload, act }) => {
    const value = await chooseQuota(t`Espace de ${item.name}`, item.quota, cloud, superAdmin);
    if (
      value !== undefined &&
      (await act(
        url,
        { action: "quota", go: value },
        t`Espace de ${item.name} : ${value == null ? t("illimité") : String(value).replace(".", ",") + " Go"}`,
      ))
    )
      reload();
  },
  // L'ajouter à un groupe, ou l'en retirer.
  groups: async (item, url, { cloud, reload, act }) => {
    const entry = await chooseFromMenu(
      t`Groupes de ${item.name}`,
      cloud.groups
        .filter((item) => item.id !== cloud.all)
        .map((entry) => ({ text: (item.groups.includes(entry.id) ? "✓ " : "") + entry.id, id: entry.id })),
    );
    if (!entry) return;
    const member = !item.groups.includes(entry.id);
    if (
      await act(
        url,
        { action: "group", group: entry.id, inside: member },
        member ? t`${item.name} ajouté à ${entry.id}` : t`${item.name} retiré de ${entry.id}`,
      )
    )
      reload();
  },
  // Un nouveau mot de passe, montré une fois.
  password: async (item, url, { act }) => {
    if (
      !(await confirmAction({
        title: t`Nouveau mot de passe pour ${item.name} ?`,
        text: t("L'ancien ne marchera plus. Les applis Nextcloud de la personne devront se reconnecter."),
        confirmLabel: t("Changer"),
      }))
    )
      return;
    const result = await act(url, { action: "password" });
    if (result) await showCloudPassword(item, result.password);
  },
  // Suspendre, ou réactiver.
  suspend: async (item, url, { reload, act }) => {
    const active = item.state === "suspended";
    if (
      !active &&
      !(await confirmAction({
        title: t`Suspendre ${item.name} ?`,
        text: t("La personne ne peut plus se connecter. Ses fichiers sont gardés."),
        confirmLabel: t("Suspendre"),
        danger: true,
      }))
    )
      return;
    if (await act(url, { action: "suspend", active }, active ? t("Compte réactivé") : t("Compte suspendu"))) reload();
  },
  // Supprimer le compte et ses fichiers (il faut taper son identifiant).
  delete: async (item, url, { reload, act }) => {
    const value = await confirmAction({
      title: t`Supprimer ${item.name} ?`,
      text: t`Le compte et TOUS ses fichiers sont effacés. Pour confirmer, tape ${item.id}.`,
      field: "",
      confirmLabel: t("Supprimer"),
      danger: true,
    });
    if (value !== item.id) {
      if (value !== null) toast(t("Pas confirmé : rien n'a été supprimé."), true);
      return;
    }
    if (await act(url, { action: "delete" }, t("Compte supprimé"))) reload();
  },
};

// Le menu d'un compte.
async function accountMenu(item, context) {
  const choice = await chooseFromMenu(
    `${item.name} (${item.id})`,
    accountChoices(item, context.cloud, context.superAdmin),
  );
  if (!choice) return;
  await ACCOUNT_ACTIONS[choice.f](item, `/api/cloud/accounts/${encodeURIComponent(item.id)}`, context);
}

// « Ajouter un compte » pour quelqu'un qui ne passe pas par l'inscription.
async function addAccount({ cloud, reload, act }) {
  const answers = await formBody({
    title: t("Ajouter un compte"),
    text: t("Pour quelqu'un qui ne passe pas par l'inscription. Un mot de passe provisoire s'affichera."),
    fields: [
      { name: "name", label: t("Prénom et nom") },
      { name: "id", label: t("Identifiant (minuscules, sans espace)") },
      { name: "email", label: t("E-mail (facultatif)"), type: "email" },
      ...(cloud.ranks_enabled && cloud.ranks.length
        ? [
            {
              name: "rank",
              label: t("Rang"),
              value: cloud.ranks[0].id,
              options: [...[...cloud.ranks].reverse().map((item) => [item.id, item.name]), ["", t("Aucun rang")]],
            },
          ]
        : []),
    ],
    confirmLabel: t("Créer"),
  });
  if (!answers || answers === "secondary") return;
  const result = await act("/api/cloud/accounts", {
    id: answers.id.trim().toLowerCase(),
    name: answers.name,
    email: answers.email,
    rank: answers.rank || null,
  });
  if (result) {
    await showCloudPassword({ name: answers.name || answers.id, id: answers.id.trim().toLowerCase() }, result.password);
    reload();
  }
}

// Réglages (super admin) : espace des nouveaux comptes, plafond par compte.
export function bindCloudSettings(context) {
  const { cloud, reload, act } = context;
  $("#cloud-default").onclick = async () => {
    const value = await chooseQuota(t("Espace des nouveaux comptes"), null, cloud, false, false);
    if (
      value != null &&
      (await act(
        "/api/cloud/settings",
        { default_quota_gb: value },
        t`Nouveaux comptes : ${String(value).replace(".", ",")} Go`,
      ))
    )
      reload();
  };
  $("#cloud-cap").onclick = async () => {
    const value = await confirmAction({
      title: t("Plafond par compte"),
      text: t("En Go. Un admin ne pourra pas donner plus à un compte."),
      field: String(cloud.cap_gb),
      confirmLabel: t("Changer"),
    });
    const item = value && parseFloat(value.replace(",", "."));
    if (item > 0 && (await act("/api/cloud/settings", { cap_gb: item }, t`Plafond : ${value} Go`))) reload();
  };
}

async function showCloudPassword(item, password) {
  await new Promise((resolve) => {
    dialogForm.innerHTML = t`<h2>Mot de passe Nextcloud</h2>
      <p>Donne-le à <strong>${escapeHtml(item.name)}</strong> (identifiant <strong>${escapeHtml(item.id)}</strong>). Il ne sera plus affiché. Conseille-lui de le changer dans Nextcloud (Paramètres personnels, Sécurité).</p>
      <p class="recovery-code">${escapeHtml(password)}</p>
      <div class="actions"><button class="btn" type="button" id="copy-password">Copier</button><button class="btn btn-primary" value="ok" type="submit">C'est noté</button></div>`;
    dialogElement.onclose = () => resolve();
    dialogElement.showModal();
    $("#copy-password").onclick = async () => {
      try {
        await navigator.clipboard.writeText(password);
        toast(t("Copié"));
      } catch (_) {
        toast(t("Copie impossible : sélectionne-le à la main."), true);
      }
    };
  });
}
