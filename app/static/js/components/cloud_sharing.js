// Partage dans Nextcloud : dossiers communs, dossiers partagés, rangs et groupes.
//
// Sommaire :
//   partagé : bindSharing, chooseRank
//   interne : loadSharedFolders, chooseMode, newFolder, chooseAccess, folderMenu, bindRanks, rankMenu, bindGroups,
//             groupMenu
//
// `context` = {cloud, superAdmin, reload, act}, fourni par l'écran (pages/cloud.js).
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatGigabytes } from "../core/format.js";
import { t } from "../core/i18n.js";
import { chooseQuota } from "./cloud_accounts.js";
import { chooseFromMenu, confirmAction, toast } from "./dialogs.js";
import { folderTargets, groupLabel } from "./share.js";

export async function chooseRank(cloud, title, current) {
  const choices = [...cloud.ranks]
    .reverse()
    .map((rank) => ({ text: rank.name + (rank.id === current ? t(" (actuel)") : ""), id: rank.id }));
  choices.push({ text: t("Aucun rang") + (current ? "" : t(" (actuel)")), id: null });
  return chooseFromMenu(title, choices);
}

// Les dossiers partagés (avec « Arrêter le partage »), chargés à part : l'écran s'affiche sans les attendre.
async function loadSharedFolders(cloud) {
  const list = $("#shares-list");
  if (!list) return;
  let shared;
  try {
    shared = await api("/api/shares");
  } catch (error) {
    list.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
    return;
  }
  list.innerHTML =
    shared.shares
      .map(
        (share) =>
          t`<div class="backup-row"><span><strong>${escapeHtml(share.name)}</strong><br><span class="note">${escapeHtml(share.path)} · ${escapeHtml(groupLabel(share.group, cloud))} : ${escapeHtml((shared.modes[share.mode] || "").toLowerCase())}</span></span><button class="btn btn-small" data-stop="${escapeHtml(share.id)}">Arrêter</button></div>`,
      )
      .join("") || t('<p class="note">Aucun pour l\'instant.</p>');
  list.querySelectorAll("[data-stop]").forEach((button) =>
    button.addEventListener("click", async () => {
      const share = shared.shares.find((item) => item.id === button.dataset.stop);
      const confirmed = await confirmAction({
        title: t`Arrêter le partage de « ${share.name} » ?`,
        text: t("Les personnes n'y auront plus accès. Les fichiers ne bougent pas."),
        confirmLabel: t("Arrêter"),
        danger: true,
      });
      if (!confirmed) return;
      try {
        await api(`/api/shares/${encodeURIComponent(share.id)}/stop`, { method: "POST" });
        toast(t("Partage arrêté"));
      } catch (error) {
        toast(error.message, true);
      }
      loadSharedFolders(cloud);
    }),
  );
}

export function bindSharing(context) {
  const { cloud } = context;
  loadSharedFolders(cloud); // à part : l'écran s'affiche sans attendre cette liste
  $("#cloud-folder").onclick = () => newFolder(context);
  content.querySelectorAll("[data-folder]").forEach((element) =>
    element.addEventListener("click", () =>
      folderMenu(
        cloud.folders.find((item) => item.id === +element.dataset.folder),
        context,
      ),
    ),
  );
  bindRanks(context);
  bindGroups(context);
}

// Ce qu'on peut faire dans un dossier commun (lire, modifier…), au choix.
function chooseMode(cloud, title) {
  return chooseFromMenu(
    title,
    Object.entries(cloud.modes).map(([key, item]) => ({ text: `${item.name} : ${item.detail}`, mode: key })),
  );
}

// « Nouveau » dossier commun : son nom, pour qui, avec quels droits.
async function newFolder({ cloud, reload, act }) {
  const name = await confirmAction({
    title: t("Nouveau dossier commun"),
    text: t("Son nom, tel qu'il apparaîtra dans Nextcloud."),
    field: "",
    confirmLabel: t("Suivant"),
  });
  if (!name) return;
  const item = await chooseFromMenu(
    t("Pour qui ?"),
    folderTargets(cloud).map((item) => ({ text: groupLabel(item.id, cloud), id: item.id })),
  );
  if (!item) return;
  const entry = await chooseMode(cloud, `${groupLabel(item.id, cloud)} pourra…`);
  if (!entry) return;
  if (
    await act(
      "/api/cloud/folders",
      { action: "create", name, group: item.id, mode: entry.mode },
      t`Dossier « ${name} » créé`,
    )
  )
    reload();
}

// Qui a accès à un dossier commun : choisir le groupe, puis ses droits (ou plus d'accès).
async function chooseAccess(item, cloud) {
  const entry = await chooseFromMenu(
    t`Accès à « ${item.name} »`,
    folderTargets(cloud).map((entry) => {
      const currentAccess = item.access.find((other) => other.group === entry.id);
      return {
        text: `${groupLabel(entry.id, cloud)} : ${currentAccess ? cloud.modes[currentAccess.mode].name.toLowerCase() : t("pas d'accès")}`,
        id: entry.id,
        a: currentAccess,
      };
    }),
  );
  if (!entry) return null;
  const choices = Object.entries(cloud.modes).map(([key, item]) => ({
    text: `${item.name} : ${item.detail}`,
    mode: key,
  }));
  if (entry.a) choices.push({ text: t("Pas d'accès"), mode: null, danger: true });
  const choice = await chooseFromMenu(`${groupLabel(entry.id, cloud)} pourra…`, choices);
  if (!choice) return null;
  return { action: "access", group: entry.id, mode: choice.mode };
}

// Le menu d'un dossier commun : accès, taille, nom, suppression.
async function folderMenu(item, { cloud, reload, act }) {
  const choice = await chooseFromMenu(item.name, [
    { text: t("Qui y a accès"), f: "access" },
    { text: t`Taille maximale (${item.quota ? formatGigabytes(item.quota) : "aucune"})`, f: "quota" },
    { text: t("Renommer"), f: "rename" },
    { text: t("Supprimer le dossier"), f: "delete", danger: true },
  ]);
  if (!choice) return;
  const body = { id: item.id };
  if (choice.f === "access") {
    const access = await chooseAccess(item, cloud);
    if (!access) return;
    Object.assign(body, access);
  } else if (choice.f === "quota") {
    const value = await chooseQuota(t`Taille maximale de « ${item.name} »`, item.quota, { cap_gb: 100000 }, true);
    if (value === undefined) return;
    Object.assign(body, { action: "quota", go: value });
  } else if (choice.f === "rename") {
    const name = await confirmAction({ title: t("Renommer"), field: item.name, confirmLabel: t("Renommer") });
    if (!name || name === item.name) return;
    Object.assign(body, { action: "rename", name });
  } else {
    const value = await confirmAction({
      title: t`Supprimer « ${item.name} » ?`,
      text: t("Le dossier et TOUT son contenu sont effacés pour tout le monde. Pour confirmer, tape SUPPRIMER."),
      field: "",
      confirmLabel: t("Supprimer"),
      danger: true,
    });
    if (value !== "SUPPRIMER") {
      if (value !== null) toast(t("Pas confirmé : rien n'a été supprimé."), true);
      return;
    }
    body.action = "delete";
  }
  if (await act("/api/cloud/folders", body, t("C'est fait"))) reload();
}

// Les rangs (réglés par le compte du serveur) : les activer, en créer, et le menu de chacun.
function bindRanks({ cloud, reload, act }) {
  const ranks = (json, ok) => act("/api/cloud/ranks", json, ok).then((result) => result && reload());
  const rankAction = $("#ranks-enabled");
  if (rankAction)
    rankAction.onclick = async () => {
      if (
        cloud.ranks_enabled &&
        !(await confirmAction({
          title: t("Désactiver les rangs ?"),
          text: t(
            "Chacun garde son rang, mais les dossiers donnés à un rang ne sont plus visibles jusqu'à la réactivation.",
          ),
          confirmLabel: t("Désactiver"),
          danger: true,
        }))
      )
        return;
      ranks(
        { action: "enable", active: !cloud.ranks_enabled },
        cloud.ranks_enabled ? t("Rangs désactivés") : t("Rangs activés"),
      );
    };
  const rankName = $("#rank-new");
  if (rankName)
    rankName.onclick = async () => {
      const name = await confirmAction({
        title: t("Nouveau rang"),
        text: t("Il se place tout en haut ; tu pourras le descendre ensuite."),
        field: "",
        confirmLabel: t("Créer"),
      });
      if (name) ranks({ action: "create", name }, t`Rang « ${name} » créé`);
    };
  content.querySelectorAll("[data-rank]").forEach((element) =>
    element.addEventListener("click", () =>
      rankMenu(
        cloud.ranks.find((item) => item.id === element.dataset.rank),
        cloud,
        ranks,
      ),
    ),
  );
}

// Le menu d'un rang : renommer, monter, descendre, supprimer.
async function rankMenu(rank, cloud, ranks) {
  const index = cloud.ranks.indexOf(rank);
  const choices = [{ text: t("Renommer"), f: "rename" }];
  if (index < cloud.ranks.length - 1) choices.push({ text: t("Monter d'un cran"), f: "up" });
  if (index > 0) choices.push({ text: t("Descendre d'un cran"), f: "down" });
  choices.push({ text: t("Supprimer le rang"), f: "delete", danger: true });
  const choice = await chooseFromMenu(rank.name, choices);
  if (!choice) return;
  if (choice.f === "rename") {
    const name = await confirmAction({
      title: t("Renommer le rang"),
      field: rank.name,
      confirmLabel: t("Renommer"),
    });
    if (name && name !== rank.name) ranks({ action: "rename", id: rank.id, name }, t("Rang renommé"));
  } else if (choice.f === "delete") {
    if (
      await confirmAction({
        title: t`Supprimer le rang ${rank.name} ?`,
        text: t`Ses ${rank.members} membre(s) descendent d'un rang. Les dossiers donnés à ce rang ne leur sont plus donnés.`,
        confirmLabel: t("Supprimer"),
        danger: true,
      })
    )
      ranks({ action: "delete", id: rank.id }, t("Rang supprimé"));
  } else ranks({ action: "move", id: rank.id, direction: choice.f }, t("Ordre changé"));
}

// Les groupes : en créer, et le menu de chacun.
function bindGroups(context) {
  const { cloud, reload, act } = context;
  $("#cloud-group").onclick = async () => {
    const name = await confirmAction({
      title: t("Nouveau groupe"),
      text: t("Par exemple : Fablab, Famille…"),
      field: "",
      confirmLabel: t("Créer"),
    });
    if (name && (await act("/api/cloud/groups", { name }, t`Groupe « ${name} » créé`))) reload();
  };
  content.querySelectorAll("[data-group]").forEach((element) =>
    element.addEventListener("click", () =>
      groupMenu(
        cloud.groups.find((item) => item.id === element.dataset.group),
        context,
      ),
    ),
  );
}

// Le menu d'un groupe : voir les membres, en ajouter, en retirer, le supprimer.
async function groupMenu(item, { cloud, reload, act }) {
  const names = item.members.map((id) => (cloud.accounts.find((item) => item.id === id) || { name: id }).name);
  if (item.id === cloud.all)
    return confirmAction({
      title: t("Tous les membres"),
      text: names.join(", ") || t("Personne pour l'instant."),
      confirmLabel: "OK",
    });
  const choice = await chooseFromMenu(item.id, [
    { text: t("Ajouter quelqu'un"), f: "add" },
    ...(names.length ? [{ text: t("Retirer quelqu'un"), f: "remove" }] : []),
    { text: t("Supprimer le groupe"), f: "delete", danger: true },
  ]);
  if (!choice) return;
  if (choice.f === "delete") {
    if (
      !(await confirmAction({
        title: t`Supprimer le groupe ${item.id} ?`,
        text: t(
          "Les comptes et les fichiers restent. Ses membres perdent l'accès aux dossiers communs donnés à ce groupe.",
        ),
        confirmLabel: t("Supprimer"),
        danger: true,
      }))
    )
      return;
    if (await act("/api/cloud/groups", { name: item.id, delete: true }, t("Groupe supprimé"))) reload();
    return;
  }
  const member = choice.f === "add";
  const list = cloud.accounts.filter(
    (entry) => entry.state !== "pending" && item.members.includes(entry.id) !== member,
  );
  if (!list.length) return toast(member ? t("Tout le monde en fait déjà partie.") : t("Personne à retirer."));
  const entry = await chooseFromMenu(
    member ? t`Ajouter à ${item.id}` : t`Retirer de ${item.id}`,
    list.map((item) => ({ text: `${item.name} (${item.id})`, id: item.id })),
  );
  if (
    entry &&
    (await act(
      `/api/cloud/accounts/${encodeURIComponent(entry.id)}`,
      { action: "group", group: item.id, inside: member },
      t("C'est fait"),
    ))
  )
    reload();
}
