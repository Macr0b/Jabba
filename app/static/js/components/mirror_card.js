// Disques › Miroir : chaque fichier écrit sur deux disques (RAID de Linux). La carte n'apparaît que sur un serveur
// qui a un miroir. Elle dit si tout va bien, où en est la vérification du mois ou la reconstruction, et guide le
// remplacement d'un disque : retirer celui qui lâche, poser le neuf, l'ajouter (le serveur recopie tout dessus).
// Serveur : services/raid.py, services/raid_watch.py.
//
// Sommaire :
//   partagé : mirrorCardHtml(), loadMirrorCard()
//   interne : HEALTH, ROLES, memberHtml, progressHtml, checkHtml, replaceHtml, arrayHtml, bindMirror
import { api } from "../core/api.js";
import { $, escapeHtml } from "../core/dom.js";
import { formatBytes } from "../core/format.js";
import { t } from "../core/i18n.js";
import { state } from "../core/state.js";
import { confirmAction, toast } from "./dialogs.js";

const HEALTH = {
  ok: ["p-ok", t("Tout va bien")],
  checking: ["p-ok", t("Vérification en cours")],
  rebuilding: ["p-warn", t("Reconstruction")],
  degraded: ["p-red", t("Un disque manque")],
  failed: ["p-red", t("Hors service")],
};
const ROLES = { active: t("en service"), faulty: t("en panne"), spare: t("en attente"), unknown: "?" };

function memberHtml(member, array, canAct, bays, weakening = false) {
  const broken = member.role === "faulty";
  // « Retirer » : en vue seulement pour un disque en panne ; un disque sain se retire depuis « Un disque faiblit ? ».
  const retire =
    canAct && array.members.length > 1 && (broken || weakening)
      ? `<button class="btn btn-small" type="button" data-retire="${escapeHtml(member.partition)}" data-array="${escapeHtml(array.name)}">${escapeHtml(t("Retirer"))}</button>`
      : "";
  const bay = bays[member.disk] ? ` · ${t`baie ${bays[member.disk]}`}` : "";
  return `<li class="mirror-member${broken ? " broken" : ""}"><span><strong>${escapeHtml(member.disk + bay)}</strong>
    <span class="note">${escapeHtml(member.partition)} · ${escapeHtml(ROLES[member.role] || member.role)}</span></span>${retire}</li>`;
}

function progressHtml(array) {
  const progress = array.sync.progress;
  if (progress == null || !["check", "recover", "resync"].includes(array.sync.action)) return "";
  const what = array.sync.action === "check" ? t("Vérification") : t("Recopie sur le disque neuf");
  const percent = Math.round(progress * 100);
  return `<p class="note">${escapeHtml(what)} : ${percent} %</p><div class="gauge"><span style="width:${percent}%"></span></div>`;
}

function checkHtml(check) {
  if (!check) return "";
  if (check.done)
    return `<p class="note">${escapeHtml(t`Vérification du mois faite : ${check.mismatch || 0} écart(s).`)}</p>`;
  return `<p class="note">${escapeHtml(t("Vérification du mois : dans les heures de travail, sans gêner le reste (elle reprend où elle s'était arrêtée)."))}</p>`;
}

/** Le remplacement guidé : seulement quand il manque un disque (ou qu'on vient d'en retirer un). */
function replaceHtml(array, candidates, canAct) {
  if (!["degraded"].includes(array.health)) return "";
  const choices = candidates.length
    ? candidates
        .map(
          (disk) =>
            `<li><span><strong>${escapeHtml(disk.device)}</strong> <span class="note">${escapeHtml(disk.model || "")} · ${formatBytes(disk.size)}</span></span>
            ${canAct ? `<button class="btn btn-primary btn-small" type="button" data-add="${escapeHtml(disk.device)}" data-array="${escapeHtml(array.name)}">${escapeHtml(t("Ajouter au miroir"))}</button>` : ""}</li>`,
        )
        .join("")
    : `<li class="note">${escapeHtml(t("Aucun disque libre pour l'instant : pose le disque neuf dans une baie libre, il apparaîtra ici."))}</li>`;
  return t`<div class="mirror-replace"><h3>Remplacer le disque</h3><ol class="steps">
      <li>Retire le disque en panne (bouton « Retirer » ci-dessus s'il est encore là), puis sors-le de sa baie : sur un NAS avec voyants, elle clignote en rouge.</li>
      <li>Pose un disque neuf, au moins aussi grand, dans la baie libre.</li>
      <li>Ajoute-le : le serveur recopie tout dessus, en fond. Tu peux continuer à t'en servir.</li></ol>
    <ul class="mirror-candidates">${choices}</ul>${canAct ? "" : t('<p class="note">Seul un super admin peut le faire.</p>')}</div>`;
}

function arrayHtml(array, candidates, canAct, bays) {
  const [badge, label] = HEALTH[array.health] || HEALTH.degraded;
  return `<div class="mirror" data-mirror="${escapeHtml(array.name)}">
    <p><span class="badge ${badge}">${escapeHtml(label)}</span> <span class="note">${escapeHtml(array.name)} · ${escapeHtml(array.level)} · ${array.members.length} ${escapeHtml(t("disque(s)"))}</span></p>
    ${progressHtml(array)}
    <ul class="mirror-members">${array.members.map((member) => memberHtml(member, array, canAct, bays)).join("")}</ul>
    ${array.health === "ok" || array.health === "checking" ? checkHtml(array.check) : ""}
    ${replaceHtml(array, candidates, canAct)}
    ${
      canAct && array.health === "ok"
        ? t`<details class="mirror-weak"><summary class="note">Un disque faiblit (Santé des disques) ? Le remplacer</summary>
      <p class="note">Retire-le du miroir, sors-le de sa baie, puis ajoute le neuf : la carte te guide.</p>
      <ul class="mirror-members">${array.members.map((member) => memberHtml(member, array, canAct, bays, true)).join("")}</ul></details>`
        : ""
    }</div>`;
}

function bindMirror(place) {
  place.querySelectorAll("[data-retire]").forEach((button) => {
    button.onclick = async () => {
      const ok = await confirmAction({
        title: t`Retirer ${button.dataset.retire} du miroir ?`,
        text: t(
          "Le serveur continue sur l'autre disque, sans secours, jusqu'à ce que le disque neuf soit ajouté. À faire pour un disque en panne ou qui faiblit.",
        ),
        confirmLabel: t("Retirer"),
        danger: true,
      });
      if (!ok) return;
      const url = `/api/raid/${encodeURIComponent(button.dataset.array)}/retire`;
      api(url, { method: "POST", json: { partition: button.dataset.retire } }).then(
        () => loadMirrorCard(),
        (error) => toast(error.message, true),
      );
    };
  });
  place.querySelectorAll("[data-add]").forEach((button) => {
    button.onclick = async () => {
      const ok = await confirmAction({
        title: t`Ajouter ${button.dataset.add} au miroir ?`,
        text: t("Tout son contenu est effacé, puis le serveur recopie les données dessus (quelques heures)."),
        confirmLabel: t("Effacer et ajouter"),
        danger: true,
      });
      if (!ok) return;
      button.disabled = true;
      const url = `/api/raid/${encodeURIComponent(button.dataset.array)}/add`;
      try {
        await api(url, { method: "POST", json: { device: button.dataset.add } });
        toast(t("Disque ajouté : la recopie commence"));
        loadMirrorCard();
      } catch (error) {
        toast(error.message, true);
        button.disabled = false;
      }
    };
  });
}

export function mirrorCardHtml() {
  return `<section class="card pad" id="mirror-card" hidden></section>`;
}

export async function loadMirrorCard() {
  const place = $("#mirror-card");
  if (!place) return;
  const data = await api("/api/raid");
  if (!place.isConnected || !data.arrays.length) return;
  const canAct = state.admin?.rank === "super";
  place.innerHTML = `<h2>${escapeHtml(t("Miroir"))}</h2><p class="note">${escapeHtml(t("Chaque fichier est écrit sur deux disques : si l'un lâche, rien n'est perdu et le serveur continue."))}</p>
    ${data.arrays.map((array) => arrayHtml(array, data.candidates, canAct, data.bays || {})).join("")}`;
  place.hidden = false;
  bindMirror(place);
}
