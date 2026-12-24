// Navigation comme une appli de téléphone (le geste retour du téléphone, l'historique du navigateur) :
// - une barre en haut des écrans « intérieurs » : « ‹ l'écran d'avant » (son vrai titre), et « › » quand on
//   est revenu en arrière ; sans écran d'avant (lien ouvert directement), « ‹ » mène à l'écran parent ;
// - le défilement : un nouvel écran s'ouvre en haut ; en revenant, on retrouve l'endroit où on était.
// Les onglets (Accueil, Établi, Fichiers…) n'ont pas de barre : ce sont des points de départ. De même pour tout
// écran ouvert depuis le menu visible (un outil dans la barre du bas ou le menu de côté).
// Chaque entrée de l'historique du navigateur reçoit un numéro (history.state.jabba) ; titres, défilements
// et « écran d'après » sont gardés pour la session (sessionStorage), donc aussi après un rechargement.
//
// Sommaire :
//   partagé : beforeRoute(), afterRoute(path, query)
//   interne : ROOTS, KEY, KEEP, memory, save, inMenu, titleOf, parentOf, barHtml, scroll
import { $, content, escapeHtml } from "./dom.js";
import { t } from "./i18n.js";

const ROOTS = new Set([
  "accueil",
  "outils",
  "favoris",
  "fichiers",
  "disques",
  "invites",
  "nuage",
  "systeme",
  "reglages",
  "plus",
  "aide",
  "invite",
]);
const KEY = "jabba-historique";

let memory = { counter: 0, titles: {}, scrolls: {}, next: {} };
try {
  memory = { ...memory, ...JSON.parse(sessionStorage.getItem(KEY) || "{}") };
} catch {
  // stockage indisponible (navigation privée) : la mémoire vit le temps de la page
}
let shown = null; // le numéro de l'entrée affichée
let fresh = false; // l'entrée affichée vient d'être créée (nouvel écran)

const KEEP = 200; // les 200 derniers écrans suffisent : la mémoire de la session ne grossit pas sans fin

function save() {
  for (const key of ["titles", "scrolls", "next"])
    for (const number of Object.keys(memory[key]))
      if (Number(number) < memory.counter - KEEP) delete memory[key][number];
  try {
    sessionStorage.setItem(KEY, JSON.stringify(memory));
  } catch {
    // pas grave
  }
}

/** Avant d'afficher un écran : retenir où on en était sur le précédent, numéroter l'entrée si elle est neuve. */
export function beforeRoute() {
  if (shown !== null) memory.scrolls[shown] = window.scrollY;
  const current = history.state || {};
  fresh = !current.jabba;
  if (fresh) {
    const number = ++memory.counter;
    history.replaceState({ ...current, jabba: number, prev: shown }, "");
    if (shown !== null) memory.next[shown] = number; // revenir puis aller ailleurs : l'ancien « après » disparaît
  }
  save();
}

/** L'écran a un lien dans le menu affiché (de côté sur ordinateur, en bas sur téléphone) : c'est un point de départ. */
function inMenu(path) {
  const links = document.querySelectorAll(`.sidebar a[href="#/${path}"], .tabs a[href="#/${path}"]`);
  return [...links].some((link) => link.offsetParent !== null);
}

function titleOf(path, query) {
  if (ROOTS.has(path) && !query) return document.title.replace(/^.*· /, ""); // « Accueil », pas le nom du serveur
  const heading = content.querySelector("h1");
  return (heading ? heading.textContent : document.title.replace(/^.*· /, "")).trim().slice(0, 80);
}

/** Sans écran d'avant : le parent. Celui que l'écran déclare (<a hidden data-parent>), sinon pour un écran
 * du dedans (?…) sa page, sinon l'onglet allumé (Établi…). */
function parentOf(path, query) {
  const declared = content.querySelector("a[data-parent]"); // l'écran dit qui est son parent
  if (declared) return { title: declared.textContent.trim(), href: declared.getAttribute("href"), history: false };
  if (query) return { title: document.title.replace(/^.*· /, ""), href: `#/${path}`, history: false };
  const tab = document.querySelector(".sidebar a.active, .tabs a.active");
  return tab && tab.dataset.page !== path
    ? { title: tab.textContent.trim(), href: tab.getAttribute("href"), history: false }
    : null;
}

function barHtml(back, forward) {
  const backHtml = back
    ? `<a class="history-back" href="${escapeHtml(back.href)}" data-history="${back.history ? "back" : ""}" aria-label="${escapeHtml(t`Retour : ${back.title}`)}"><span aria-hidden="true">‹</span> <span class="history-title">${escapeHtml(back.title)}</span></a>`
    : "<span></span>";
  const forwardHtml = forward
    ? `<button class="history-forward" type="button" aria-label="${escapeHtml(t`Avancer : ${forward}`)}" title="${escapeHtml(forward)}">›</button>`
    : "";
  return backHtml + forwardHtml;
}

/** Après l'affichage : titre de l'écran, défilement (en haut ou retrouvé), barre retour / avant. */
export function afterRoute(path, query) {
  const entry = history.state || {};
  shown = entry.jabba ?? null;
  if (shown === null) return;
  memory.titles[shown] = titleOf(path, query);
  save();
  const bar = $("#history-bar");
  if (!bar) return scroll();
  const root = (ROOTS.has(path) || inMenu(path)) && !query;
  const previous = entry.prev != null && memory.titles[entry.prev];
  const back = root ? null : previous ? { title: previous, href: "#", history: true } : parentOf(path, query);
  const nextNumber = memory.next[shown];
  const forward = !root && nextNumber ? memory.titles[nextNumber] : null;
  bar.hidden = root || (!back && !forward); // un onglet : jamais de barre (sa hauteur ne bouge pas)
  bar.innerHTML = bar.hidden ? "" : barHtml(back, forward);
  const link = bar.querySelector("[data-history=back]");
  if (link)
    link.onclick = (event) => {
      event.preventDefault();
      history.back();
    };
  const ahead = bar.querySelector(".history-forward");
  if (ahead) ahead.onclick = () => history.forward();
  scroll();
}

/** Après la barre (qui change la hauteur) : en haut pour un nouvel écran, sinon là où on était. */
function scroll() {
  const target = fresh ? 0 : memory.scrolls[shown] || 0;
  const entry = shown;
  fresh = false;
  window.scrollTo(0, target);
  // Les écrans finissent de se remplir un peu après (cartes, images) : on recale, sauf si tu as bougé.
  let touched = false;
  const stop = () => (touched = true);
  for (const name of ["wheel", "touchstart", "pointerdown", "keydown", "focusin"])
    window.addEventListener(name, stop, { once: true, passive: true });
  for (const delay of [60, 200, 450, 900])
    setTimeout(() => {
      if (!touched && shown === entry && Math.abs(window.scrollY - target) > 2) window.scrollTo(0, target);
    }, delay);
}
