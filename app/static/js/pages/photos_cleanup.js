// Écran Ménage des photos (#/menage), ouvert depuis Photos. Comme l'album « Doublons » des photothèques : les
// doublons exacts et les quasi-doublons (la même photo en plusieurs versions), la version gardée et pourquoi
// (plus grande définition, moins compressée, format d'origine, a sa date), rien ne bouge avant « Fusionner ».
// Toucher une autre version la garde à la place. Ce qui part va dans la corbeille, 30 jours (services/photos_cleanup.py).
//
// Sommaire :
//   partagé : pages.menage (écran)
//   interne : SHOWN, describe, itemHtml, groupHtml, sectionHtml, progressHtml, mergeGroups, bind, nothingHtml, render,
//             keepFresh
import { confirmAction, toast } from "../components/dialogs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { formatBytes } from "../core/format.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";

const SHOWN = 40; // groupes affichés par rubrique (« Voir plus » pour la suite)

function describe(item) {
  const parts = [item.format];
  if (item.width) parts.push(`${item.width} × ${item.height}`);
  parts.push(formatBytes(item.size));
  if (item.taken) parts.push(new Date(item.taken).toLocaleDateString("fr-FR"));
  else parts.push(t("sans date"));
  return parts.join(" · ");
}

function itemHtml(group, item) {
  const folder = item.path.includes("/") ? item.path.replace(/\/[^/]*$/, "") : t("(dossier Photos)");
  const status = item.keep ? t`Gardée : ${item.reason}` : t("À la corbeille");
  return `<button type="button" class="dup-item${item.keep ? " kept" : ""}" data-group="${escapeHtml(group.id)}" data-path="${escapeHtml(item.path)}" aria-pressed="${item.keep}">
    <span class="dup-thumb"><img loading="lazy" alt="" src="/api/photos/thumb?path=${encodeURIComponent(item.path)}"></span>
    <span class="dup-status">${escapeHtml(status)}</span>
    <span class="dup-name">${escapeHtml(item.path.split("/").pop())}</span>
    <span class="note">${escapeHtml(describe(item))}</span>
    <span class="note">${escapeHtml(folder)}</span></button>`;
}

function groupHtml(group) {
  return t`<li class="card pad dup-group" data-id="${escapeHtml(group.id)}">
    <div class="dup-items">${group.items.map((item) => itemHtml(group, item)).join("")}</div>
    <div class="actions"><span class="note">${escapeHtml(t`${formatBytes(group.gain)} à gagner`)}</span>
      <button class="btn btn-primary btn-small" type="button" data-merge="${escapeHtml(group.id)}">Fusionner</button></div></li>`;
}

function sectionHtml(kind, title, note, list, shown) {
  if (!list.length)
    return t`<section class="dup-section"><h2>${escapeHtml(title)}</h2><p class="note">Rien à faire ici.</p></section>`;
  const gain = list.reduce((sum, group) => sum + group.gain, 0);
  return t`<section class="dup-section" data-kind="${kind}"><div class="title-with-action"><h2>${escapeHtml(title)} (${list.length})</h2>
      <button class="btn btn-small" type="button" data-merge-all="${kind}">Tout fusionner</button></div>
    <p class="note">${escapeHtml(note)} ${escapeHtml(t`En tout : ${formatBytes(gain)} à gagner.`)}</p>
    <ol class="dup-list">${list.slice(0, shown).map(groupHtml).join("")}</ol>
    ${list.length > shown ? t`<button class="btn" type="button" data-more="${kind}">Voir plus (${list.length - shown})</button>` : ""}</section>`;
}

function progressHtml(data) {
  if (data.photos && data.prepared >= data.photos && !data.running)
    return t`<p class="note dup-progress">Toutes les photos connues sont préparées. Des photos ajoutées à la main sont relues aux heures de travail. <button class="link" type="button" id="dup-prepare">Relire le dossier maintenant</button></p>`;
  return t`<section class="card pad dup-progress"><p>Empreintes d'image : <strong>${data.prepared}</strong> / ${data.photos} photos préparées. Les quasi-doublons apparaissent au fur et à mesure ; les doublons exacts sont déjà tous là.</p>
    ${data.running ? t`<p class="note">⏳ En cours…</p>` : t`<p class="note">Ça se fait tout seul aux heures de travail. Tu peux aussi le lancer maintenant (le serveur travaille un moment).</p><div class="actions"><button class="btn" type="button" id="dup-prepare">Préparer maintenant</button></div>`}</section>`;
}

async function mergeGroups(choices, data) {
  const gain = choices.reduce((sum, choice) => sum + choice.gain, 0);
  try {
    const result = await api("/api/photos/cleanup", {
      method: "POST",
      json: { choices: choices.map(({ id, keep }) => ({ id, keep })) },
    });
    toast(t`${result.moved} fichier(s) à la corbeille (30 jours) · ${formatBytes(gain)} libérés`);
  } catch (error) {
    toast(error.message, true);
  }
  pages.menage(data.params);
}

function bind(data, shown) {
  const all = [...data.exact, ...data.similar];
  const choice = (group) => ({
    id: group.id,
    keep: group.items.find((item) => item.keep).path,
    gain: group.items.filter((item) => !item.keep).reduce((sum, item) => sum + item.size, 0),
  });
  const place = $("#menage");
  place
    .querySelectorAll(".dup-thumb img")
    .forEach((image) =>
      image.addEventListener("error", () => image.parentElement.classList.add("no-thumb"), { once: true }),
    );
  place.onclick = async (event) => {
    const item = event.target.closest(".dup-item");
    if (item) {
      const group = all.find((entry) => entry.id === item.dataset.group);
      group.items.forEach((entry) => (entry.keep = entry.path === item.dataset.path));
      group.items.forEach((entry) => (entry.reason = entry.keep ? t("ton choix") : ""));
      item.closest(".dup-group").outerHTML = groupHtml({ ...group, gain: choice(group).gain });
      return bind(data, shown);
    }
    const one = event.target.closest("[data-merge]");
    if (one) return mergeGroups([choice(all.find((group) => group.id === one.dataset.merge))], data);
    const every = event.target.closest("[data-merge-all]");
    if (every) {
      const list = data[every.dataset.mergeAll].map(choice);
      const gain = list.reduce((sum, item) => sum + item.gain, 0);
      const ok = await confirmAction({
        title: t`Fusionner ${list.length} groupe(s) ?`,
        text: t`Dans chaque groupe, la version marquée « Gardée » reste ; les autres vont à la corbeille (30 jours, « Restaurer » les remet). ${formatBytes(gain)} libérés.`,
        confirmLabel: t("Tout fusionner"),
      });
      if (ok) mergeGroups(list, data);
      return;
    }
    const more = event.target.closest("[data-more]");
    if (more) render(data, { ...shown, [more.dataset.more]: shown[more.dataset.more] + SHOWN });
  };
  const prepare = $("#dup-prepare");
  if (prepare)
    prepare.onclick = async () => {
      await api("/api/photos/prepare", { method: "POST" }).catch((error) => toast(error.message, true));
      pages.menage(data.params);
    };
}

// Rien à fusionner : une seule carte, qui dit pourquoi (pas encore de photo, ou aucun doublon).
function nothingHtml(data) {
  if (!data.photos)
    return t`<section class="card pad"><h2>Pas encore de photo</h2><p class="note">Dès que ton dossier Photos en contient, Jabba cherche les doublons tout seul, aux heures de travail.</p></section>`;
  return (
    progressHtml(data) +
    t`<section class="card pad"><h2>Aucun doublon</h2><p class="note">Les photos déjà préparées n'ont ni copie exacte ni version en double.</p></section>`
  );
}

function render(data, shown) {
  if (!data.exact.length && !data.similar.length) {
    content.innerHTML = data.header + `<div id="menage" class="grid">${nothingHtml(data)}</div>`;
    return bind(data, shown);
  }
  content.innerHTML =
    data.header +
    '<div id="menage">' +
    progressHtml(data) +
    sectionHtml(
      "exact",
      t("Doublons exacts"),
      t("Identiques octet pour octet. On garde celle qui est déjà rangée, sinon la plus ancienne."),
      data.exact,
      shown.exact,
    ) +
    sectionHtml(
      "similar",
      t("Quasi-doublons"),
      t(
        "La même photo en plusieurs versions (copie reçue par messagerie, export réduit…). On garde la plus grande définition, puis la moins compressée, le format d'origine, celle qui a sa date. Les photos d'une rafale ne sont jamais mélangées : elles iront dans Trier.",
      ),
      data.similar,
      shown.similar,
    ) +
    "</div>";
  bind(data, shown);
}

/** Pendant la préparation : on relit de temps en temps, tant qu'on reste sur l'écran. */
function keepFresh(params) {
  const here = location.hash;
  setTimeout(() => {
    if (location.hash === here) pages.menage(params);
  }, 8000);
}

pages.menage = async (params) => {
  const header = t`<div class="header"><div><h1>Ménage</h1><p class="subtitle">Les doublons de tes photos : rien ne bouge avant « Fusionner », et ce qui part reste 30 jours dans la corbeille.</p></div></div>`;
  if (!$("#menage")) content.innerHTML = header + loadingHtml(3);
  const data = { ...(await api("/api/photos/cleanup")), header, params };
  render(data, { exact: SHOWN, similar: SHOWN });
  if (data.running) keepFresh(params);
};
