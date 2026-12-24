// Un bouton qui attend le serveur le montre : juste après un clic, chaque appel au serveur (api) marque le
// bouton cliqué « occupé » (aria-busy) jusqu'à la réponse. Il ne se clique pas deux fois, et un petit cercle
// tourne s'il attend plus d'un instant (css/components.css). Rien à écrire dans chaque écran.
//
// Sommaire :
//   partagé : whileBusy(promise)
//   interne : WINDOW_MS, lastClick, pending, clickedButton
const WINDOW_MS = 400; // un appel lancé dans ce délai après le clic vient de ce bouton
let lastClick = { button: null, time: 0 };
const pending = new WeakMap();

document.addEventListener(
  "click",
  (event) => {
    const button = event.target.closest ? event.target.closest("button.btn") : null;
    lastClick = { button, time: performance.now() };
  },
  true,
);

function clickedButton() {
  const { button, time } = lastClick;
  if (!button || performance.now() - time > WINDOW_MS || !button.isConnected || button.closest("dialog")) return null;
  return button;
}

/** Marque le bouton qui vient d'être cliqué tant que `promise` n'est pas tranchée ; rend la promesse telle quelle. */
export function whileBusy(promise) {
  const button = clickedButton();
  if (!button) return promise;
  pending.set(button, (pending.get(button) || 0) + 1);
  button.setAttribute("aria-busy", "true");
  const done = () => {
    const left = (pending.get(button) || 1) - 1;
    pending.set(button, left);
    if (!left) button.removeAttribute("aria-busy");
  };
  promise.then(done, done);
  return promise;
}
