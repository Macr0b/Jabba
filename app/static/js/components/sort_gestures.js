// Gestes et touches de l'écran Trier (pages/photos_sort.js). Au doigt, sur la photo : glisser vers le haut
// = le dossier proposé, vers le bas = la corbeille, vers la gauche = passer, vers la droite = revenir. La
// photo suit le doigt ; en dessous de 80 px, elle revient à sa place sans rien faire.
// Au clavier : 1 à 9 = les dossiers, Entrée ou ↑ = le dossier proposé, Suppr = la corbeille, → = passer,
// ← = revenir, J = toute la journée, N = nouveau dossier, ⌘Z (ou U) = annuler.
//
// Sommaire :
//   partagé : bindSwipe, keyAction
//   interne : SWIPE
import { dialogElement } from "./dialogs.js";

const SWIPE = 80; // px : en dessous, ce n'est pas un geste

/** handlers : {up, down, left, right} ; la photo `element` suit le doigt pendant le geste. */
export function bindSwipe(element, handlers) {
  let start = null;
  element.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    start = { x: event.clientX, y: event.clientY, id: event.pointerId };
    element.setPointerCapture(event.pointerId);
    element.classList.add("dragging");
  });
  element.addEventListener("pointermove", (event) => {
    if (!start || event.pointerId !== start.id) return;
    element.style.transform = `translate(${event.clientX - start.x}px, ${event.clientY - start.y}px)`;
  });
  const finish = (event) => {
    if (!start || event.pointerId !== start.id) return;
    const dx = event.clientX - start.x;
    const dy = event.clientY - start.y;
    start = null;
    element.classList.remove("dragging");
    element.style.transform = "";
    if (event.type === "pointercancel") return;
    if (Math.abs(dy) >= Math.abs(dx) && Math.abs(dy) >= SWIPE) (dy < 0 ? handlers.up : handlers.down)?.();
    else if (Math.abs(dx) >= SWIPE) (dx < 0 ? handlers.left : handlers.right)?.();
  };
  element.addEventListener("pointerup", finish);
  element.addEventListener("pointercancel", finish);
}

/** La commande d'une touche (ou null) : {folder: n}, "suggested", "trash", "skip", "back", "day", "new", "undo". */
export function keyAction(event) {
  if (dialogElement.open || /INPUT|TEXTAREA|SELECT/.test(event.target.tagName)) return null;
  const command = event.metaKey || event.ctrlKey;
  if (command && event.key.toLowerCase() === "z") return "undo";
  if (command || event.altKey) return null;
  if (/^[1-9]$/.test(event.key)) return { folder: +event.key - 1 };
  const keys = {
    Enter: "suggested",
    ArrowUp: "suggested",
    Delete: "trash",
    Backspace: "trash",
    ArrowRight: "skip",
    ArrowLeft: "back",
    j: "day",
    n: "new",
    u: "undo",
  };
  return keys[event.key] || keys[event.key.toLowerCase()] || null;
}
