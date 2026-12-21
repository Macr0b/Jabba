// Écran Sauvegardes : réglages, copies, restauration.
//
// Sommaire :
//   partagé : pages.sauvegardes (écran)
//   interne : backupFollower, showPassphrase, backupStateHtml, snapshotList, ROOT_NAMES, browseSnapshot, diskPickerHtml,
//             whatHtml, showSetUp, lastBackupHtml, settingsCardHtml, bindSettings, changeDisk
import { bindDrill, drillHtml } from "../components/backup_drill_card.js";
import { confirmAction, dialogForm, dialogElement, toast } from "../components/dialogs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { shortDuration, timeOf, timeAgo, dayOf, formatBytes, formatWhen } from "../core/format.js";
import { pages } from "../core/pages.js";
import { showError } from "../core/router.js";
import { state } from "../core/state.js";
import { loadingHtml } from "../core/tasks.js";
import { t } from "../core/i18n.js";

let backupFollower = null;

async function showPassphrase(passphrase, first) {
  await new Promise((resolve) => {
    dialogForm.innerHTML = t`<h2>${first ? t("La clé de tes sauvegardes") : t("Phrase de passe des sauvegardes")}</h2>
      <p>Tes sauvegardes sont chiffrées avec cette phrase. <strong>Sans elle, personne ne peut les relire, toi non plus</strong>, par exemple si le serveur est perdu et qu'il faut tout récupérer sur un autre ordinateur.</p>
      <p>${first ? t("Elle ne sera plus affichée d'elle-même : enregistre-la maintenant dans l'app Mots de passe et note-la sur papier, rangée ailleurs que le disque.") : t("Garde-la dans l'app Mots de passe et sur papier.")}</p>
      <p class="recovery-code">${escapeHtml(passphrase)}</p>
      <div class="actions"><button class="btn" type="button" id="copy-passphrase">Copier</button><button class="btn btn-primary" value="ok" type="submit">C'est noté</button></div>`;
    dialogElement.onclose = () => resolve();
    dialogElement.showModal();
    $("#copy-passphrase").onclick = async () => {
      try {
        await navigator.clipboard.writeText(passphrase);
        toast(t("Phrase copiée"));
      } catch (_) {
        toast(t("Copie impossible : sélectionne la phrase à la main."), true);
      }
    };
  });
}

function backupStateHtml(item) {
  if (item.in_progress)
    return t`<span class="badge p-warn">En cours</span> <span class="note">depuis ${timeOf(item.since)}</span>`;
  const result = item.last;
  if (!result) return t`<span class="badge p-grey">Pas encore faite</span>`;
  if (!result.ok)
    return t`<span class="badge p-red">Échouée</span> <span class="note">${escapeHtml(timeAgo(result.end))}</span><br><span style="color:var(--rouge)">${escapeHtml(result.error)}</span>`;
  return t`<span class="badge p-ok">Réussie</span> <span class="note">${escapeHtml(timeAgo(result.end))} à ${timeOf(result.end)}, en ${shortDuration(result.duration)}</span>${result.warning ? `<br><span class="note">${escapeHtml(result.warning)}</span>` : ""}`;
}

pages.sauvegardes = async () => {
  if (backupFollower) {
    clearTimeout(backupFollower);
    backupFollower = null;
  }
  content.innerHTML = t`<div class="header"><div><h1>Sauvegardes</h1></div></div>${loadingHtml()}`;
  const data = await api("/api/backups");
  const superAdmin = state.admin && state.admin.rank === "super";
  if (!data.ready) return showSetUp(data, superAdmin);
  content.innerHTML = t`
    <div class="header"><div><h1>Sauvegardes</h1><p class="subtitle">${data.active ? t`Chaque nuit à ${escapeHtml(data.starts || data.hour)}, vers ${escapeHtml(data.disk)}` : t("En pause")}</p></div>
      <div class="actions"><button class="btn btn-primary" id="backup-start"${data.in_progress || !data.plugged ? " disabled" : ""}>${data.in_progress ? t("Sauvegarde en cours…") : t("Sauvegarder maintenant")}</button></div></div>
    ${data.plugged ? "" : t`<div class="banner"><span>Le disque ${escapeHtml(data.disk)} n'est pas branché. ${data.active ? t("La sauvegarde partira toute seule dès qu'il reviendra.") : ""}</span></div>`}
    <div class="grid g2">
      ${lastBackupHtml(data)}
      ${settingsCardHtml(data, superAdmin)}
    </div>
    ${drillHtml(data)}
    <section class="card pad" id="backup-copies" style="margin-top:16px"><div class="card-header"><h2>Retrouver un fichier</h2></div>
      <p class="note" style="margin:8px 0 12px">Choisis une date, puis le fichier ou le dossier à récupérer. Il revient dans <strong>Mes dossiers › Restaurations</strong> : rien n'est remplacé.</p>
      <div class="actions"><button class="btn" id="backup-show"${data.plugged ? "" : " disabled"}>Voir les sauvegardes</button></div>
    </section>`;
  bindDrill(() => pages.sauvegardes().catch(showError));
  $("#backup-start").onclick = async () => {
    try {
      await api("/api/backups/launch", { method: "POST" });
      toast(t("Sauvegarde lancée"));
    } catch (error) {
      toast(error.message, true);
    }
    pages.sauvegardes().catch(showError);
  };
  $("#backup-show").onclick = () => snapshotList().catch((entry) => toast(entry.message, true));
  if (data.in_progress)
    backupFollower = setTimeout(() => {
      if (location.hash.startsWith("#/sauvegardes")) pages.sauvegardes().catch(showError);
    }, 5000);
  if (!superAdmin) return;
  bindSettings(data);
};

async function snapshotList() {
  const element = $("#backup-copies");
  element.innerHTML = t`<h2>Retrouver un fichier</h2>${loadingHtml(2)}`;
  const { copies: snapshots } = await api("/api/backups/history");
  element.innerHTML = t`<div class="card-header"><h2>Retrouver un fichier</h2></div>
    <p class="note" style="margin:8px 0 12px">${snapshots.length ? t("Choisis la date de la copie.") : t("Aucune sauvegarde pour l'instant.")}</p>
    <div class="backup-list">${snapshots.map((item) => `<button class="backup-row" data-copy="${escapeHtml(item.id)}"><span><strong>${escapeHtml(formatWhen(item.date))}</strong> <span class="note">${escapeHtml(new Date(item.date).toLocaleString("fr-FR", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" }))}</span></span><span>›</span></button>`).join("")}</div>`;
  element.querySelectorAll("[data-copy]").forEach((element) =>
    element.addEventListener("click", () => {
      const item = snapshots.find((item) => item.id === element.dataset.copy);
      browseSnapshot(item, null).catch((entry) => toast(entry.message, true));
    }),
  );
}

const ROOT_NAMES = {
  "/srv/data": t("Fichiers"),
  "/opt/stacks": t("Réglages des outils"),
  "/etc": t("Réglages du serveur"),
};
async function browseSnapshot(item, path) {
  const element = $("#backup-copies");
  const date = new Date(item.date).toLocaleString("fr-FR", {
    day: "numeric",
    month: "long",
    hour: "2-digit",
    minute: "2-digit",
  });
  const root = path && item.paths.find((result) => path === result || path.startsWith(result + "/"));
  let entries;
  if (!path) entries = item.paths.map((result) => ({ name: ROOT_NAMES[result] || result, path: result, folder: true }));
  else {
    element.querySelector(".backup-list").innerHTML = '<div class="skeleton"></div>';
    entries = (await api(`/api/backups/browse?id=${encodeURIComponent(item.id)}&path=${encodeURIComponent(path)}`))
      .items;
  }
  const parts = [];
  if (root) {
    parts.push([ROOT_NAMES[root] || root, root]);
    let accumulator = root;
    for (const value of path.slice(root.length).split("/").filter(Boolean)) {
      accumulator += "/" + value;
      parts.push([value, accumulator]);
    }
  }
  element.innerHTML = t`<div class="card-header"><h2>Copie du ${escapeHtml(date)}</h2><button class="btn btn-small" id="backup-dates">Autre date</button></div>
    <div class="breadcrumb" style="margin:10px 0"><a href="#" data-go="">Début</a>${parts.map(([item, value]) => `<span class="sep">›</span><a href="#" data-go="${escapeHtml(value)}">${escapeHtml(item)}</a>`).join("")}</div>
    <div class="backup-list">${
      entries
        .map(
          (item) => `<div class="backup-row">
        ${item.folder ? `<a href="#" data-go="${escapeHtml(item.path)}"><strong>${escapeHtml(item.name)}</strong></a>` : `<span>${escapeHtml(item.name)} <span class="note">${formatBytes(item.size)}</span></span>`}
        ${path ? t`<button class="btn btn-small" data-restore="${escapeHtml(item.path)}">Récupérer</button>` : ""}</div>`,
        )
        .join("") || t('<p class="note">Dossier vide.</p>')
    }</div>`;
  $("#backup-dates").onclick = () => snapshotList().catch((entry) => toast(entry.message, true));
  element.querySelectorAll("[data-go]").forEach((element) =>
    element.addEventListener("click", (event) => {
      event.preventDefault();
      browseSnapshot(item, element.dataset.go || null).catch((entry) => toast(entry.message, true));
    }),
  );
  element.querySelectorAll("[data-restore]").forEach((element) =>
    element.addEventListener("click", async () => {
      const value = element.dataset.restore;
      const name = value.split("/").pop();
      if (
        !(await confirmAction({
          title: t`Récupérer « ${name} » ?`,
          text: t`Il revient tel qu'il était le ${date}, dans Mes dossiers › Restaurations. Rien n'est remplacé.`,
          confirmLabel: t("Récupérer"),
        }))
      )
        return;
      element.disabled = true;
      element.textContent = t("Récupération…");
      try {
        await api("/api/backups/restore", { method: "POST", json: { id: item.id, path: value } });
        toast(t`« ${name} » est dans Mes dossiers › Restaurations`);
        element.textContent = t("Récupéré");
      } catch (error) {
        toast(error.message, true);
        element.disabled = false;
        element.textContent = t("Récupérer");
      }
    }),
  );
}

// Le choix du disque des sauvegardes.
function diskPickerHtml(disks, selected) {
  return `<select id="backup-disk">${disks.map((item) => `<option value="${escapeHtml(item.name)}"${item.name === selected ? " selected" : ""}>${escapeHtml(item.name)}</option>`).join("")}</select>`;
}

// Ce qui part chaque nuit, et combien de copies on garde.
function whatHtml(keep) {
  return t`<p class="note" style="margin:8px 0">Chaque nuit, une copie chiffrée part sur le disque choisi : tes dossiers (sans les films ni les téléchargements, qui existent ailleurs), les réglages des outils avec leurs bases, et ceux du serveur. Seules les nouveautés prennent de la place. On garde les ${keep.days} derniers jours, ${keep.weeks} semaines et ${keep.months} mois.</p>`;
}

// Pas encore en route : choisir le disque, puis « Mettre en route ».
function showSetUp(data, superAdmin) {
  content.innerHTML = t`<div class="header"><div><h1>Sauvegardes</h1><p class="subtitle">Pas encore en route.</p></div></div>
    <section class="card pad"><h2>Mettre en route</h2>${whatHtml(data.keep)}
      <p class="note" style="margin:8px 0 14px">La copie est rangée dans un dossier caché du disque (<code>.sauvegardes-jabba</code>), à côté de ce qu'il contient déjà. Un disque en lecture seule n'est ouvert en écriture que le temps de la copie.</p>
      ${
        data.disks.length
          ? superAdmin
            ? t`<label class="note" for="backup-disk">Disque des sauvegardes</label>${diskPickerHtml(data.disks, data.disks[0].name)}
        <div class="actions" style="margin-top:14px"><button class="btn btn-primary" id="backup-enable">Mettre en route</button></div>`
            : t('<p class="note">Seul un super admin peut les mettre en route.</p>')
          : t(
              '<div class="banner"><span>Aucun disque externe : branche celui qui recevra les sauvegardes, il apparaîtra ici.</span></div>',
            )
      }
    </section>`;
  const button = $("#backup-enable");
  if (button)
    button.onclick = async () => {
      button.disabled = true;
      button.textContent = t("Mise en route…");
      try {
        const data = await api("/api/backups/enable", {
          method: "POST",
          json: { disk: $("#backup-disk").value },
        });
        if (data.phrase) await showPassphrase(data.phrase, true);
        toast(t("Sauvegardes en route : la première peut partir tout de suite"));
      } catch (error) {
        toast(error.message, true);
      }
      pages.sauvegardes().catch(showError);
    };
}

// La carte « Dernière sauvegarde ».
function lastBackupHtml(data) {
  const result = data.last_success;
  return t`<section class="card pad"><h2>Dernière sauvegarde</h2>
        <p style="margin:10px 0">${backupStateHtml(data)}</p>
        <dl class="keys">
          <dt>Dernière réussie</dt><dd>${result ? `${escapeHtml(dayOf(result.end))} à ${timeOf(result.end)}` : t("Aucune")}</dd>
          ${
            result && result.size != null
              ? t`<dt>Contenu</dt><dd>${formatBytes(result.size)} · ${(result.files || 0).toLocaleString("fr-FR")} fichiers</dd>
          <dt>Nouveautés copiées</dt><dd>${formatBytes(result.added)}${result.new_items != null ? t` <span class="note">(${result.new_items} nouveaux, ${result.modified_items} modifiés)</span>` : ""}</dd>`
              : ""
          }
          <dt>Prochaine</dt><dd>${data.next ? (data.next * 1000 - Date.now() < 86400000 ? (+(data.starts || data.hour).slice(0, 2) < 12 ? t("Cette nuit") : t("Aujourd'hui")) : escapeHtml(formatWhen(new Date(data.next * 1000).toISOString()))) + ` à ${escapeHtml(data.starts || data.hour)}` : t("En pause")}</dd>
        </dl>
      </section>`;
}

// La carte « Réglages » (le super admin seul les change).
function settingsCardHtml(data, superAdmin) {
  return t`<section class="card pad"><h2>Réglages</h2>${whatHtml(data.keep)}
        ${
          superAdmin
            ? t`
        <label class="setting-row"><span><strong>Sauvegarde chaque nuit</strong></span>
          <button class="switch" role="switch" aria-checked="${data.active}" id="backup-enabled" aria-label="Sauvegarde chaque nuit"><span></span></button></label>
        <label class="setting-row"><span><strong>Heure</strong><br><span class="note">Une sauvegarde manquée (serveur éteint, disque absent) part dès que possible.${data.starts && data.starts !== data.hour ? t` Cette heure tombe hors des <a href="#/reglages?r=serveur">heures de travail</a> : elle part à ${escapeHtml(data.starts)}.` : ""}</span></span>
          <input type="time" id="backup-time" value="${escapeHtml(data.hour)}" style="width:auto"></label>
        ${data.sources
          .map(
            (
              item,
            ) => `<label class="setting-row"><span><strong>${escapeHtml(item.name)}</strong><br><span class="note">${escapeHtml(item.detail)}</span></span>
          <button class="switch" role="switch" aria-checked="${item.active}" data-source="${escapeHtml(item.id)}" aria-label="${escapeHtml(item.name)}"><span></span></button></label>`,
          )
          .join("")}
        <label class="setting-row"><span><strong>Disque</strong></span><span style="min-width:140px">${diskPickerHtml(data.disks, data.disk)}</span></label>
        <div class="actions" style="margin-top:12px"><button class="btn" id="backup-passphrase">Revoir la phrase de passe</button></div>`
            : t`<p class="note">Seul un super admin peut changer ces réglages.</p>`
        }
      </section>`;
}

// Les réglages : chaque nuit, l'heure, le contenu, le disque, la phrase de passe.
function bindSettings(data) {
  const save = async (json, whatElse) => {
    try {
      await api("/api/backups/settings", { method: "POST", json });
      toast(whatElse);
    } catch (error) {
      toast(error.message, true);
    }
    pages.sauvegardes().catch(showError);
  };
  $("#backup-enabled").onclick = () =>
    save({ active: !data.active }, data.active ? t("Sauvegardes en pause") : t("Sauvegardes réactivées"));
  $("#backup-time").onchange = (event) =>
    event.target.value && save({ hour: event.target.value }, t`Chaque nuit à ${event.target.value}`);
  content
    .querySelectorAll("[data-source]")
    .forEach((element) =>
      element.addEventListener("click", () =>
        save(
          { sources: { [element.dataset.source]: element.getAttribute("aria-checked") !== "true" } },
          t("Contenu des sauvegardes changé"),
        ),
      ),
    );
  $("#backup-disk").onchange = (event) => changeDisk(event, data.disk);
  $("#backup-passphrase").onclick = async () => {
    try {
      const data = await api("/api/backups/passphrase", { method: "POST" });
      await showPassphrase(data.phrase, false);
    } catch (error) {
      toast(error.message, true);
    }
  };
}

// Changer de disque : les prochaines sauvegardes iront ailleurs.
async function changeDisk(event, current) {
  const name = event.target.value;
  if (
    !(await confirmAction({
      title: t`Sauvegarder sur ${name} ?`,
      text: t`Les prochaines sauvegardes iront sur ${name}. Celles déjà faites restent sur ${current}. La phrase de passe ne change pas.`,
      confirmLabel: t("Changer"),
    }))
  ) {
    event.target.value = current;
    return;
  }
  try {
    await api("/api/backups/enable", { method: "POST", json: { disk: name } });
    toast(t`Sauvegardes vers ${name}`);
  } catch (error) {
    toast(error.message, true);
  }
  pages.sauvegardes().catch(showError);
}
