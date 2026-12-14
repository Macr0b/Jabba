// Remplir et signer : dessiner sa signature (ou son paraphe) au doigt (ou à la souris), comme dans les applis de signature.
// Le tracé est gardé pour ce compte sur le serveur (/api/papers/signature) : on ne signe qu'une fois.
// Une signature : {ratio: largeur / hauteur, strokes: [[[x, y], …], …]}, points de 0 à 1 dans son cadre.
//
// Sommaire :
//   partagé : drawSignature(), signatureSvg(signature, extra)
//   interne : RATIO, padHtml, trace, normalized
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";
import { dialogElement, dialogForm } from "./dialogs.js";

const RATIO = 3; // un cadre trois fois plus large que haut, comme une ligne « Signature »

export function signatureSvg(signature, extra = "") {
  const paths = signature.strokes
    .map(
      (stroke) =>
        `M${stroke.map(([x, y]) => `${(x * 300).toFixed(1)} ${((y * 300) / signature.ratio).toFixed(1)}`).join("L")}`,
    )
    .join("");
  return `<svg viewBox="0 0 300 ${(300 / signature.ratio).toFixed(1)}" preserveAspectRatio="none"${extra}><path d="${paths}"/></svg>`;
}

function padHtml(initials) {
  const title = initials ? t("Ton paraphe") : t("Ta signature");
  const note = initials
    ? t("Tes initiales dans le cadre, avec le doigt. Il est gardé pour la prochaine fois.")
    : t("Signe dans le cadre avec le doigt. Elle est gardée pour la prochaine fois.");
  return t`<h2>${escapeHtml(title)}</h2><p class="note">${escapeHtml(note)}</p>
    <canvas class="sign-pad" width="900" height="300" aria-label="${escapeHtml(t("Cadre de signature"))}"></canvas>
    <div class="actions"><button class="btn" type="button" data-clear>Effacer</button>
      <button class="btn" value="no" type="submit">Annuler</button>
      <button class="btn btn-primary" value="yes" type="submit">${escapeHtml(initials ? t("Utiliser ce paraphe") : t("Utiliser cette signature"))}</button></div>`;
}

/** Le tracé au doigt sur le canevas ; remplit `strokes` (en points du canevas). */
function trace(canvas, strokes) {
  const pen = canvas.getContext("2d");
  pen.lineWidth = 6;
  pen.lineCap = pen.lineJoin = "round";
  pen.strokeStyle = "#14205c";
  const at = (event) => {
    const box = canvas.getBoundingClientRect();
    return [
      ((event.clientX - box.left) / box.width) * canvas.width,
      ((event.clientY - box.top) / box.height) * canvas.height,
    ];
  };
  canvas.onpointerdown = (event) => {
    event.preventDefault();
    canvas.setPointerCapture(event.pointerId);
    const stroke = [at(event)];
    strokes.push(stroke);
    pen.beginPath();
    pen.moveTo(...stroke[0]);
    canvas.onpointermove = (move) => {
      const point = at(move);
      const [lastX, lastY] = stroke.at(-1);
      if (Math.hypot(point[0] - lastX, point[1] - lastY) < 3) return; // moins de points, même tracé
      stroke.push(point);
      pen.lineTo(...point);
      pen.stroke();
    };
  };
  canvas.onpointerup = canvas.onpointercancel = () => (canvas.onpointermove = null);
}

/** Recadrée sur le tracé (un peu de marge), points de 0 à 1 : la signature garde ses proportions. */
function normalized(strokes) {
  const points = strokes.flat();
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const margin = 8;
  const left = Math.min(...xs) - margin;
  const top = Math.min(...ys) - margin;
  const width = Math.max(...xs) + margin - left;
  const height = Math.max(Math.max(...ys) + margin - top, width / 10);
  const round = (value) => Math.round(value * 1000) / 1000;
  return {
    ratio: Math.min(10, Math.max(0.2, width / height)),
    strokes: strokes.map((stroke) => stroke.map(([x, y]) => [round((x - left) / width), round((y - top) / height)])),
  };
}

/** Ouvre le cadre ; renvoie la signature (ou le paraphe, cadre moins large) dessinée, ou null si on annule
 * ou si rien n'est tracé. */
export function drawSignature(mark = "signature") {
  return new Promise((resolve) => {
    const initials = mark === "initials";
    dialogForm.innerHTML = padHtml(initials);
    const canvas = dialogForm.querySelector("canvas");
    if (initials) canvas.width = 600; // un cadre deux fois plus large que haut : des initiales
    canvas.style.aspectRatio = String(initials ? 2 : RATIO);
    let strokes = [];
    trace(canvas, strokes);
    dialogForm.querySelector("[data-clear]").onclick = () => {
      canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
      strokes.length = 0;
    };
    dialogElement.onclose = () => {
      strokes = strokes.filter((stroke) => stroke.length);
      resolve(dialogElement.returnValue === "yes" && strokes.length ? normalized(strokes) : null);
    };
    dialogElement.returnValue = "";
    dialogElement.showModal();
  });
}
