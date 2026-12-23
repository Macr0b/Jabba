// Menu « ••• » des cartes de l'Établi : Redémarrer, Mettre à jour, Aide, Informations, et en dernier
// Désinstaller (en rouge). Aide et Informations s'ouvrent dans la carte elle-même (pas de fenêtre par-dessus).
//
// Sommaire :
//   partagé : toolMenuHtml, bindToolMenus, runToolAction
//   interne : PANELS, uninstall, removeLeftover
// AdGuard Home a en plus « Appareils » : le bloqueur de pubs, appareil par appareil (adblock_devices.js).
// Les outils dont Jabba a créé le compte ont « Identifiants » (tool_login.js) ; pour le super admin,
// « Accès » dit quels statuts et quels comptes peuvent ouvrir l'outil (tool_access.js). « Journaux » et
// « Configuration » montrent ce que Dockge montrait (tool_logs.js). « Réglages » : la mise à jour automatique de
// l'outil, et pour Vaultwarden et Time Machine les inscriptions et la place maximale (tool_settings.js).
// Ceux qui ont une page ont « Installer sur cet appareil » (install_as_app.js) ; Nextcloud a
// « Connecter un ordinateur ou un téléphone » (connect_device.js), son dossier synchronisé façon cloud de fichiers.
import { renderAdblockDevices } from "./adblock_devices.js";
import { renderConnectDevice } from "./connect_device.js";
import { bindMenus, menuHtml } from "./card_menu.js";
import { renderInstallAsApp } from "./install_as_app.js";
import { renderToolAccess } from "./tool_access.js";
import { renderToolSettings } from "./tool_settings.js";
import { renderToolLogin } from "./tool_login.js";
import { renderToolConfig, renderToolLogs } from "./tool_logs.js";
import { confirmAction, toast } from "./dialogs.js";
import { canUninstall, helpHtml, infoHtml, uninstallUrl } from "./tool_help.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { followTask } from "../core/tasks.js";

export function toolMenuHtml(item) {
  const entries = [];
  if (item.id === "adguard-home" && item.installed !== false && item.state)
    entries.push({ action: "devices", text: t("Appareils") });
  if (item.credentials && item.state) entries.push({ action: "credentials", text: t("Identifiants") });
  if (item.id === "nextcloud" && item.state && item.link)
    entries.push({ action: "connect", text: t("Connecter un ordinateur ou un téléphone") });
  if ((item.link && item.state && !item.system && item.id !== "nextcloud") || (item.app && item.installed))
    entries.push({ action: "install-app", text: t("Installer sur cet appareil") });
  if (item.editable && item.state && item.state !== "stopped" && !item.system)
    entries.push({ action: "restart", text: t("Redémarrer") });
  if (item.editable && item.state) entries.push({ action: "upgrade", text: t("Mettre à jour") });
  // Journaux et configuration : ce que Dockge montrait (tool_logs.js).
  if (item.folder && item.state) {
    entries.push({ action: "logs", text: t("Journaux") });
    if (state.admin?.rank === "super") entries.push({ action: "config", text: t("Configuration") });
  }
  // Réglages : la mise à jour automatique de l'outil, et pour Vaultwarden et Time Machine leurs réglages simples
  // (inscriptions, place maximale) : super admin (tool_settings.js).
  if (state.admin?.rank === "super" && item.state && item.editable)
    entries.push({ action: "settings", text: t("Réglages") });
  // Qui y a accès : super admin, pour un outil installé (ou un outil de l'appli ajouté).
  if (state.admin?.rank === "super" && (item.state || (item.built_in && item.installed)))
    entries.push({ action: "access", text: t("Accès") });
  entries.push({ action: "help", text: t("Aide") }, { action: "info", text: t("Informations") });
  if (item.installable !== false && canUninstall(item.id) && item.installed !== false)
    entries.push({ action: "uninstall", text: t("Désinstaller"), danger: true });
  if (item.leftover || item.custom) entries.push({ action: "remove-leftover", text: t("Désinstaller"), danger: true });
  return menuHtml(item.id, escapeHtml(t`Plus d'options pour ${item.name}`), entries);
}

/** Redémarrer ou mettre à jour un outil, après confirmation ; l'écran se recharge ensuite. */
export async function runToolAction(item, action, reload) {
  const texts = {
    restart: [t`Redémarrer ${item.name} ?`, t("Il sera indisponible quelques secondes."), t("Redémarrer")],
    upgrade: [
      t`Mettre à jour ${item.name} ?`,
      t("Il sera indisponible pendant la mise à jour (1 à 5 minutes). Ses réglages et ses fichiers sont gardés."),
      t("Mettre à jour"),
    ],
  }[action];
  if (!(await confirmAction({ title: texts[0], text: texts[1], confirmLabel: texts[2] }))) return;
  try {
    await followTask(await api(`/api/tools/${encodeURIComponent(item.id)}/${action}`, { method: "POST" }));
  } catch (error) {
    toast(error.message, true);
  }
  reload();
}

async function uninstall(item, reload) {
  const ok = await confirmAction({
    title: t`Désinstaller ${item.name} ?`,
    text: t(
      "L'outil est arrêté et retiré du serveur. Ses données (photos, mots de passe, sauvegardes, carnets) restent : le réinstaller les retrouve.",
    ),
    confirmLabel: t("Désinstaller"),
    danger: true,
  });
  if (!ok) return;
  try {
    const task = await api(uninstallUrl(item.id), { method: "POST" });
    if (task && task.id) await followTask(task);
    toast(t`${item.name} est désinstallé`);
    reload();
  } catch (error) {
    toast(error.message, true);
  }
}

// Un outil retiré de Jabba (ntfy, Homebox, Dockge) ou un outil à toi : retiré en entier, données comprises.
async function removeLeftover(item, reload) {
  const ok = await confirmAction({
    title: t`Désinstaller ${item.name} ?`,
    text: item.custom
      ? t`Il est arrêté et retiré du serveur avec son dossier /opt/stacks/${item.id} : ses données qui s'y trouvent sont supprimées. Ce qu'il range ailleurs (dans /srv par exemple) reste.`
      : t(
          "Cet outil ne fait plus partie de Jabba. Il est arrêté et retiré du serveur avec ses données et son adresse.",
        ),
    confirmLabel: t("Désinstaller"),
    danger: true,
  });
  if (!ok) return;
  try {
    await followTask(await api(`/api/workbench/${encodeURIComponent(item.id)}/remove-leftover`, { method: "POST" }));
    toast(t`${item.name} est désinstallé`);
    reload();
  } catch (error) {
    toast(error.message, true);
  }
}

// Les panneaux qui s'ouvrent dans la carte : l'action du menu → ce qui le remplit.
const PANELS = {
  devices: (panel) => renderAdblockDevices(panel),
  "install-app": renderInstallAsApp,
  connect: renderConnectDevice,
  access: renderToolAccess,
  credentials: renderToolLogin,
  logs: renderToolLogs,
  config: renderToolConfig,
  settings: renderToolSettings,
};

/** `items` : les outils affichés (ceux du serveur, ou ceux du catalogue), pour retrouver chaque carte. */
export function bindToolMenus(scope, items, versions, reload) {
  bindMenus(scope, async (action, id) => {
    const item = items.find((tool) => tool.id === id);
    if (!item) return;
    if (action === "uninstall") return uninstall(item, reload);
    if (action === "remove-leftover") return removeLeftover(item, reload);
    if (action === "restart" || action === "upgrade") return runToolAction(item, action, reload);
    const panel = scope.querySelector(`[data-panel="${CSS.escape(id)}"]`);
    if (!panel) return;
    if (!panel.hidden && panel.dataset.contenu === action) {
      panel.hidden = true;
      return;
    }
    if (PANELS[action]) {
      panel.dataset.contenu = action;
      panel.hidden = false;
      return PANELS[action](panel, item);
    }
    let usage = null;
    if (action === "info") {
      usage = await api("/api/tools-usage")
        .then((all) => all[id])
        .catch(() => null);
    }
    const known = (versions.tools || {})[id];
    panel.innerHTML = action === "help" ? helpHtml(id) : infoHtml(item, known && known.version, usage);
    panel.dataset.contenu = action;
    panel.hidden = false;
  });
}
