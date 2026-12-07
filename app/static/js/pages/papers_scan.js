// Papiers : numériser avec le téléphone, comme une appli de scanner. La caméra dans Jabba avec capture automatique
// (components/scan_camera.js), ou chaque page en photo (l'appareil photo du téléphone), Jabba repère les bords de la feuille (components/doc_corners.js) — 4 poignées à
// ajuster au doigt avec une loupe (« Recadrer ») —, on tourne, on choisit le filtre (Couleur nette, Noir et
// blanc, Gris, Original), et chaque page montre le résultat calculé par le serveur (components/scan_preview.js)
// avant de terminer ; on range les pages, puis « Terminer » : le serveur redresse et assemble un PDF, qui entre
// dans Papiers et y est lu et rendu cherchable (services/papers_scan.py) — ou, « Sur cet appareil », part vers le
// téléphone ou l'ordinateur sans rien laisser sur le serveur (components/scan_destination.js).
//
// Sommaire :
//   partagé : showScanner()
//   interne : MAX_SIDE, pages, folder, mode, destination, loadPhoto, cornersHtml, resultHtml, pageHtml, redrawPage, refreshPreview, finishHtml, scannerHtml, isPdf, pdfAsPhotos, bindDrop, render, LOUPE, moveLoupe, bindHandles, bindPage, bindGrip, startOver, toPapers, showReady, finish
import { toast } from "../components/dialogs.js";
import { detectCorners } from "../components/doc_corners.js";
import { pickPaperFolder } from "../components/papers_folder_picker.js";
import { cameraAvailable, openCamera } from "../components/scan_camera.js";
import {
  destinationHtml,
  fetchPdf,
  readDestination,
  readyHtml,
  rememberDestination,
  saveOnDevice,
} from "../components/scan_destination.js";
import { bindEraser, eraserHtml } from "../components/scan_eraser.js";
import { FILTERS, isCurrent, loadPreview } from "../components/scan_preview.js";
import { api } from "../core/api.js";
import { $, content, escapeHtml } from "../core/dom.js";
import { t } from "../core/i18n.js";

const MAX_SIDE = 2600; // assez pour lire un texte fin, sans envoyer 12 Mo par page
let pages = []; // {image (JPEG base64), url, corners, rotate, filter, ratio, editing, preview}
let folder = ""; // « Ranger dans… » choisi avant de terminer ("" : rangement automatique)
let mode = "pages"; // "card" : recto et verso d'une carte sur une même page ; "book" : livre ouvert, 2 pages par photo
let destination = readDestination(); // "papers" (sur le serveur) ou "device" (ce téléphone, cet ordinateur)

/** Une photo → réduite, en JPEG, et ses coins repérés. */
function loadPhoto(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      const scale = Math.min(1, MAX_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.naturalWidth * scale);
      canvas.height = Math.round(image.naturalHeight * scale);
      canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      const jpeg = canvas.toDataURL("image/jpeg", 0.85);
      resolve({
        image: jpeg.split(",")[1],
        url: jpeg,
        corners: detectCorners(canvas),
        rotate: 0,
        filter: "auto",
        editing: false, // false : on voit le résultat ; true : les 4 coins, avec la loupe
        ratio: canvas.width / canvas.height,
      });
    };
    image.onerror = () => reject(new Error(t("Photo illisible.")));
    image.src = url;
  });
}

/** Le recadrage : la photo, le contour et les 4 poignées (avec la loupe). */
function cornersHtml(page, index) {
  const points = page.corners.map(([x, y]) => `${x * 1000},${y * 1000}`).join(" ");
  const handles = page.corners
    .map(
      ([x, y], corner) =>
        `<circle class="scan-handle" data-corner="${corner}" cx="${x * 1000}" cy="${y * 1000}" r="34"><title>${escapeHtml(t("Glisser pour ajuster le coin"))}</title></circle>`,
    )
    .join("");
  return `<div class="scan-frame" style="aspect-ratio:${page.ratio}">
      <img src="${page.url}" alt="${escapeHtml(t`Page ${index + 1}`)}">
      <svg viewBox="0 0 1000 1000" preserveAspectRatio="none"><polygon points="${points}"/>${handles}</svg></div>`;
}

/** Le résultat : la page telle qu'elle sera dans le PDF (aperçu du serveur), ou la photo en attendant. */
function resultHtml(page, index) {
  const label = escapeHtml(t`Page ${index + 1}`);
  return isCurrent(page)
    ? `<div class="scan-result"><img src="${page.preview}" alt="${label}"></div>`
    : `<div class="scan-result loading"><img src="${page.url}" alt="${label}"><span>${escapeHtml(t("Aperçu…"))}</span></div>`;
}

function pageHtml(page, index) {
  const filters = FILTERS();
  const edit = page.editing
    ? `<button class="btn btn-small btn-primary" type="button" data-edit>${escapeHtml(t("Valider les coins"))}</button>`
    : `<button class="btn btn-small" type="button" data-edit>${escapeHtml(t("Recadrer"))}</button>`;
  const view = page.editing
    ? cornersHtml(page, index)
    : page.erasing
      ? eraserHtml(page, index)
      : resultHtml(page, index);
  const eraser = page.erasing
    ? `<button class="btn btn-small btn-primary" type="button" data-erase>${escapeHtml(t("Fin de la gomme"))}</button>`
    : `<button class="btn btn-small" type="button" data-erase${page.editing ? " disabled" : ""}>${escapeHtml(t("Gomme"))}</button>`;
  const undo = page.erase?.length
    ? `<button class="btn btn-small" type="button" data-unerase aria-label="${escapeHtml(t("Retirer la dernière zone gommée"))}">↶</button>`
    : "";
  return `<li class="scan-page card pad${mode === "book" ? " book" : ""}" data-page="${index}">
      ${view}
      <div class="actions"><button class="btn btn-small scan-grip" type="button" data-grip aria-label="${escapeHtml(t`Déplacer la page ${index + 1}`)}" title="${escapeHtml(t("Glisser pour changer l'ordre"))}">⠿</button><strong>${escapeHtml(t`Page ${index + 1}`)}</strong>
        ${edit}${eraser}${undo}
        <select data-filter aria-label="${escapeHtml(t("Filtre"))}">${Object.entries(filters)
          .map(
            ([value, label]) =>
              `<option value="${value}"${value === page.filter ? " selected" : ""}>${escapeHtml(label)}</option>`,
          )
          .join("")}</select>
        <button class="btn btn-small" type="button" data-rotate aria-label="${escapeHtml(t("Tourner"))}">↻ ${page.rotate ? page.rotate + "°" : ""}</button>
        <button class="btn btn-small" type="button" data-up aria-label="${escapeHtml(t("Plus tôt"))}"${index ? "" : " disabled"}>←</button>
        <button class="btn btn-small" type="button" data-remove aria-label="${escapeHtml(t`Retirer la page ${index + 1}`)}">×</button></div></li>`;
}

/** Redessine une seule page (pas tout l'écran : le titre tapé et le défilement restent). */
function redrawPage(index) {
  const item = content.querySelector(`.scan-page[data-page="${index}"]`);
  if (!item) return;
  item.outerHTML = pageHtml(pages[index], index);
  bindPage(content.querySelector(`.scan-page[data-page="${index}"]`));
}

/** Demande l'aperçu d'une page, puis la redessine. */
function refreshPreview(page) {
  loadPreview(page).then(
    (url) => {
      const index = pages.indexOf(page);
      if (!url) return;
      if (index >= 0 && !page.editing) redrawPage(index);
    },
    (error) => toast(error.message, true),
  );
}

function finishHtml() {
  const where = folder ? folder.replaceAll("/", " › ") : t("Rangement automatique");
  const place =
    destination === "papers"
      ? `<button class="btn" type="button" id="scan-folder">📁 ${escapeHtml(where)}</button>`
      : "";
  return t`<form class="inline-form scan-finish" id="scan-finish"><input name="title" maxlength="120" placeholder="Titre (facultatif)" aria-label="Titre du document">
      ${place}<button class="btn btn-primary" type="submit">Terminer (${pages.length} page${pages.length > 1 ? "s" : ""})</button></form>`;
}

function scannerHtml() {
  return t`<a hidden data-parent href="#/papiers">Papiers</a>
    <div class="header"><div><h1>Numériser</h1><p class="subtitle">Pose la feuille sur un fond plus sombre, bien éclairée, puis prends-la en photo. Ajuste les coins si besoin.</p></div></div>
    <div class="actions scan-take">
      ${cameraAvailable() ? `<button class="btn btn-primary" type="button" id="scan-live">${t("📷 Scanner (capture automatique)")}</button>` : ""}
      <label class="btn${cameraAvailable() ? "" : " btn-primary"}">Prendre une page<input type="file" accept="image/*" capture="environment" id="scan-camera" hidden></label>
      <label class="btn">Photos ou PDF<input type="file" accept="image/*,application/pdf" multiple id="scan-photos" hidden></label></div>
    <p class="note scan-drop-hint">Sur l'ordinateur : glisse ici des photos ou un PDF.</p>
    <div class="stock-chips scan-modes" role="group" aria-label="Que numériser">
      <button class="stock-chip" type="button" data-mode="pages" aria-pressed="${mode === "pages"}">Document</button>
      <button class="stock-chip" type="button" data-mode="card" aria-pressed="${mode === "card"}">Carte (recto + verso sur une page)</button>
      <button class="stock-chip" type="button" data-mode="book" aria-pressed="${mode === "book"}">Livre ouvert (2 pages par photo)</button></div>
    <ol class="scan-pages">${pages.map(pageHtml).join("")}</ol>
    ${pages.length ? `${destinationHtml(destination)}${finishHtml()}` : t`<p class="note">Pas encore de page.</p>`}`;
}

const LOUPE = { size: 132, zoom: 3, lift: 96 }; // diamètre, grossissement, hauteur au-dessus du doigt

/** La loupe des applis de scanner : pendant qu'on tire un coin, un rond grossi 3 fois, au-dessus du doigt (en
 * dessous près du haut de l'écran), avec une croix au point exact. Le doigt ne cache plus le coin. */
function moveLoupe(loupe, page, box, x, y) {
  const { size, zoom, lift } = LOUPE;
  const left = Math.min(window.innerWidth - size - 4, Math.max(4, box.left + x * box.width - size / 2));
  const above = box.top + y * box.height - lift - size / 2;
  const top = above > 4 ? above : box.top + y * box.height + lift - size / 2;
  Object.assign(loupe.style, { left: `${left}px`, top: `${top}px` });
  Object.assign(loupe.firstChild.style, {
    backgroundImage: `url("${page.url}")`,
    backgroundSize: `${box.width * zoom}px ${box.height * zoom}px`,
    backgroundPosition: `${size / 2 - x * box.width * zoom}px ${size / 2 - y * box.height * zoom}px`,
  });
}

/** Les 4 poignées : glisser au doigt ou à la souris, avec la loupe. */
function bindHandles(item, page) {
  const svg = item.querySelector("svg");
  item.querySelectorAll(".scan-handle").forEach((handle) => {
    handle.onpointerdown = (event) => {
      event.preventDefault();
      handle.setPointerCapture(event.pointerId);
      const corner = Number(handle.dataset.corner);
      const loupe = document.createElement("div");
      loupe.className = "scan-loupe";
      loupe.setAttribute("aria-hidden", "true");
      loupe.innerHTML = "<div></div>"; // l'image ; la croix par-dessus
      document.body.appendChild(loupe);
      moveLoupe(loupe, page, svg.getBoundingClientRect(), ...page.corners[corner]);
      handle.onpointermove = (move) => {
        const box = svg.getBoundingClientRect();
        const x = Math.min(1, Math.max(0, (move.clientX - box.left) / box.width));
        const y = Math.min(1, Math.max(0, (move.clientY - box.top) / box.height));
        page.corners[corner] = [x, y];
        handle.setAttribute("cx", x * 1000);
        handle.setAttribute("cy", y * 1000);
        svg
          .querySelector("polygon")
          .setAttribute("points", page.corners.map(([px, py]) => `${px * 1000},${py * 1000}`).join(" "));
        moveLoupe(loupe, page, box, x, y);
      };
      handle.onpointerup = handle.onpointercancel = () => {
        handle.onpointermove = null;
        loupe.remove();
      };
    };
  });
}

function bindPage(item) {
  const index = Number(item.dataset.page);
  const page = pages[index];
  if (page.editing) bindHandles(item, page);
  else if (!isCurrent(page)) refreshPreview(page); // aperçu à jour : rien à redemander
  item.querySelector("[data-edit]").onclick = () => {
    page.editing = !page.editing; // « Valider les coins » : retour au résultat, recalculé
    page.erasing = false;
    redrawPage(index);
  };
  item.querySelector("[data-erase]").onclick = () => {
    page.erasing = !page.erasing;
    redrawPage(index);
  };
  const undo = item.querySelector("[data-unerase]");
  if (undo)
    undo.onclick = () => {
      page.erase = page.erase.slice(0, -1);
      redrawPage(index);
    };
  if (page.erasing) bindEraser(item, page, () => redrawPage(index));
  item.querySelector("[data-filter]").onchange = (event) => {
    page.filter = event.target.value;
    redrawPage(index);
  };
  item.querySelector("[data-rotate]").onclick = () => {
    page.rotate = (page.rotate + 90) % 360;
    redrawPage(index);
  };
  item.querySelector("[data-up]").onclick = () => {
    [pages[index - 1], pages[index]] = [pages[index], pages[index - 1]];
    render();
  };
  item.querySelector("[data-remove]").onclick = () => {
    pages.splice(index, 1);
    render();
  };
  bindGrip(item, index);
}

/** Changer l'ordre des pages en les glissant par la poignée ⠿ (comme dans les applis de scanner) ; ← reste pour le clavier. */
function bindGrip(item, index) {
  const grip = item.querySelector("[data-grip]");
  grip.onpointerdown = (event) => {
    event.preventDefault();
    grip.setPointerCapture(event.pointerId);
    item.classList.add("dragging");
    let target = index;
    grip.onpointermove = (move) => {
      const over = document.elementFromPoint(move.clientX, move.clientY)?.closest(".scan-page");
      content.querySelectorAll(".scan-page.drop-target").forEach((page) => page.classList.remove("drop-target"));
      if (over && over !== item) {
        over.classList.add("drop-target");
        target = Number(over.dataset.page);
      } else target = index;
    };
    grip.onpointerup = grip.onpointercancel = () => {
      grip.onpointermove = null;
      item.classList.remove("dragging");
      if (target === index) return render();
      const [moved] = pages.splice(index, 1);
      pages.splice(target, 0, moved);
      render();
    };
  };
}

function startOver() {
  pages = [];
  folder = "";
  mode = "pages";
}

async function toPapers(json) {
  const document = await api("/api/papers/scan", { method: "POST", json });
  startOver();
  toast(t("Document numérisé : lecture en cours"));
  location.hash = `#/papiers?doc=${encodeURIComponent(document.id)}`;
}

/** « Sur cet appareil » : le PDF prêt, puis « Enregistrer… » (un toucher de plus : le téléphone l'exige). */
function showReady(file, json) {
  content.innerHTML = readyHtml(file);
  $("#scan-save-device").onclick = async () => {
    if (await saveOnDevice(file)) toast(t("PDF enregistré sur cet appareil"));
  };
  $("#scan-also-papers").onclick = () => toPapers(json).catch((error) => toast(error.message, true));
  $("#scan-again").onclick = () => {
    startOver();
    render();
  };
}

async function finish(form) {
  const button = form.querySelector("[type=submit]");
  button.disabled = true;
  button.textContent = t("Assemblage…");
  try {
    const json = {
      title: form.elements.namedItem("title").value,
      folder,
      mode,
      pages: pages.map(({ image, corners, rotate, filter, erase }) => ({
        image,
        corners,
        rotate,
        filter,
        erase: erase || [],
      })),
    };
    if (destination === "device") showReady(await fetchPdf(json), json);
    else await toPapers(json);
  } catch (error) {
    toast(error.message, true);
    button.disabled = false;
    button.textContent = t("Terminer");
  }
}

const isPdf = (file) => file.type === "application/pdf" || /\.pdf$/i.test(file.name || "");

/** Un PDF venu de l'ordinateur : ses pages, rendues par le serveur, comme des photos à recadrer et filtrer. */
async function pdfAsPhotos(file) {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch("/api/papers/scan/pdf-pages", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-Jabba": "1" },
    body,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || t("Ce PDF ne se lit pas."));
  return data.pages.map(
    (page) => new Blob([Uint8Array.from(atob(page), (c) => c.charCodeAt(0))], { type: "image/jpeg" }),
  );
}

/** Glisser-déposer sur l'écran de numérisation (ordinateur) : photos et PDF entrent comme des pages. */
function bindDrop(add) {
  const area = content; // l'écran entier ; ignoré dès qu'on a quitté la numérisation
  const here = () => Boolean(area.querySelector(".scan-take"));
  area.ondragover = (event) => {
    if (!here() || ![...(event.dataTransfer?.types || [])].includes("Files")) return;
    event.preventDefault();
    area.classList.add("scan-dropping");
  };
  area.ondragleave = (event) => {
    if (!area.contains(event.relatedTarget)) area.classList.remove("scan-dropping");
  };
  area.ondrop = (event) => {
    if (!here() || !event.dataTransfer?.files?.length) return;
    event.preventDefault();
    area.classList.remove("scan-dropping");
    add([...event.dataTransfer.files].filter((file) => isPdf(file) || file.type.startsWith("image/")));
  };
}

function render() {
  content.innerHTML = scannerHtml();
  const add = async (files) => {
    for (const file of files) {
      try {
        if (isPdf(file)) for (const page of await pdfAsPhotos(file)) pages.push(await loadPhoto(page));
        else pages.push(await loadPhoto(file));
      } catch (error) {
        toast(error.message, true);
      }
    }
    render();
  };
  bindDrop(add);
  $("#scan-camera").onchange = (event) => add(event.target.files);
  const live = $("#scan-live");
  if (live)
    live.onclick = async () => {
      try {
        // Chaque page prise arrive comme une photo ; l'écran se redessine à la fermeture de la caméra.
        await openCamera(async (file) => pages.push(await loadPhoto(file)));
      } catch {
        toast(t("La caméra n'est pas accessible : autorise-la, ou utilise « Prendre une page »."), true);
      }
      render();
    };
  content.querySelectorAll("[data-mode]").forEach((chip) => {
    chip.onclick = () => {
      mode = chip.dataset.mode;
      render();
    };
  });
  content.querySelectorAll("[data-destination]").forEach((chip) => {
    chip.onclick = () => {
      const title = $("#scan-finish")?.elements.namedItem("title").value;
      destination = chip.dataset.destination;
      rememberDestination(destination);
      render();
      if (title) $("#scan-finish").elements.namedItem("title").value = title;
    };
  });
  $("#scan-photos").onchange = (event) => add(event.target.files);
  content.querySelectorAll("[data-page]").forEach(bindPage);
  const form = $("#scan-finish");
  if (form) {
    form.onsubmit = (event) => {
      event.preventDefault();
      finish(form);
    };
    const where = $("#scan-folder"); // seulement pour « Dans Papiers »
    if (where)
      where.onclick = async () => {
        const title = form.elements.namedItem("title").value; // gardé quand l'écran se redessine
        const chosen = await pickPaperFolder({ current: folder });
        if (chosen !== null) folder = chosen;
        render();
        $("#scan-finish").elements.namedItem("title").value = title;
      };
  }
}

export function showScanner() {
  render();
}
