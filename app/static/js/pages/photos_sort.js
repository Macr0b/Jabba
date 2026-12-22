// Écran Trier (#/trier), ouvert depuis Photos ou par son icône sur le téléphone. Vide « À ranger » photo par
// photo : la photo en grand, les dossiers en gros boutons (le dossier proposé d'abord, puis les récents), un
// geste = un classement et la suivante arrive aussitôt. Les rafales s'affichent ensemble : on touche celles
// à jeter, la sélection part dans le dossier et le reste à la corbeille (30 jours). « Toute la journée » ou
// « Toute l'heure » classe un paquet d'un coup. « Annuler » revient toujours sur le dernier geste.
// Données : services/photos_sort.py ; gestes et touches : components/sort_gestures.js.
//
// Sommaire :
//   partagé : pages.trier (écran)
//   interne : session, unitOf, sameScope, suggestion, folderChoices, describe, photoHtml, burstHtml, foldersHtml,
//             scopeHtml, statsText, doneHtml, depositsHtml, render, bind, fly, gesture, fileTo, throwAway, afterGesture, move, undo,
//             askFolder, runKey, load, thumb
import { bindSwipe, keyAction } from "../components/sort_gestures.js";
import { dialogElement, dialogForm, toast } from "../components/dialogs.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { pages } from "../core/pages.js";
import { loadingHtml } from "../core/tasks.js";

// La séance en cours : gardée tant qu'on reste sur l'écran (le compteur « rangées en N min »).
let session = null;

/** Les photos que le prochain geste concerne : la photo (ou sa rafale), ou toute la journée / l'heure. */
function unitOf(s) {
  const item = s.items[s.position];
  if (!item) return [];
  if (s.scope !== "one" && item.taken) return s.items.filter((other) => sameScope(s.scope, item, other));
  if (item.burst) return s.items.filter((other) => other.burst === item.burst);
  return [item];
}

function sameScope(scope, item, other) {
  const length = scope === "day" ? 10 : 13; // 2024-07-14 ou 2024-07-14T18
  return !!other.taken && other.taken.slice(0, length) === item.taken.slice(0, length);
}

/** Le dossier proposé : celui du geste d'avant si c'est le même jour, sinon celui des photos du même jour. */
function suggestion(s, item) {
  if (s.last && item.taken && s.last.day === item.taken.slice(0, 10)) return s.last.folder;
  return item.suggest || null;
}

function folderChoices(s, item) {
  const first = suggestion(s, item);
  const all = [first, ...s.recent, ...s.folders].filter(Boolean);
  return [...new Set(all)].slice(0, 9);
}

function describe(item) {
  const parts = [];
  if (item.taken) parts.push(new Date(item.taken).toLocaleString("fr-FR", { dateStyle: "full", timeStyle: "short" }));
  else parts.push(t("Sans date"));
  if (item.live) parts.push(t("Photo animée"));
  else if (item.kind === "video") parts.push(t("Vidéo"));
  if (item.where) parts.push(item.where.replaceAll("/", " › "));
  return parts.join(" · ");
}

const thumb = (item, size) => `/api/photos/thumb?size=${size}&path=${encodeURIComponent(item.id)}`;

function photoHtml(s, unit) {
  const item = unit.find((other) => other.id === s.focus) || s.items[s.position];
  const badge = item.live ? "LIVE" : item.kind === "video" ? "▶" : "";
  const rejected = s.rejected.has(item.id) ? ` rejected" data-rejected="${escapeHtml(t("À jeter"))}` : "";
  return `<figure class="sort-photo${rejected}" id="sort-photo">
      <img src="${thumb(item, 1280)}" alt="${escapeHtml(item.name)}" draggable="false">
      ${badge ? `<span class="sort-badge">${badge}</span>` : ""}
      <figcaption><strong>${escapeHtml(item.name)}</strong> <span class="note">${escapeHtml(describe(item))}</span></figcaption>
    </figure>`;
}

function burstHtml(s, unit) {
  if (unit.length < 2 || s.scope !== "one") return "";
  const kept = unit.filter((item) => !s.rejected.has(item.id)).length;
  const thumbs = unit
    .map(
      (item) =>
        `<button type="button" class="sort-burst-item${s.rejected.has(item.id) ? " rejected" : ""}${item.id === s.focus ? " focused" : ""}" data-burst="${escapeHtml(item.id)}" aria-pressed="${!s.rejected.has(item.id)}"><img loading="lazy" alt="" src="${thumb(item, 320)}"></button>`,
    )
    .join("");
  return t`<section class="sort-burst"><p class="note">Rafale de ${unit.length} photos : touche celles à jeter. ${kept} gardée(s) partiront dans le dossier choisi, les autres à la corbeille.</p><div class="sort-burst-list">${thumbs}</div></section>`;
}

function foldersHtml(s, item) {
  const proposed = suggestion(s, item);
  const buttons = folderChoices(s, item)
    .map(
      (folder, index) =>
        `<button type="button" class="sort-folder${folder === proposed ? " proposed" : ""}" data-folder="${escapeHtml(folder)}"><kbd>${index + 1}</kbd> ${escapeHtml(folder.replaceAll("/", " › "))}${folder === proposed ? ` <span class="sort-up">↑</span>` : ""}</button>`,
    )
    .join("");
  return t`<div class="sort-folders">${buttons}<button type="button" class="sort-folder sort-new" id="sort-new"><kbd>N</kbd> ＋ Autre dossier…</button></div>`;
}

function scopeHtml(s, item) {
  if (!item.taken) return "";
  const count = (scope) => s.items.filter((other) => sameScope(scope, item, other)).length;
  const option = (scope, label) =>
    `<button type="button" class="stock-chip" data-scope="${scope}" aria-pressed="${s.scope === scope}">${escapeHtml(label)}</button>`;
  return t`<div class="stock-chips sort-scope" role="group" aria-label="Ce que le geste range">${option("one", t("Cette photo"))}${option("day", t`Toute la journée (${count("day")})`)}${option("hour", t`Toute l'heure (${count("hour")})`)}</div>`;
}

function statsText(s) {
  const minutes = Math.max(1, Math.round((Date.now() - s.started) / 60000));
  return t`${s.done} photo(s) triée(s) en ${minutes} min`;
}

function doneHtml(s) {
  const skipped = s.items.length;
  if (skipped)
    return t`<section class="card pad sort-done"><h2>Fin de la file</h2><p>${skipped} photo(s) passée(s) restent dans « À ranger ».</p><div class="actions"><button class="btn btn-primary" type="button" id="sort-again">Les revoir</button><a class="btn" href="#/photos">Retour à Photos</a></div></section>`;
  return t`<section class="card pad sort-done"><h2>Tout est rangé !</h2><p>${s.done ? escapeHtml(statsText(s)) : escapeHtml(t("« À ranger » est vide."))}</p><p class="note">Les nouvelles photos du téléphone arrivent dans « À ranger » ; elles apparaissent ici au bout de quelques minutes.</p><div class="actions"><a class="btn" href="#/photos">Retour à Photos</a></div></section>`;
}

// Les photos proposées par des proches : n'en montrer qu'un dépôt (« Famille »), ou tout.
function depositsHtml(s) {
  if (!s.deposits.length) return "";
  const chip = (name, label) =>
    `<a class="stock-chip" href="#/trier${name ? "?depuis=" + encodeURIComponent(name) : ""}" aria-current="${(s.origin || "") === name}">${escapeHtml(label)}</a>`;
  const deposits = s.deposits.map((name) => chip(name, t`Proposées : ${name.replace(/ - ajouter des photos$/, "")}`));
  return t`<nav class="stock-chips sort-origin" aria-label="Quelles photos trier">${chip("", t("Tout « À ranger »"))}${deposits.join("")}</nav>`;
}

function render(s) {
  const item = s.items[s.position];
  const undo = t`<button class="btn btn-small" type="button" id="sort-undo"${s.canUndo ? "" : " disabled"} title="⌘Z">↶ Annuler</button>`;
  const top = t`<div class="sort-top"><span class="sort-count"><strong>${Math.max(s.remaining, 0)}</strong> restante(s)</span><span class="note">${s.done ? escapeHtml(statsText(s)) : ""}</span>${undo}</div>`;
  if (!item) {
    // rien de trié, rien à annuler : l'écran vide ne montre que la fin de file
    const nothingYet = !s.done && !s.canUndo;
    content.innerHTML = s.header + depositsHtml(s) + (nothingYet ? "" : top) + doneHtml(s);
    return bind(s);
  }
  const unit = unitOf(s);
  content.innerHTML =
    s.header +
    depositsHtml(s) +
    top +
    `<div class="sort-stage">` +
    photoHtml(s, unit) +
    burstHtml(s, unit) +
    scopeHtml(s, item) +
    foldersHtml(s, item) +
    t`<div class="sort-actions"><button class="btn" type="button" id="sort-back" title="←"${s.position ? "" : " disabled"}>← Revenir</button>${item.deposit ? t`<button class="btn btn-danger" type="button" id="sort-trash" title="Suppr">Ne pas retenir</button>` : t`<button class="btn btn-danger" type="button" id="sort-trash" title="Suppr">🗑 Corbeille</button>`}<button class="btn" type="button" id="sort-skip" title="→">Passer →</button></div>` +
    t`<p class="note sort-help">Au doigt : vers le haut = le dossier proposé, vers le bas = la corbeille, sur le côté = passer. Au clavier : 1 à 9, Entrée, Suppr, flèches, J (la journée), N (nouveau dossier), ⌘Z.</p>` +
    `</div>`;
  bind(s);
}

function bind(s) {
  $("#sort-undo")?.addEventListener("click", () => undo(s));
  $("#sort-again")?.addEventListener("click", () => load(s));
  const photo = $("#sort-photo");
  if (!photo) return;
  photo.querySelector("img").addEventListener("error", () => photo.classList.add("no-thumb"), { once: true });
  bindSwipe(photo, {
    up: () => gesture(s, "suggested"),
    down: () => gesture(s, "trash"),
    left: () => gesture(s, "skip"),
    right: () => gesture(s, "back"),
  });
  content.querySelectorAll("[data-folder]").forEach((button) => {
    button.onclick = () => fileTo(s, button.dataset.folder);
  });
  content.querySelectorAll("[data-burst]").forEach((button) => {
    button.onclick = () => {
      const id = button.dataset.burst;
      if (s.rejected.has(id)) s.rejected.delete(id);
      else s.rejected.add(id);
      s.focus = id;
      render(s);
    };
  });
  content.querySelectorAll("[data-scope]").forEach((button) => {
    button.onclick = () => ((s.scope = button.dataset.scope), render(s));
  });
  $("#sort-new").onclick = () => askFolder(s);
  $("#sort-trash").onclick = () => gesture(s, "trash");
  $("#sort-skip").onclick = () => gesture(s, "skip");
  $("#sort-back").onclick = () => gesture(s, "back");
}

/** La photo file vers le haut (rangée), le bas (corbeille) ou le côté, puis la suivante s'affiche. */
function fly(direction) {
  const photo = $("#sort-photo");
  if (!photo || matchMedia("(prefers-reduced-motion: reduce)").matches) return Promise.resolve();
  photo.classList.add("fly-" + direction);
  return new Promise((resolve) => setTimeout(resolve, 180));
}

function gesture(s, action) {
  if (s.busy || !s.items[s.position]) return;
  const item = s.items[s.position];
  if (action === "suggested") {
    const folder = suggestion(s, item);
    return folder ? fileTo(s, folder) : askFolder(s);
  }
  if (action === "trash") return throwAway(s);
  if (action === "skip") return move(s, unitOf(s).filter((other) => s.items.indexOf(other) >= s.position).length);
  if (action === "back") return move(s, -1);
  if (action === "day") return ((s.scope = s.scope === "day" ? "one" : "day"), render(s));
  if (action === "new") return askFolder(s);
}

async function fileTo(s, folder) {
  const unit = unitOf(s);
  const keep = unit.filter((item) => s.scope !== "one" || !s.rejected.has(item.id)).map((item) => item.id);
  const trash = s.scope === "one" ? unit.filter((item) => s.rejected.has(item.id)).map((item) => item.id) : [];
  const first = unit[0];
  if (!keep.length) return throwAway(s);
  s.busy = true;
  try {
    await fly("up");
    await api("/api/photos/sort", { method: "POST", json: { keep, folder, trash } });
    afterGesture(s, unit);
    s.last = first.taken ? { day: first.taken.slice(0, 10), folder } : s.last;
    s.recent = [folder, ...s.recent.filter((name) => name !== folder)].slice(0, 9);
    if (!s.folders.includes(folder)) s.folders.push(folder);
  } catch (error) {
    toast(error.message, true);
  }
  s.position = Math.min(s.position, s.items.length);
  Object.assign(s, { busy: false, scope: "one", rejected: new Set(), focus: null });
  render(s);
}

async function throwAway(s) {
  const unit = unitOf(s);
  s.busy = true;
  try {
    await fly("down");
    const result = await api("/api/photos/sort", { method: "POST", json: { trash: unit.map((item) => item.id) } });
    afterGesture(s, unit);
    const text = result.returned
      ? t`${unit.length} photo(s) non retenue(s) : rendue(s) à qui les a proposées`
      : t`${unit.length} photo(s) à la corbeille (30 jours)`;
    toast(text, false, { label: t("Annuler"), run: () => undo(s) });
  } catch (error) {
    toast(error.message, true);
  }
  s.position = Math.min(s.position, s.items.length);
  Object.assign(s, { busy: false, scope: "one", rejected: new Set(), focus: null });
  render(s);
}

/** Après un geste réussi : les photos quittent la file, les compteurs avancent. */
function afterGesture(s, unit) {
  s.items = s.items.filter((item) => !unit.includes(item));
  s.done += unit.length;
  s.remaining -= unit.length;
  s.steps.push(unit.length);
  s.canUndo = true;
  s.touched = Date.now();
}

function move(s, step) {
  s.position = Math.max(0, Math.min(s.items.length, s.position + step));
  const item = s.items[s.position];
  if (step < 0 && item?.burst) s.position = s.items.findIndex((other) => other.burst === item.burst);
  Object.assign(s, { scope: "one", rejected: new Set(), focus: null });
  render(s);
}

async function undo(s) {
  if (s.busy) return;
  s.busy = true;
  try {
    const result = await api("/api/photos/sort/undo", { method: "POST" });
    if (!result.undone) toast(t("Rien à annuler."));
    else {
      s.done = Math.max(0, s.done - (s.steps.pop() || 0));
      await load(s, result.first);
    }
  } catch (error) {
    toast(error.message, true);
  }
  s.busy = false;
}

/** « Autre dossier… » : un dossier existant (la liste se filtre en tapant) ou un nouveau nom. */
function askFolder(s) {
  const options = s.folders.map((folder) => `<option value="${escapeHtml(folder)}"></option>`).join("");
  dialogForm.innerHTML = t`<h2>Ranger dans…</h2><p class="note">Un dossier existant, ou un nouveau nom : il sera créé. « 2024/Vacances » range dans un sous-dossier.</p>
    <input type="text" name="folder" list="sort-folder-list" aria-label="Dossier" autocomplete="off" placeholder="2024/Vacances"><datalist id="sort-folder-list">${options}</datalist>
    <div class="actions"><button class="btn" value="no" type="submit">Annuler</button><button class="btn btn-primary" value="yes" type="submit">Ranger</button></div>`;
  dialogElement.onclose = () => {
    const folder = dialogForm.folder.value.trim();
    if (dialogElement.returnValue === "yes" && folder) fileTo(s, folder);
  };
  dialogElement.returnValue = "";
  dialogElement.showModal();
  dialogForm.folder.focus();
}

function runKey(event) {
  if (!location.hash.startsWith("#/trier") || !session) return;
  const action = keyAction(event);
  if (!action) return;
  event.preventDefault();
  if (action === "undo") return undo(session);
  if (typeof action === "object") {
    const item = session.items[session.position];
    const folder = item && folderChoices(session, item)[action.folder];
    if (folder && !session.busy) fileTo(session, folder);
    return;
  }
  gesture(session, action);
}
document.addEventListener("keydown", runKey);

async function load(s, focusId = null) {
  const data = await api("/api/photos/sort" + (s.origin ? "?depuis=" + encodeURIComponent(s.origin) : ""));
  const position = focusId ? data.items.findIndex((item) => item.id === focusId) : 0;
  Object.assign(s, {
    items: data.items,
    remaining: data.total,
    folders: data.folders,
    recent: data.recent,
    canUndo: data.can_undo,
    deposits: data.deposits || [],
    origin: data.origin,
    position: Math.max(position, 0),
    scope: "one",
    rejected: new Set(),
    focus: null,
  });
  render(s);
}

pages.trier = async (params) => {
  const header = t`<div class="header"><div><h1>Trier</h1><p class="subtitle">Vide « À ranger » photo par photo : un geste range la photo, la suivante arrive.</p></div><a hidden data-parent href="#/photos">Photos</a></div>`;
  content.innerHTML = header + loadingHtml(2);
  // une nouvelle séance après une demi-heure sans y toucher
  if (!session || Date.now() - session.touched > 30 * 60000)
    session = { done: 0, steps: [], started: Date.now(), last: null, busy: false };
  session.touched = Date.now();
  session.header = header;
  session.origin = params?.get("depuis") || null; // depuis une alerte « Photos proposées »
  await load(session);
};
