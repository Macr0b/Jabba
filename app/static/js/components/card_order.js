// Ranger un écran : à la souris on glisse une carte directement ; au doigt, appui long puis glisser ; le bouton
// « Ranger » montre les flèches ↑ ↓ (clavier) et masque des cartes.
// Le rangement est gardé sur le serveur, par écran, le même sur tous les appareils.
// Une carte masquée disparaît ; pendant le rangement, elle reste visible (grisée) pour la remettre.
// Les petites tuiles (« Mes outils » de l'Accueil) prennent des commandes compactes : ← → et un œil.
//
// Sommaire :
//   partagé : loadArrangement, applyArrangement, bindOrdering
//   interne : cardId, cards, controlsHtml, compactControlsHtml, hideLabel, save, directDrag, arranging, moveTo,
//             setMode, bindControls, bindMouseDrag, bindTouchDrag
import { toast } from "./dialogs.js";
import { api } from "../core/api.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { icon } from "../core/icons.js";

const CARD = "[data-card], [data-offer], [data-builtin]";

function cardId(card) {
  return card.dataset.card || card.dataset.offer || card.dataset.builtin;
}

function cards(grid) {
  return [...grid.children].filter((child) => child.matches(CARD));
}

/** Le rangement enregistré d'un écran (« etabli », « accueil-mesures », « accueil-tuiles »). */
export function loadArrangement(screen) {
  return api(`/api/arrangement/${screen}`).catch(() => ({ order: [], hidden_items: [] }));
}

/**
 * Remet les cartes dans l'ordre enregistré et cache les masquées ; les autres gardent leur place, à la suite.
 * `pausedLast` (Établi) : les outils en pause passent après ceux en marche, chacun dans l'ordre rangé.
 */
export function applyArrangement(grid, arrangement, { pausedLast = false } = {}) {
  const rank = new Map(arrangement.order.map((id, index) => [id, index]));
  const paused = (card) => (pausedLast && card.classList.contains("off") ? 1 : 0);
  cards(grid)
    .map((card, index) => ({
      card,
      key: rank.has(cardId(card)) ? rank.get(cardId(card)) : arrangement.order.length + index,
    }))
    .sort((a, b) => paused(a.card) - paused(b.card) || a.key - b.key)
    .forEach(({ card }) => {
      card.classList.toggle("card-hidden", arrangement.hidden_items.includes(cardId(card)));
      grid.appendChild(card);
    });
}

// Le bouton Masquer / Afficher : un mot sur les cartes, un œil sur les petites tuiles.
function hideLabel(button, hidden, name) {
  button.setAttribute("aria-pressed", String(hidden));
  if (!button.classList.contains("move-eye")) {
    button.textContent = hidden ? t("Afficher") : t("Masquer");
    return;
  }
  const label = hidden ? t`Afficher ${name}` : t`Masquer ${name}`;
  button.setAttribute("aria-label", label);
  button.title = label;
  button.innerHTML = icon(hidden ? "eye-off" : "eye", 16);
}

function compactControlsHtml(card, name) {
  const hidden = card.classList.contains("card-hidden");
  const label = hidden ? t`Afficher ${name}` : t`Masquer ${name}`;
  return `<div class="move-card move-compact">
      <button class="move-dot" type="button" data-up aria-label="${escapeHtml(t`Avancer ${name}`)}" title="${escapeHtml(t("Avancer"))}">←</button>
      <button class="move-dot move-eye" type="button" data-hide aria-pressed="${hidden}" aria-label="${escapeHtml(label)}" title="${escapeHtml(label)}">${icon(hidden ? "eye-off" : "eye", 16)}</button>
      <button class="move-dot" type="button" data-down aria-label="${escapeHtml(t`Reculer ${name}`)}" title="${escapeHtml(t("Reculer"))}">→</button>
    </div>`;
}

function controlsHtml(card) {
  const name = card.querySelector("h2, .label, .tile-name, .app-tile-name")?.textContent || "";
  const hidden = card.classList.contains("card-hidden");
  if (card.classList.contains("app-tile")) return compactControlsHtml(card, name);
  return `<div class="move-card">
      <button class="btn btn-small" type="button" data-up aria-label="${escapeHtml(t`Monter ${name}`)}">↑</button>
      <button class="btn btn-small" type="button" data-down aria-label="${escapeHtml(t`Descendre ${name}`)}">↓</button>
      <button class="btn btn-small" type="button" data-hide aria-pressed="${hidden}">${hidden ? escapeHtml(t("Afficher")) : escapeHtml(t("Masquer"))}</button>
    </div>`;
}

async function save(screen, grid) {
  const all = cards(grid);
  const body = {
    order: all.map(cardId),
    hidden_items: all.filter((card) => card.classList.contains("card-hidden")).map(cardId),
  };
  try {
    await api(`/api/arrangement/${screen}`, { method: "PUT", json: body });
    return true;
  } catch (error) {
    toast(error.message, true);
    return false;
  }
}

// Ordinateur (souris) : on glisse une carte directement, sans passer par « Ranger » ; c'est enregistré au lâcher.
const directDrag = () => matchMedia("(hover: hover) and (pointer: fine)").matches;
const INTERACTIVE = "button, input, select, textarea, label, summary, [role=switch], .move-card";
const LONG_PRESS = 450; // ms : le doigt posé sans bouger avant que les cartes se rangent
const arranging = (grid) => grid.classList.contains("arranging");

function moveTo(grid, dragged, over) {
  if (!over || over === dragged || over.parentElement !== grid) return;
  const after = [...grid.children].indexOf(over) > [...grid.children].indexOf(dragged);
  grid.insertBefore(dragged, after ? over.nextElementSibling : over);
}

async function setMode(button, grids, active) {
  button.textContent = active ? t("Terminé") : t("Ranger");
  button.setAttribute("aria-pressed", String(active));
  for (const { grid, screen, onSaved } of grids) {
    grid.classList.toggle("arranging", active);
    cards(grid).forEach((card) => {
      card.querySelector(".move-card")?.remove();
      if (active) card.insertAdjacentHTML("afterbegin", controlsHtml(card));
    });
    if (!active && (await save(screen, grid))) onSaved?.();
  }
}

// Les flèches et l'œil (le mode « Ranger », au doigt et au clavier).
function bindControls(grid) {
  grid.addEventListener("click", (event) => {
    const control = event.target.closest("[data-up], [data-down], [data-hide]");
    if (!control || !arranging(grid)) return;
    event.preventDefault(); // une tuile est un lien : pas de navigation pendant le rangement
    const card = control.closest(CARD);
    if (control.hasAttribute("data-hide")) {
      const name = card.querySelector(".app-tile-name")?.textContent || "";
      hideLabel(control, card.classList.toggle("card-hidden"), name);
      return;
    }
    const up = control.hasAttribute("data-up");
    const sibling = up ? card.previousElementSibling : card.nextElementSibling;
    if (!sibling || !sibling.matches(CARD)) return;
    if (up) grid.insertBefore(card, sibling);
    else grid.insertBefore(sibling, card);
    control.focus();
  });
}

// À la souris : toujours glissable (sauf depuis un bouton ou un curseur) ; hors mode « Ranger », enregistré au lâcher.
function bindMouseDrag(grid, screen, onSaved) {
  let dragged = null;
  grid.classList.toggle("drag-direct", directDrag());
  grid.addEventListener("mousedown", (event) => {
    const card = event.target.closest(CARD);
    if (card) card.draggable = directDrag() && !event.target.closest(INTERACTIVE);
  });
  grid.addEventListener("dragstart", (event) => {
    dragged = event.target.closest?.(CARD) || null;
    if (!dragged) return;
    event.dataTransfer.effectAllowed = "move";
    dragged.classList.add("card-dragging");
  });
  grid.addEventListener("dragover", (event) => {
    if (!dragged || dragged.parentElement !== grid) return;
    event.preventDefault();
    moveTo(grid, dragged, event.target.closest(CARD));
  });
  grid.addEventListener("drop", (event) => event.preventDefault());
  grid.addEventListener("dragend", async () => {
    if (!dragged) return;
    dragged.classList.remove("card-dragging");
    dragged = null;
    if (!arranging(grid) && (await save(screen, grid))) onSaved?.();
  });
}

// Au doigt : un appui long passe en mode « Ranger » (comme l'écran d'accueil d'un téléphone), et la carte suit
// le doigt sans le lever ; ailleurs, le doigt fait défiler la page comme d'habitude.
function bindTouchDrag(grid, enter) {
  let press = null;
  const stop = () => {
    clearTimeout(press?.timer);
    press?.card.classList.remove("card-dragging");
    press = null;
  };
  grid.addEventListener("pointerdown", (event) => {
    const card = event.target.closest(CARD);
    if (event.pointerType === "mouse" || !card || event.target.closest(INTERACTIVE)) return;
    press = { card, x: event.clientX, y: event.clientY, dragging: false };
    press.timer = setTimeout(async () => {
      press.dragging = true;
      card.classList.add("card-dragging");
      navigator.vibrate?.(10);
      if (!arranging(grid)) await enter();
    }, LONG_PRESS);
  });
  grid.addEventListener("pointermove", (event) => {
    if (!press) return;
    if (!press.dragging) {
      if (Math.hypot(event.clientX - press.x, event.clientY - press.y) > 10) stop(); // il fait défiler
      return;
    }
    const over = document.elementFromPoint(event.clientX, event.clientY)?.closest(CARD);
    moveTo(grid, press.card, over);
  });
  // Pendant qu'une carte suit le doigt, la page ne défile pas.
  grid.addEventListener("touchmove", (event) => press?.dragging && event.preventDefault(), { passive: false });
  grid.addEventListener("contextmenu", (event) => event.target.closest(CARD) && event.preventDefault());
  // Le lien sous le doigt ne s'ouvre pas à la fin d'un appui long.
  grid.addEventListener(
    "click",
    (event) => {
      if (press?.dragging) event.preventDefault();
    },
    true,
  );
  ["pointerup", "pointercancel"].forEach((name) =>
    grid.addEventListener(name, () => (press?.dragging ? setTimeout(stop) : stop())),
  );
}

/**
 * Ranger un écran. À la souris : glisser une carte, tout simplement. Au doigt : appui long, puis glisser.
 * Le bouton « Ranger » ajoute les flèches et l'œil (masquer une carte, ou ranger au clavier) ; « Terminé » enregistre.
 * `grids` : [{ grid, screen, onSaved }] — une ou plusieurs grilles rangées ensemble (l'Accueil en a deux) ;
 * `onSaved` (facultatif) : appelé une fois le rangement enregistré (le menu suit « Mes outils »).
 */
export function bindOrdering(button, grids) {
  const toggle = () => setMode(button, grids, button.getAttribute("aria-pressed") !== "true");
  button.onclick = toggle;
  for (const { grid, screen, onSaved } of grids) {
    bindControls(grid);
    bindMouseDrag(grid, screen, onSaved);
    bindTouchDrag(grid, toggle);
  }
}
