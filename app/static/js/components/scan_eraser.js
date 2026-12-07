// Numériser : la gomme. Sur l'aperçu d'une page, on trace au doigt (ou à la souris) un rectangle sur ce
// qui gêne — un doigt qui tenait la feuille, une agrafe, une note au crayon — et le serveur le repeint
// couleur papier (scan_seul.py, _erase), dans l'aperçu comme dans le PDF. « ↶ » retire la dernière zone.
// Les zones sont en fraction de la page redressée : elles suivent si la page est réaffichée plus grande.
//
// Sommaire :
//   partagé : eraserHtml(page, index), bindEraser(item, page, changed)
//   interne : MIN_SIZE, zoneRect, fraction
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const MIN_SIZE = 0.01; // un toucher sans glisser ne gomme rien

const zoneRect = ([x0, y0, x1, y1], extra = "") =>
  `<rect${extra} x="${Math.min(x0, x1) * 1000}" y="${Math.min(y0, y1) * 1000}" width="${Math.abs(x1 - x0) * 1000}" height="${Math.abs(y1 - y0) * 1000}"/>`;

export function eraserHtml(page, index) {
  const label = escapeHtml(t`Page ${index + 1}`);
  const zones = (page.erase || []).map((zone) => zoneRect(zone)).join("");
  return `<div class="scan-result scan-eraser"><img src="${page.preview || page.url}" alt="${label}">
      <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-label="${escapeHtml(t("Trace un rectangle sur ce qu'il faut effacer"))}">${zones}</svg></div>
    <p class="note">${escapeHtml(t("Trace un rectangle sur ce qu'il faut effacer (doigt, agrafe…) : il est repeint couleur papier."))}</p>`;
}

function fraction(svg, event) {
  const box = svg.getBoundingClientRect();
  const clamp = (value) => Math.min(1, Math.max(0, value));
  return [clamp((event.clientX - box.left) / box.width), clamp((event.clientY - box.top) / box.height)];
}

/** Le tracé d'une zone ; `changed()` quand une zone est ajoutée (l'aperçu est alors redemandé). */
export function bindEraser(item, page, changed) {
  const svg = item.querySelector(".scan-eraser svg");
  if (!svg) return;
  svg.onpointerdown = (event) => {
    event.preventDefault();
    svg.setPointerCapture(event.pointerId);
    const start = fraction(svg, event);
    svg.insertAdjacentHTML("beforeend", zoneRect([...start, ...start], ' class="drawing"'));
    const drawing = svg.lastElementChild;
    let zone = [...start, ...start];
    svg.onpointermove = (move) => {
      zone = [...start, ...fraction(svg, move)];
      const [x0, y0, x1, y1] = zone;
      drawing.setAttribute("x", Math.min(x0, x1) * 1000);
      drawing.setAttribute("y", Math.min(y0, y1) * 1000);
      drawing.setAttribute("width", Math.abs(x1 - x0) * 1000);
      drawing.setAttribute("height", Math.abs(y1 - y0) * 1000);
    };
    svg.onpointerup = () => {
      svg.onpointermove = svg.onpointerup = null;
      const [x0, y0, x1, y1] = zone;
      if (Math.abs(x1 - x0) < MIN_SIZE || Math.abs(y1 - y0) < MIN_SIZE) return drawing.remove();
      page.erase = [
        ...(page.erase || []),
        [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)],
      ].slice(-30);
      changed();
    };
  };
}
