// Disques › Miroir : chaque fichier écrit sur deux disques (RAID de Linux). La carte n'apparaît que sur un serveur
// qui a un miroir. Elle dit si tout va bien, où en est la vérification du mois ou la reconstruction, et guide le
// remplacement d'un disque : retirer celui qui lâche, poser le neuf, l'ajouter (le serveur recopie tout dessus).
// Avec deux disques libres de plus, elle propose le passage en RAID 6 (quatre disques, deux pannes supportées).
// Serveur : services/raid.py, services/raid_watch.py, services/raid_grow.py.
//
// Sommaire :
//   partagé : mirrorCardHtml(), loadMirrorCard()
//   interne : HEALTH, ROLES, memberHtml, progressHtml, checkHtml, replaceHtml, raid6Html, arrayHtml, introText,
//             bindRaid6, bindMirror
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
  reshaping: ["p-warn", t("Passage en RAID 6")],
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
  if (progress == null || !["check", "recover", "resync", "reshape"].includes(array.sync.action)) return "";
  const what = {
    check: t("Vérification"),
    reshape: t("Passage en RAID 6 (le serveur reste utilisable, une coupure ne l'arrête pas)"),
  }[array.sync.action];
  const label = what || t("Recopie sur le disque neuf");
  const percent = Math.round(progress * 100);
  return `<p class="note">${escapeHtml(label)} : ${percent} %</p><div class="gauge"><span style="width:${percent}%"></span></div>`;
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

/** Deux disques libres : le RAID 6 (le double de place, deux pannes supportées). Un seul : ce qu'il manque. */
function raid6Html(offer, array, canAct, bays) {
  if (!offer || offer.array !== array.name) return "";
  const named = (device) => {
    const bay = bays[device.replace("/dev/", "")];
    return bay ? t`${device} (baie ${bay})` : device;
  };
  if (offer.missing)
    return t`<p class="note mirror-grow">Un disque libre (${escapeHtml(offer.devices.map(named).join(", "))}) : avec un deuxième, aussi grand, le miroir peut passer en RAID 6 (deux pannes supportées, le double de place).</p>`;
  const duration =
    offer.hours > 36 ? t`environ ${Math.round(offer.hours / 24)} jours` : t`environ ${offer.hours} heures`;
  return t`<div class="mirror-grow"><h3>Passer en RAID 6</h3>
    <p>Deux disques libres sont prêts : ${escapeHtml(offer.devices.map(named).join(t(" et ")))}. En RAID 6, les quatre disques supportent <strong>deux pannes en même temps</strong>, au lieu d'une, et la place utile passe de ${formatBytes(offer.space_now)} à ${formatBytes(offer.space_after)}.</p>
    <ul class="note"><li>Rien n'est effacé sur le miroir ; les deux disques libres, eux, sont vidés.</li>
      <li>Compte ${escapeHtml(duration)}. Le serveur reste utilisable pendant, un peu plus lent ; une coupure de courant ne l'arrête pas, il reprend au démarrage.</li>
      <li>Ce n'est pas une sauvegarde : un fichier effacé l'est sur tous les disques. Il faut une sauvegarde de moins de 24 heures pour commencer.</li></ul>
    ${canAct ? t`<div class="actions"><button class="btn btn-primary" type="button" data-raid6="${escapeHtml(array.name)}">Passer en RAID 6…</button></div>` : t('<p class="note">Seul un super admin peut le faire.</p>')}</div>`;
}

function arrayHtml(array, candidates, canAct, bays, offer) {
  const [badge, label] = HEALTH[array.health] || HEALTH.degraded;
  return `<div class="mirror" data-mirror="${escapeHtml(array.name)}">
    <p><span class="badge ${badge}">${escapeHtml(label)}</span> <span class="note">${escapeHtml(array.name)} · ${escapeHtml(array.level)} · ${array.members.length} ${escapeHtml(t("disque(s)"))}</span></p>
    ${progressHtml(array)}
    <ul class="mirror-members">${array.members.map((member) => memberHtml(member, array, canAct, bays)).join("")}</ul>
    ${array.health === "ok" || array.health === "checking" ? checkHtml(array.check) : ""}
    ${replaceHtml(array, candidates, canAct)}
    ${array.health === "ok" ? raid6Html(offer, array, canAct, bays) : ""}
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
          "Le serveur continue sur les autres disques, avec moins de secours, jusqu'à ce que le disque neuf soit ajouté. À faire pour un disque en panne ou qui faiblit.",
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

function bindRaid6(place) {
  const button = place.querySelector("[data-raid6]");
  if (!button) return;
  button.onclick = async () => {
    const ok = await confirmAction({
      title: t("Passer en RAID 6 ?"),
      text: t(
        "Les deux disques libres sont vidés et rejoignent le miroir. La transformation dure des heures ; tu peux continuer à te servir du serveur. Jabba te prévient à la fin.",
      ),
      confirmLabel: t("Vider les deux disques et commencer"),
      danger: true,
    });
    if (!ok) return;
    button.disabled = true;
    try {
      await api(`/api/raid/${encodeURIComponent(button.dataset.raid6)}/raid6`, { method: "POST" });
      toast(t("Passage en RAID 6 lancé"));
      loadMirrorCard();
    } catch (error) {
      toast(error.message, true);
      button.disabled = false;
    }
  };
}

/** Ce que fait l'ensemble, selon qu'il est en miroir ou déjà en RAID 6. */
function introText(arrays) {
  if (arrays.some((array) => array.level === "raid6"))
    return t(
      "Les données sont réparties sur quatre disques, avec de quoi tout refaire : deux disques peuvent lâcher en même temps sans rien perdre.",
    );
  return t("Chaque fichier est écrit sur deux disques : si l'un lâche, rien n'est perdu et le serveur continue.");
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
  place.innerHTML = `<h2>${escapeHtml(t("Miroir"))}</h2><p class="note">${escapeHtml(introText(data.arrays))}</p>
    ${data.arrays.map((array) => arrayHtml(array, data.candidates, canAct, data.bays || {}, data.raid6)).join("")}`;
  place.hidden = false;
  bindMirror(place);
  bindRaid6(place);
}
