// Numériser : l'appareil photo dans Jabba, avec capture automatique, comme une appli de scanner. La caméra reste
// ouverte ; Jabba cherche la feuille plusieurs fois par seconde (components/doc_corners.js) et dessine
// son contour ; quand la feuille est trouvée et ne bouge plus pendant un instant, la page est prise
// toute seule (un flash, un « clic » vibré), puis on attend une autre feuille (jamais deux fois la même). « Prendre » déclenche à
// la main ; « Auto » s'arrête d'un toucher. Sans caméra possible (navigateur, autorisation refusée), le
// bouton habituel « Prendre une page » reste là.
//
// Sommaire :
//   partagé : cameraAvailable(), openCamera(onPage) → une promesse résolue à la fermeture
//   interne : CHECK_EVERY, STEADY_CHECKS, STILL, NEXT_PAGE_PAUSE, NEW_SHEET, cameraHtml, moved, changedSheet, grab, outline, showInTray
import { findSheet } from "./doc_corners.js";
import { escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const CHECK_EVERY = 250; // ms entre deux recherches de la feuille
const STEADY_CHECKS = 6; // la feuille immobile pendant 6 recherches (1,5 s) : on prend la page
const STILL = 0.02; // « immobile » : aucun coin n'a bougé de plus de 2 % de l'image
const NEXT_PAGE_PAUSE = 2500; // après une prise, le temps de poser la feuille suivante
const NEW_SHEET = 0.08; // une autre feuille : retirée du cadre, ou un coin déplacé de plus de 8 %

export const cameraAvailable = () => Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);

function cameraHtml() {
  return `<div class="scan-camera" role="dialog" aria-modal="true" aria-label="${escapeHtml(t("Appareil photo"))}">
      <div class="scan-view"><video playsinline muted autoplay></video><svg viewBox="0 0 1000 1000"><polygon points=""/></svg></div>
      <p class="scan-hint" aria-live="polite">${escapeHtml(t("Cadre la feuille sur un fond plus sombre…"))}</p>
      <div class="actions"><button class="scan-tray" type="button" data-close hidden aria-label="${escapeHtml(t("Voir les pages prises"))}"><img alt=""><span class="scan-count"></span></button>
        <button class="btn" type="button" data-close>${escapeHtml(t("Terminé"))}</button>
        <button class="btn btn-primary scan-shutter" type="button" data-shoot>${escapeHtml(t("Prendre"))}</button>
        <button class="btn" type="button" data-auto aria-pressed="true">${escapeHtml(t("Auto"))}</button></div></div>`;
}

const moved = (a, b) =>
  !a || !b || a.some(([x, y], i) => Math.abs(x - b[i][0]) > STILL || Math.abs(y - b[i][1]) > STILL);

/** Une autre feuille que celle déjà prise : retirée du cadre, ou nettement déplacée. */
const changedSheet = (now, shot) =>
  !now || now.some(([x, y], i) => Math.abs(x - shot[i][0]) > NEW_SHEET || Math.abs(y - shot[i][1]) > NEW_SHEET);

/** L'image de la caméra en ce moment, sur un canvas (petit pour chercher, en grand pour la page). */
function grab(video, maxSide) {
  const scale = Math.min(1, maxSide / Math.max(video.videoWidth, video.videoHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  return canvas;
}

/** Le contour sur l'image : le dessin a les mêmes proportions que la vidéo (tous deux « contain »). */
function outline(box, video, corners) {
  const [width, height] = [video.videoWidth, video.videoHeight];
  box.querySelector("svg").setAttribute("viewBox", `0 0 ${width} ${height}`);
  const points = corners ? corners.map(([x, y]) => `${x * width},${y * height}`).join(" ") : "";
  box.querySelector("polygon").setAttribute("points", points);
  box.classList.toggle("found", Boolean(corners));
}

/** Comme une appli de scanner : la dernière page prise en vignette, avec le nombre de pages ; la toucher termine. */
function showInTray(box, blob, taken) {
  const tray = box.querySelector(".scan-tray");
  const image = tray.querySelector("img");
  if (image.src) URL.revokeObjectURL(image.src);
  image.src = URL.createObjectURL(blob);
  tray.querySelector(".scan-count").textContent = String(taken);
  tray.hidden = false;
  tray.classList.remove("pop");
  void tray.offsetWidth; // relance la petite animation à chaque page
  tray.classList.add("pop");
}

/** Ouvre la caméra ; `onPage(file)` reçoit chaque page prise (un fichier JPEG, comme une photo). */
export async function openCamera(onPage) {
  const stream = await navigator.mediaDevices.getUserMedia({
    video: { facingMode: "environment", width: { ideal: 2560 }, height: { ideal: 1440 } },
    audio: false,
  });
  document.body.insertAdjacentHTML("beforeend", cameraHtml());
  const box = document.body.lastElementChild;
  const video = box.querySelector("video");
  const hint = box.querySelector(".scan-hint");
  video.srcObject = stream;
  let auto = true;
  let last = null;
  let steady = 0;
  let pausedUntil = 0;
  let taken = 0;
  let shotCorners = null; // la feuille déjà prise : on ne la reprend pas tant qu'elle n'a pas changé

  const shoot = () =>
    new Promise((resolve) =>
      grab(video, 2600).toBlob(
        async (blob) => {
          if (!blob) return resolve(); // la caméra n'a pas encore d'image (elle démarre) : pas de page vide
          taken += 1;
          box.classList.add("flash");
          setTimeout(() => box.classList.remove("flash"), 200);
          if (navigator.vibrate) navigator.vibrate(30);
          hint.textContent = t`Page ${taken} prise — pose la suivante`;
          showInTray(box, blob, taken);
          pausedUntil = Date.now() + NEXT_PAGE_PAUSE;
          steady = 0;
          await onPage(new File([blob], `page-${taken}.jpg`, { type: "image/jpeg" }));
          resolve();
        },
        "image/jpeg",
        0.9,
      ),
    );

  const timer = setInterval(() => {
    if (!video.videoWidth) return;
    const corners = findSheet(grab(video, 320));
    outline(box, video, corners);
    steady = corners && !moved(corners, last) ? steady + 1 : 0;
    last = corners;
    if (shotCorners && changedSheet(corners, shotCorners)) shotCorners = null; // la feuille a changé : prêt
    if (Date.now() < pausedUntil) return; // « Page N prise » reste affiché le temps de changer de feuille
    if (!corners) hint.textContent = t("Cadre la feuille sur un fond plus sombre…");
    else if (auto && shotCorners) hint.textContent = t("Pose la page suivante…");
    else if (auto && steady >= STEADY_CHECKS) shoot();
    else if (auto) hint.textContent = t("Ne bouge plus…");
  }, CHECK_EVERY);

  return new Promise((resolve) => {
    box.querySelector("[data-shoot]").onclick = () => shoot();
    box.querySelector("[data-auto]").onclick = (event) => {
      auto = !auto;
      event.currentTarget.setAttribute("aria-pressed", String(auto));
    };
    const close = () => {
      clearInterval(timer);
      stream.getTracks().forEach((track) => track.stop());
      const image = box.querySelector(".scan-tray img");
      if (image.src) URL.revokeObjectURL(image.src);
      box.remove();
      resolve(taken);
    };
    box.querySelectorAll("[data-close]").forEach((button) => (button.onclick = close));
  });
}
