// Écran Disques : disques branchés, lecture seule ou écriture, arrêt quand il ne sert pas, éjection.
//
// Sommaire :
//   partagé : pages.disques (écran)
//   interne : partitionsHtml, bindSleep, disksRefresh, followChanges, diskCardHtml, bindDiskButtons, changeMode,
//             forgetDisk, ejectDisk (la carte Santé des disques : components/disk_health_card.js ; le miroir :
//             components/mirror_card.js)
import { encryptionCardHtml, loadEncryptionCard } from "../components/data_lock_card.js";
import { sleepStateHtml } from "../components/disk_wakes.js";
import { confirmAction, dialogElement, toast } from "../components/dialogs.js";
import { diskHealthCard } from "../components/disk_health_card.js";
import { loadMirrorCard, mirrorCardHtml } from "../components/mirror_card.js";
import { bayLedsCardHtml, loadBayLedsCard } from "../components/bay_leds_card.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes, formatPercent } from "../core/format.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { loadingHtml } from "../core/tasks.js";
import { t } from "../core/i18n.js";

/** Les lignes des partitions d'un disque (nom, usage, réglages des disques de Jabba). */
function partitionsHtml(partitions) {
  return partitions
    .map(
      (item) => `
  <div class="section-part">
    <div><strong>${escapeHtml(item.label || item.name)}</strong> <span class="note">· ${escapeHtml(item.type || "?")} · ${formatBytes(item.size)}</span><div class="note">${escapeHtml(item.role)}${item.mount && item.role !== item.mount ? " · " + escapeHtml(item.mount) : ""}</div></div>
    <div class="note">${item.usage ? formatBytes(item.usage.used) + t(" utilisés") : ""}</div>
    ${item.usage ? `<div class="gauge"><span style="width:${formatPercent(item.usage)}%"></span></div>` : ""}
    ${
      item.jabba_disk
        ? t`<div class="disk-settings">
      <label class="setting-row"><span><strong>Écriture autorisée</strong><br><span class="note">${item.jabba_disk.writable ? t("On peut ajouter et modifier des fichiers. Éjecte avant de débrancher.") : t("Lecture seule : tu peux débrancher à tout moment.")}</span></span>
        <button class="switch" role="switch" aria-checked="${item.jabba_disk.writable}" data-mode="${escapeHtml(item.jabba_disk.name)}"><span></span></button></label>
      <label class="setting-row"><span><strong>S'arrêter quand il ne sert pas</strong><br><span class="note">${item.jabba_disk.sleeps ? t("Après 20 minutes sans servir : moins de courant, de chaleur et d'usure. Le premier accès suivant attend 3 à 5 s.") : t("Toujours allumé. Certains boîtiers USB refusent l'arrêt : Jabba essaie, et te le dit.")}</span></span>
        <button class="switch" role="switch" aria-checked="${!!item.jabba_disk.sleeps}" data-sleep="${escapeHtml(item.jabba_disk.name)}"><span></span></button></label>
      ${sleepStateHtml(item.jabba_disk.sleep)}
      <div class="actions"><button class="btn" data-eject="${escapeHtml(item.jabba_disk.name)}">Éjecter</button>
      ${item.jabba_disk.auto ? t`<button class="btn btn-danger" data-forget="${escapeHtml(item.jabba_disk.name)}">Oublier ce disque</button>` : ""}</div>
    </div>`
        : ""
    }
    ${item.forgotten ? t`<div class="disk-settings"><span class="note">Disque oublié : il n'est plus ajouté tout seul.</span><button class="btn" data-resume="${escapeHtml(item.forgotten)}">Utiliser ce disque</button></div>` : ""}
    ${item.unreadable && !item.mount ? t`<div class="disk-settings"><span class="note">Format ${escapeHtml(item.unreadable)} : illisible par le serveur. Pour l'utiliser ici, reformate-le en exFAT depuis le Mac (Utilitaire de disque).</span></div>` : ""}
  </div>`,
    )
    .join("");
}

/** « S'arrêter quand il ne sert pas » : l'essai (arrêt, puis « dors-tu ? ») avant d'enregistrer. */
function bindSleep() {
  content.querySelectorAll("[data-sleep]").forEach((element) =>
    element.addEventListener("click", async () => {
      const name = element.dataset.sleep;
      const on = element.getAttribute("aria-checked") !== "true";
      element.disabled = true;
      if (on) toast(t`Essai : ${name} s'arrête…`);
      try {
        await api(`/api/disks/${encodeURIComponent(name)}/sleep`, { method: "POST", json: { on } });
        toast(on ? t`${name} s'est arrêté : il s'arrêtera seul après 20 minutes sans servir` : t`${name} reste allumé`);
      } catch (error) {
        toast(error.message, true);
      }
      pages.disques().catch(showError);
    }),
  );
}

let disksRefresh = 0;

/** Un disque qu'on branche apparaît tout seul : on regarde toutes les 10 secondes si la liste a changé. */
function followChanges(tick, fingerprint) {
  setTimeout(async function follow() {
    if (tick !== disksRefresh || !location.hash.startsWith("#/disques")) return;
    if (dialogElement.open) return setTimeout(follow, 10000);
    try {
      if (JSON.stringify(await api("/api/disks")) !== fingerprint) return pages.disques().catch(showError);
    } catch (_) {
      /* on réessaie */
    }
    setTimeout(follow, 10000);
  }, 10000);
}

function diskCardHtml(item) {
  const visible = item.partitions.filter((part) => !part.technical);
  const technical = item.partitions.filter((part) => part.technical);
  const parts = item.partitions.length
    ? partitionsHtml(visible) +
      (technical.length
        ? t`<details class="technical-parts"><summary class="note">Partitions techniques (${technical.length}) : on n'y touche pas</summary>${partitionsHtml(technical)}</details>`
        : "")
    : t`<div class="note section-part">Aucune partition lisible</div>`;
  return `<article class="card pad disk">
        <div class="header"><div><h2>${escapeHtml(item.title || item.model || item.name)}</h2><div class="note">${escapeHtml(item.genre || "")} · ${formatBytes(item.size)}${item.model ? " · " + escapeHtml(item.model) : ""}</div></div></div>
        <div class="section-parts">${parts}</div>
      </article>`;
}

/** Un bouton de disque : son geste (qui renvoie false si on a dit non), puis l'écran se redessine. */
function bindDiskButtons(selector, act) {
  content.querySelectorAll(selector).forEach((element) =>
    element.addEventListener("click", async () => {
      try {
        if ((await act(element)) === false) return;
      } catch (error) {
        toast(error.message, true);
      }
      pages.disques().catch(showError);
    }),
  );
}

async function changeMode(element) {
  const name = element.dataset.mode;
  const writable = element.getAttribute("aria-checked") !== "true";
  const asked =
    !writable ||
    (await confirmAction({
      title: t`Autoriser l'écriture sur ${name} ?`,
      text: t(
        "Tu pourras ajouter et modifier des fichiers depuis l'appli, Nextcloud et ton ordinateur. Avant de débrancher le disque, il faudra cliquer sur « Éjecter ». Jellyfin, lui, reste en lecture seule.",
      ),
      confirmLabel: t("Autoriser"),
    }));
  if (!asked) return false;
  element.disabled = true;
  await api(`/api/disks/${encodeURIComponent(name)}/mode`, { method: "POST", json: { writable } });
  toast(writable ? t`${name} : écriture autorisée` : t`${name} : lecture seule`);
}

async function forgetDisk(element) {
  const name = element.dataset.forget;
  const asked = await confirmAction({
    title: t`Oublier ${name} ?`,
    text: t(
      "Il disparaît de l'appli, de Nextcloud et de Jellyfin, et ne sera plus ajouté tout seul quand tu le branches. Son contenu n'est pas touché.",
    ),
    confirmLabel: t("Oublier"),
    danger: true,
  });
  if (!asked) return false;
  await api(`/api/disks/${encodeURIComponent(name)}/forget`, { method: "POST" });
  toast(t`${name} oublié`);
}

async function ejectDisk(element) {
  const name = element.dataset.eject;
  element.disabled = true;
  element.textContent = t("Éjection…");
  await api(`/api/disks/${encodeURIComponent(name)}/eject`, { method: "POST" });
  await confirmAction({
    title: t`Tu peux débrancher ${name}`,
    text: t("Toutes les copies sont terminées. Rebranché, il reviendra tout seul."),
    confirmLabel: "OK",
  });
}

pages.disques = async () => {
  const tick = ++disksRefresh;
  if (!content.querySelector(".disk"))
    content.innerHTML = t`<div class="header"><div><h1>Disques</h1></div></div>${loadingHtml()}`;
  const disks = await api("/api/disks");
  followChanges(tick, JSON.stringify(disks));
  content.innerHTML = t`
    <div class="header"><div><h1>Disques</h1><p class="subtitle">Ce qui est branché sur le serveur</p></div>
      <div class="actions"><button class="btn" id="refresh">Actualiser</button></div></div>
    <section class="card pad" id="disk-health"><h2>Santé des disques</h2><div class="skeleton" style="margin-top:10px"></div></section>
    ${mirrorCardHtml()}
    ${bayLedsCardHtml()}
    ${encryptionCardHtml()}
    <div class="grid g2">${disks.map(diskCardHtml).join("")}</div>
    <p class="note">Branche un disque USB : il apparaît tout seul en quelques secondes, en lecture seule, dans Fichiers, Nextcloud et Jellyfin. <a href="#/aide?f=disks">Le Guide</a> dit le reste (formats, écriture, éjection).</p>`;
  $("#refresh").onclick = () => pages.disques().catch(showError);
  loadEncryptionCard();
  loadMirrorCard().catch(() => $("#mirror-card")?.remove());
  loadBayLedsCard().catch(() => $("#bay-leds-card")?.remove());
  diskHealthCard().catch((error) => {
    const element = $("#disk-health");
    if (element) element.innerHTML = t`<h2>Santé des disques</h2><p class="note">${escapeHtml(error.message)}</p>`;
  });
  bindSleep();
  bindDiskButtons("[data-mode]", changeMode);
  bindDiskButtons("[data-forget]", forgetDisk);
  bindDiskButtons("[data-eject]", ejectDisk);
  content.querySelectorAll("[data-resume]").forEach((element) =>
    element.addEventListener("click", async () => {
      try {
        await api("/api/disks/resume", { method: "POST", json: { uuid: element.dataset.resume } });
        toast(t("Le disque sera ajouté dans quelques secondes"));
      } catch (error) {
        toast(error.message, true);
      }
      setTimeout(() => pages.disques().catch(showError), 4000);
    }),
  );
};
