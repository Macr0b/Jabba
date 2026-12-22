// « Copier sur une clé » : une clé USB branchée sur le serveur reçoit une copie vérifiée de dossiers choisis.
// Comme Time Machine : un bouton, la date de la dernière copie en vue, et « Débrancher » à la fin. Dans
// l'écran Photos (le dossier Photos coché d'office), dans Fichiers (menu d'un dossier) et dans « À imprimer »
// (une sélection, dans son propre dossier de la clé, refait à chaque fois). Rien n'est jamais effacé des
// copies de sécurité ; seul ce qui manque ou a changé est copié (services/photos_key.py).
//
// Sommaire :
//   partagé : renderKeyCopy(place, folders), openKeyCopy(folders, selection, onClose)
//   interne : keyHtml, jobHtml, follow, foldersHtml, selectionHtml, render
import { dialogElement, dialogForm, toast } from "./dialogs.js";
import { pickFolder } from "./folder_picker.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { formatBytes, timeAgo } from "../core/format.js";
import { t } from "../core/i18n.js";

function keyHtml(key) {
  const last = key.last
    ? t`Dernière copie : ${timeAgo(key.last.t)} (${key.last.files} fichier(s))`
    : t("Jamais copié sur cette clé");
  return `<label class="key-choice"><input type="radio" name="key" value="${escapeHtml(key.name)}">
    <span><strong>${escapeHtml(key.name)}</strong> <span class="note">${escapeHtml(t`${formatBytes(key.free)} libres`)} · ${escapeHtml(last)}</span></span></label>`;
}

function jobHtml(job) {
  if (job.state === "copying") {
    const percent = job.total ? Math.round((100 * job.done) / job.total) : 100;
    return t`<p>⏳ Copie sur « ${escapeHtml(job.disk)} » : ${job.files} / ${job.count} fichier(s), ${percent} %</p><progress max="100" value="${percent}"></progress>`;
  }
  if (job.state === "verifying")
    return t`<p>🔎 Vérification : chaque fichier copié est relu (${job.verified} / ${job.count})</p><progress max="${job.count || 1}" value="${job.verified}"></progress>`;
  if (job.state === "done")
    return t`<p class="key-done">✅ Copie vérifiée sur « ${escapeHtml(job.disk)} » : ${job.files} fichier(s) copié(s), le reste était déjà à jour.</p>`;
  if (job.state === "failed") return t`<p class="key-failed">⚠️ Copie arrêtée : ${escapeHtml(job.error || "")}</p>`;
  return "";
}

/** Suit la copie en cours jusqu'à la fin, puis redessine. */
function follow(place, folders) {
  const timer = setInterval(async () => {
    if (!place.isConnected) return clearInterval(timer);
    const data = await api("/api/photos/keys").catch(() => null);
    if (!data) return;
    const zone = place.querySelector("[data-key-job]");
    if (zone) zone.innerHTML = jobHtml(data.job);
    if (!["copying", "verifying"].includes(data.job.state)) {
      clearInterval(timer);
      render(place, folders, data);
    }
  }, 1000);
}

// Les dossiers à copier (copie de sécurité).
function foldersHtml(place, folders) {
  return t`<fieldset class="key-list"><legend>${escapeHtml(t("Quels dossiers ?"))}</legend>
      ${folders.map((folder) => `<label class="key-choice"><input type="checkbox" name="folder" value="${escapeHtml(folder)}" checked> <span>${escapeHtml(folder.replace(/^\//, "").replaceAll("/", " › "))}</span></label>`).join("")}
      ${place.dataset.fixed ? "" : t`<button class="btn btn-small" type="button" data-key-add>Ajouter un dossier…</button>`}</fieldset>
    <p class="note">La première fois, tout est copié ; ensuite, seulement ce qui manque. Chaque fichier copié est relu. Rien n'est jamais effacé de la clé, qui reste lisible sur n'importe quel ordinateur.</p>`;
}

// Une sélection à imprimer (pages/photos_print.js) : son dossier sur la clé, refait à chaque fois.
function selectionHtml(selection) {
  return t`<p>La sélection « ${escapeHtml(selection.name)} » va dans le dossier <strong>Jabba - À imprimer › ${escapeHtml(selection.name)}</strong> de la clé, prête pour la borne de tirage.</p>
    <p class="note">Les photos y sont en JPEG, le nombre de tirages en tête du nom (« 3 ex - … »). Ce dossier est refait à chaque copie ; le reste de la clé n'est pas touché.</p>`;
}

async function render(place, folders, data) {
  data = data || (await api("/api/photos/keys"));
  const running = ["copying", "verifying"].includes(data.job.state);
  const done = data.job.state === "done" && data.keys.some((key) => key.name === data.job.disk);
  place.innerHTML = t`
    <div data-key-job>${jobHtml(data.job)}</div>
    ${done && data.job.disk !== "Clé de démo" ? t`<p><button class="btn" type="button" data-eject="${escapeHtml(data.job.disk)}">Débrancher « ${escapeHtml(data.job.disk)} » en sécurité</button></p>` : ""}
    ${
      data.keys.length
        ? `<fieldset class="key-list"><legend>${escapeHtml(t("Sur quelle clé ?"))}</legend>${data.keys.map(keyHtml).join("")}</fieldset>`
        : t`<p class="note">Branche une clé USB (ou un disque) sur le serveur : elle apparaît ici en quelques secondes.</p><p><button class="btn btn-small" type="button" data-key-refresh>Regarder de nouveau</button></p>`
    }
    ${place.selection ? selectionHtml(place.selection) : foldersHtml(place, folders)}
    <div class="actions"><button class="btn" type="button" data-key-start${running || !data.keys.length ? " disabled" : ""}>Copier</button></div>`;
  const first = place.querySelector('input[name="key"]');
  if (first) first.checked = true;
  place.querySelector("[data-key-refresh]")?.addEventListener("click", () => render(place, folders));
  place.querySelector("[data-key-add]")?.addEventListener("click", async () => {
    const chosen = await pickFolder({ title: t("Quel dossier copier ?"), confirmLabel: t("Copier ce dossier") });
    if (chosen && !folders.includes(chosen)) render(place, [...folders, chosen], data);
  });
  place.querySelector("[data-eject]")?.addEventListener("click", async (event) => {
    try {
      await api(`/api/disks/${encodeURIComponent(event.target.dataset.eject)}/eject`, { method: "POST" });
      toast(t("Tu peux débrancher la clé"));
      render(place, folders);
    } catch (error) {
      toast(error.message, true);
    }
  });
  place.querySelector("[data-key-start]").onclick = async () => {
    const disk = place.querySelector('input[name="key"]:checked')?.value;
    const chosen = [...place.querySelectorAll('input[name="folder"]:checked')].map((input) => input.value);
    try {
      const job = place.selection
        ? await api(`/api/photos/print/${encodeURIComponent(place.selection.id)}/key`, {
            method: "POST",
            json: { disk },
          })
        : await api("/api/photos/keys/copy", { method: "POST", json: { disk, folders: chosen } });
      place.querySelector("[data-key-job]").innerHTML = jobHtml(job);
      place.querySelector("[data-key-start]").disabled = true;
      follow(place, chosen);
    } catch (error) {
      toast(error.message, true);
    }
  };
  if (running) follow(place, folders);
}

export function renderKeyCopy(place, folders) {
  return render(place, folders).catch((error) => {
    place.innerHTML = `<p class="note">${escapeHtml(error.message)}</p>`;
  });
}

/** Depuis Fichiers : la même chose dans une fenêtre, pour les dossiers choisis. Depuis « À imprimer » :
 *  `selection` = {id, name}, la sélection à mettre sur la clé. */
export function openKeyCopy(folders, selection = null, onClose = null) {
  dialogElement.onclose = onClose; // l'écran qui l'a ouverte se met à jour (« sur la clé le … »)
  dialogForm.innerHTML = t`<h2>Copier sur une clé</h2><div data-key-copy></div>
    <div class="actions"><button class="btn" value="close" type="submit" formnovalidate>Fermer</button></div>`;
  dialogElement.returnValue = "";
  dialogElement.showModal();
  const place = dialogForm.querySelector("[data-key-copy]");
  place.dataset.fixed = "1"; // la fenêtre de choix de dossier prendrait la place de celle-ci
  place.selection = selection;
  renderKeyCopy(place, folders);
}
