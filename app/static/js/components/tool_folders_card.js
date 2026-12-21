// Les dossiers des outils (Réglages › Serveur, et la carte Rangement de Papiers) : où chacun range ses
// fichiers, et « Déplacer… » qui emmène tout le dossier ailleurs, comme on déplace le dossier d'un service de fichiers en ligne.
// Jabba copie, vérifie, puis l'ancien part à la corbeille ; l'outil suit tout seul (services/tool_folders.py).
//
// Sommaire :
//   partagé : toolFoldersCard(), folderRowHtml(entry), moveFolder(entry, reload), watchMoves(entries, reload)
//   interne : pretty, progressHtml
import { confirmAction, toast } from "./dialogs.js";
import { pickFolder } from "./folder_picker.js";
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { formatBytes } from "../core/format.js";
import { t } from "../core/i18n.js";

const pretty = (path) => path.split("/").filter(Boolean).join(" › ");

function progressHtml(job) {
  if (!job) return "";
  if (job.state === "failed") return `<p class="note">⚠️ ${escapeHtml(t`Déménagement raté : ${job.error}`)}</p>`;
  if (job.state === "done") return `<p class="note">✅ ${escapeHtml(t("Déménagé."))}</p>`;
  const share = job.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : 0;
  const size = job.total ? ` · ${formatBytes(job.done)} / ${formatBytes(job.total)}` : "";
  return `<p class="note">${escapeHtml(t`Déménagement vers ${pretty(job.to)}…`)}${size}</p>
    <progress max="100" value="${share}" aria-label="${escapeHtml(t("Avancement du déménagement"))}"></progress>`;
}

export function folderRowHtml(entry) {
  const moving = entry.job?.state === "copying";
  const where = entry.path
    ? `<a href="#/fichiers?chemin=${encodeURIComponent(entry.path)}">${escapeHtml(pretty(entry.path))}</a>`
    : escapeHtml(t("pas encore choisi (dans l'outil)"));
  return `<div class="tool-folder" data-folder="${escapeHtml(entry.id)}"><div class="title-with-action">
      <div><strong>${escapeHtml(entry.name)}</strong><p class="note">${where}</p></div>
      <button class="btn btn-small" type="button" data-move="${escapeHtml(entry.id)}"${moving || !entry.path ? " disabled" : ""}>${escapeHtml(t("Déplacer…"))}</button></div>
    ${progressHtml(entry.job)}</div>`;
}

/** Choisir où il va, confirmer, lancer ; l'avancement s'affiche ensuite dans sa ligne. */
export async function moveFolder(entry, reload) {
  const name = entry.path.split("/").filter(Boolean).pop();
  const parent = await pickFolder({
    title: t`Où mettre « ${name} » ?`,
    confirmLabel: t("Mettre ici"),
    start: entry.path.split("/").slice(0, -1).join("/") || "/", // on part de là où il est
    excluded: [entry.path],
  });
  if (!parent) return;
  const ok = await confirmAction({
    title: t`Déménager « ${entry.name} » ?`,
    text: t`« ${name} » et tout ce qu'il contient vont dans « ${pretty(parent) || "/"} ». L'outil suit tout seul ; l'ancien dossier part à la corbeille une fois la copie vérifiée.`,
    confirmLabel: t("Déménager"),
  });
  if (!ok) return;
  try {
    await api(`/api/tool-folders/${encodeURIComponent(entry.id)}/move`, { method: "POST", json: { parent } });
    toast(t("Déménagement lancé"));
  } catch (error) {
    toast(error.message, true);
  }
  reload();
}

/** Tant qu'un déménagement tourne, la carte se met à jour toute seule (toutes les 2 secondes). */
export function watchMoves(entries, reload, anchor) {
  if (entries.some((entry) => entry.job?.state === "copying")) setTimeout(() => anchor.isConnected && reload(), 2000);
}

export async function toolFoldersCard() {
  const card = $("#dossiers-outils");
  if (!card) return;
  const { folders } = await api("/api/tool-folders");
  card.innerHTML = t`<h2>Dossiers des outils</h2>
    <p class="note">Où chaque outil range ses fichiers. « Déplacer… » emmène tout le dossier ailleurs (un autre disque, un autre dossier) : l'outil suit tout seul, rien n'est perdu.</p>
    ${folders.length ? folders.map(folderRowHtml).join("") : `<p class="note">${t("Aucun outil n'a encore de dossier.")}</p>`}`;
  const reload = () => toolFoldersCard().catch(() => {});
  card.querySelectorAll("[data-move]").forEach((button) => {
    button.onclick = () =>
      moveFolder(
        folders.find((entry) => entry.id === button.dataset.move),
        reload,
      );
  });
  watchMoves(folders, reload, card);
}
