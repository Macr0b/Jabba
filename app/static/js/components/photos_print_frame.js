// « Cadrer » une photo d'une sélection à imprimer (pages/photos_print.js) : le cadre du format choisi posé sur
// la photo, qu'on déplace au doigt, à la souris ou aux flèches du clavier. Rien n'est touché à l'original :
// seul le point de cadrage est retenu, le recadrage se fait à la copie sur la clé (print_frame.py).
//
// Sommaire :
//   partagé : chooseFrame
//   interne : boxSize, place, bindDrag
import { dialogElement, dialogForm } from "./dialogs.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

// La taille du cadre (en fraction de la photo), dans le sens de la photo : la même règle que print_frame.py.
function boxSize(width, height, ratio) {
  const wanted = width >= height ? ratio : 1 / ratio;
  return width / height > wanted ? [(height * wanted) / width, 1] : [1, width / wanted / height];
}

function place(box, size, focus) {
  const [w, h] = size;
  const left = Math.min(Math.max(focus[0] - w / 2, 0), 1 - w);
  const top = Math.min(Math.max(focus[1] - h / 2, 0), 1 - h);
  Object.assign(box.style, {
    left: left * 100 + "%",
    top: top * 100 + "%",
    width: w * 100 + "%",
    height: h * 100 + "%",
  });
  return [left + w / 2, top + h / 2]; // le point vraiment gardé (le cadre ne sort jamais de la photo)
}

function bindDrag(stage, box, size, state) {
  const moveTo = (event) => {
    const rect = stage.getBoundingClientRect();
    state.focus = place(box, size, [
      (event.clientX - rect.left) / rect.width,
      (event.clientY - rect.top) / rect.height,
    ]);
  };
  stage.onpointerdown = (event) => {
    stage.setPointerCapture(event.pointerId);
    moveTo(event);
    stage.onpointermove = moveTo;
  };
  stage.onpointerup = () => {
    stage.onpointermove = null;
  };
  box.onkeydown = (event) => {
    const step = { ArrowLeft: [-0.05, 0], ArrowRight: [0.05, 0], ArrowUp: [0, -0.05], ArrowDown: [0, 0.05] }[event.key];
    if (!step) return;
    event.preventDefault();
    state.focus = place(box, size, [state.focus[0] + step[0], state.focus[1] + step[1]]);
  };
}

/** Renvoie le point de cadrage choisi [x, y] (de 0 à 1), ou null si on annule. */
export function chooseFrame(item, format) {
  return new Promise((resolve) => {
    const name = item.path.split("/").pop();
    dialogForm.innerHTML = t`<h2>Cadrer pour un ${escapeHtml(format.label)}</h2>
      <p class="note">Déplace le cadre : ce qui est dedans part au tirage. La photo elle-même ne change pas.</p>
      <div class="frame-stage"><img alt="${escapeHtml(name)}" src="/api/photos/thumb?path=${encodeURIComponent(item.path)}&size=1280">
        <div class="frame-box" hidden tabindex="0" role="slider" aria-label="Cadre du tirage : flèches pour le déplacer"></div></div>
      <div class="actions"><button class="btn" value="no" type="submit" formnovalidate>Annuler</button>
      <button class="btn btn-primary" value="yes" type="submit">Garder ce cadrage</button></div>`;
    const stage = dialogForm.querySelector(".frame-stage");
    const box = dialogForm.querySelector(".frame-box");
    const image = stage.querySelector("img");
    const state = { focus: item.focus || [0.5, 0.5] };
    const ready = () => {
      const size = boxSize(image.naturalWidth, image.naturalHeight, format.ratio);
      state.focus = place(box, size, state.focus);
      bindDrag(stage, box, size, state);
      box.hidden = false;
    };
    if (image.complete && image.naturalWidth) ready();
    else image.onload = ready; // déjà en mémoire : l'image a pu finir avant
    let confirmed = false;
    dialogForm.onsubmit = (event) => {
      confirmed = event.submitter?.value === "yes";
    };
    dialogElement.onclose = () => {
      dialogForm.onsubmit = null;
      resolve(confirmed ? state.focus.map((value) => Math.round(value * 1000) / 1000) : null);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
  });
}
